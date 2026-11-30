"""Tests for deleting reports and accounts, and the clean-up: a guest's report expires 7 days after it was made
(unless they sign up), deleting removes every file but keeps a bare usage record, so the monthly spend and the
limits stay right, and deleting an account leaves nothing that links back to the person."""
import json
import os
import time
from datetime import datetime, timedelta, timezone

import httpx2 as httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.db import FakeDatabase, Profile, ReportRecord
from backend.db.supabase import SupabaseDatabase
from backend.utils.accounts import Accounts, FakeAuthenticator, Identity
from backend.utils.deletion import CleanupSchedule, clean_up
from backend.utils.job_runner import JobRunner
from backend.utils.metrics_log import MetricsLog
from backend.utils.notifier import RecordingNotifier
from backend.utils.report_store import ReportStore
from tests.llm_fakes import ScriptedClient, answer, make_response
from tests.test_api import WEATHER, WEATHER_ANSWER
from tests.test_report_files import FakeStorage, remote
from tests.test_supabase import REPORT, URL, FakeDataApi, database

DEC_1 = datetime(2026, 12, 1, 15, tzinfo=timezone.utc)
FILES = ("report.json", "report.pdf", "notebook.ipynb", "analysis.json")
TOKENS = {
    "guest": Identity("guest-1", True),
    "guest-signed-up": Identity("guest-1", False),  # the same sign-in, after they made an account
    "priya": Identity("user-priya", False),
    "sam": Identity("user-sam", False),
}


class Clock:
    def __init__(self, at):
        self.at = at

    def __call__(self):
        return self.at


def bearer(name):
    return {"Authorization": f"Bearer {name}"}


@pytest.fixture
def site(tmp_path):
    db, storage, clock = FakeDatabase(), FakeStorage(), Clock(DEC_1)
    store, files = remote(tmp_path, storage)
    accounts = Accounts(db, FakeAuthenticator(TOKENS), RecordingNotifier(), now=clock)
    app = create_app(store, JobRunner(store, client=ScriptedClient([])), accounts=accounts, files=files,
                     cleanup_every_seconds=None)
    with TestClient(app) as client:
        yield client, db, storage, files, store, accounts, clock


def add_report(db, storage, report_id, owner, *, guest=False, at=DEC_1, status="done", cost=0.13):
    db.add_report(ReportRecord(id=report_id, owner_id=owner, dataset_name="weather.csv", status=status, cost_usd=cost,
                               created_at=at, expires_at=at + timedelta(days=7) if guest else None))
    for name in FILES:
        path = f"internal/{report_id}/{name}" if name == "analysis.json" else f"{report_id}/{name}"
        storage.objects[path] = json.dumps({"file": name}).encode()


def files_of(storage, report_id):
    return sorted(path for path in storage.objects if report_id in path)


# ---------------------------------------------------------------------------
# A guest's report: 7 days, with the time shown
# ---------------------------------------------------------------------------

def test_a_guest_report_says_when_it_expires_and_an_account_report_doesnt(site):
    client, db, storage, *_ = site
    add_report(db, storage, "a" * 32, "guest-1", guest=True)
    add_report(db, storage, "b" * 32, "user-priya")
    assert client.get(f"/api/status/{'a' * 32}", headers=bearer("guest")).json()["expires_at"] == "2026-12-08T15:00:00Z"
    assert client.get(f"/api/status/{'b' * 32}", headers=bearer("priya")).json()["expires_at"] is None
    listed = client.get("/api/me/reports", headers=bearer("guest")).json()["reports"]
    assert [(r["report_id"], r["expires_at"]) for r in listed] == [("a" * 32, "2026-12-08T15:00:00+00:00")]


def test_at_its_expiry_time_the_report_is_gone_even_before_the_clean_up(site):
    client, db, storage, _, _, _, clock = site
    add_report(db, storage, "a" * 32, "guest-1", guest=True)
    clock.at = DEC_1 + timedelta(days=7, seconds=-1)
    assert client.get(f"/api/status/{'a' * 32}", headers=bearer("guest")).status_code == 200
    clock.at = DEC_1 + timedelta(days=7)
    assert client.get(f"/api/status/{'a' * 32}", headers=bearer("guest")).status_code == 404
    assert client.get("/api/me/reports", headers=bearer("guest")).json()["reports"] == []


def test_the_clean_up_deletes_an_expired_guest_report_and_the_guest(site):
    client, db, storage, files, store, accounts, clock = site
    db.add_user("guest-1", is_guest=True)
    add_report(db, storage, "a" * 32, "guest-1", guest=True)
    db.add_network_event("f" * 64, "guest_report", at=DEC_1)
    spend = db.spend_since(DEC_1 - timedelta(days=1))

    assert clean_up(accounts, files, store, now=DEC_1 + timedelta(days=6)).guest_reports == 0  # not yet
    result = clean_up(accounts, files, store, now=DEC_1 + timedelta(days=7, hours=1))
    assert (result.guest_reports, result.guests, result.failed) == (1, 1, 0)
    assert files_of(storage, "a" * 32) == []
    assert db.user_is_guest("guest-1") is None  # the sign-in is gone too
    # The row is now only a usage record: no file name, no owner, still in the month's spend
    row = db.get_report("a" * 32)
    assert (row.dataset_name, row.owner_id, row.deleted_at, row.cost_usd) == (None, None, DEC_1 + timedelta(days=7, hours=1), 0.13)
    assert db.spend_since(DEC_1 - timedelta(days=1)) == spend
    # The network record has its own 31 days
    assert db.count_network_events("f" * 64, "guest_report", DEC_1 - timedelta(days=1)) == 1
    assert clean_up(accounts, files, store, now=DEC_1 + timedelta(days=31, hours=1)).network_records == 1


def test_a_guest_who_signs_up_keeps_the_report(site):
    client, db, storage, files, store, accounts, clock = site
    db.add_user("guest-1", is_guest=True)
    add_report(db, storage, "a" * 32, "guest-1", guest=True)
    db.add_user("guest-1", is_guest=False)  # made an account: same ID
    body = client.get(f"/api/status/{'a' * 32}", headers=bearer("guest-signed-up")).json()
    assert body["expires_at"] is None
    clock.at = DEC_1 + timedelta(days=30)
    assert clean_up(accounts, files, store).guest_reports == 0
    assert len(files_of(storage, "a" * 32)) == 4
    assert client.get(f"/api/status/{'a' * 32}", headers=bearer("guest-signed-up")).status_code == 200


def test_a_guest_who_signed_up_but_wasnt_seen_since_is_still_kept(site):
    _, db, storage, files, store, accounts, _ = site
    add_report(db, storage, "a" * 32, "guest-1", guest=True)
    db.add_user("guest-1", is_guest=False)
    result = clean_up(accounts, files, store, now=DEC_1 + timedelta(days=8))
    assert (result.guest_reports, result.kept_for_new_accounts) == (0, 1)
    assert db.get_report("a" * 32).expires_at is None and len(files_of(storage, "a" * 32)) == 4


def test_one_report_that_cant_be_deleted_doesnt_stop_the_rest(site):
    _, db, storage, files, store, accounts, _ = site
    add_report(db, storage, "a" * 32, "guest-1", guest=True)
    add_report(db, storage, "b" * 32, "guest-2", guest=True)
    original = files.delete
    files.delete = lambda report_id: (_ for _ in ()).throw(OSError("storage down")) if report_id == "a" * 32 else original(report_id)
    result = clean_up(accounts, files, store, now=DEC_1 + timedelta(days=8))
    assert (result.guest_reports, result.failed) == (1, 1)
    assert db.get_report("a" * 32).deleted_at is None  # left as it was, tried again next time
    assert db.get_report("b" * 32).deleted_at is not None


def test_the_clean_up_runs_on_its_own(site):
    _, db, storage, files, store, accounts, clock = site
    add_report(db, storage, "a" * 32, "guest-1", guest=True)
    clock.at = DEC_1 + timedelta(days=8)
    schedule = CleanupSchedule(accounts, files, store, every=0.05, first_run=0.01)
    schedule.start()
    deadline = time.time() + 5
    while db.get_report("a" * 32).deleted_at is None and time.time() < deadline:
        time.sleep(0.02)
    schedule.stop()
    assert db.get_report("a" * 32).deleted_at is not None


# ---------------------------------------------------------------------------
# Deleting a report
# ---------------------------------------------------------------------------

def test_deleting_a_report_removes_every_file_and_keeps_a_usage_record(site):
    client, db, storage, *_ = site
    add_report(db, storage, "a" * 32, "user-priya")
    assert client.delete(f"/api/me/reports/{'a' * 32}", headers=bearer("priya")).status_code == 204
    assert files_of(storage, "a" * 32) == []
    assert client.get(f"/api/status/{'a' * 32}", headers=bearer("priya")).status_code == 404
    assert client.get("/api/me/reports", headers=bearer("priya")).json()["reports"] == []
    row = db.get_report("a" * 32)
    assert (row.owner_id, row.dataset_name, row.status, row.cost_usd) == ("user-priya", None, "done", 0.13)
    # Deleting it again, or a report that isn't theirs, is a 404
    assert client.delete(f"/api/me/reports/{'a' * 32}", headers=bearer("priya")).status_code == 404


def test_deleting_reports_doesnt_give_back_the_days_reports(site):
    client, db, storage, *_ = site
    add_report(db, storage, "a" * 32, "user-priya")
    add_report(db, storage, "b" * 32, "user-priya")
    for report_id in ("a" * 32, "b" * 32):
        client.delete(f"/api/me/reports/{report_id}", headers=bearer("priya"))
    response = client.post("/api/analyze", data={"config": "{}"}, files={"file": ("weather.csv", WEATHER)},
                           headers=bearer("priya"))
    assert response.status_code == 429 and response.json()["detail"]["reason"] == "daily"


def test_someone_elses_or_an_unfinished_report_cant_be_deleted(site):
    client, db, storage, *_ = site
    add_report(db, storage, "a" * 32, "user-priya")
    add_report(db, storage, "b" * 32, "user-priya", status="running")
    assert client.delete(f"/api/me/reports/{'a' * 32}", headers=bearer("sam")).status_code == 404
    assert client.delete(f"/api/me/reports/{'b' * 32}", headers=bearer("priya")).status_code == 409
    assert client.delete("/api/me/reports/not-an-id", headers=bearer("priya")).status_code == 404
    assert client.delete(f"/api/me/reports/{'a' * 32}").status_code == 401
    assert len(files_of(storage, "a" * 32)) == 4 and len(files_of(storage, "b" * 32)) == 4


def test_a_guest_can_delete_their_report(site):
    client, db, storage, *_ = site
    add_report(db, storage, "a" * 32, "guest-1", guest=True)
    assert client.delete(f"/api/me/reports/{'a' * 32}", headers=bearer("guest")).status_code == 204
    assert files_of(storage, "a" * 32) == []


# ---------------------------------------------------------------------------
# Deleting an account
# ---------------------------------------------------------------------------

def test_deleting_an_account_removes_everything_that_links_to_the_person(site):
    client, db, storage, *_ = site
    db.add_user("user-priya", is_guest=False)
    db.save_profile(Profile(id="user-priya", first_name="Priya", last_name="S", username="Priya_S", created_at=DEC_1))
    add_report(db, storage, "a" * 32, "user-priya")
    add_report(db, storage, "b" * 32, "user-priya", cost=0.2)
    add_report(db, storage, "c" * 32, "user-sam")
    spend = db.spend_since(DEC_1 - timedelta(days=1))

    deleted = client.request("DELETE", "/api/me", json={"confirm": "priya_s"}, headers=bearer("priya"))
    assert deleted.status_code == 204  # capitals don't matter
    assert db.get_profile("user-priya") is None and db.user_is_guest("user-priya") is None
    assert files_of(storage, "a" * 32) == [] and files_of(storage, "b" * 32) == []
    for report_id in ("a" * 32, "b" * 32):
        row = db.get_report(report_id)
        assert (row.owner_id, row.dataset_name) == (None, None) and row.deleted_at is not None
    assert db.spend_since(DEC_1 - timedelta(days=1)) == spend  # the money spent still counts
    assert len(files_of(storage, "c" * 32)) == 4  # someone else's are untouched


def test_deleting_an_account_needs_the_username_and_no_report_running(site):
    client, db, storage, *_ = site
    db.save_profile(Profile(id="user-priya", first_name="Priya", last_name="S", username="Priya_S", created_at=DEC_1))
    add_report(db, storage, "a" * 32, "user-priya", status="running")
    delete = lambda confirm, who="priya": client.request("DELETE", "/api/me", json={"confirm": confirm}, headers=bearer(who))
    assert delete("someone").status_code == 400
    assert delete("Priya_S").status_code == 409
    assert delete("", who="guest").status_code == 403
    assert client.request("DELETE", "/api/me", json={"confirm": "Priya_S", "extra": 1}, headers=bearer("priya")).status_code == 422
    assert db.get_profile("user-priya") is not None and len(files_of(storage, "a" * 32)) == 4


# ---------------------------------------------------------------------------
# The whole flow: a guest's real analysis
# ---------------------------------------------------------------------------

def test_a_guests_analysis_expires_in_7_days_and_is_cleaned_up(tmp_path):
    db, storage, clock = FakeDatabase(), FakeStorage(), Clock(DEC_1)
    store, files = remote(tmp_path, storage)
    accounts = Accounts(db, FakeAuthenticator(TOKENS), RecordingNotifier(), now=clock)
    declined = make_response("", stop_reason="refusal")
    runner = JobRunner(store, client=ScriptedClient([answer(**WEATHER_ANSWER), declined, declined] * 3),
                       metrics=MetricsLog(os.path.join(store.root, "m.jsonl")), accounts=accounts, files=files)
    with TestClient(create_app(store, runner, accounts=accounts, files=files, cleanup_every_seconds=None)) as client:
        db.add_user("guest-1", is_guest=True)
        response = client.post("/api/analyze", data={"config": json.dumps({"date_dayfirst": True})},
                               files={"file": ("weather.csv", WEATHER)}, headers=bearer("guest"))
        assert response.status_code == 202
        report_id = response.json()["report_id"]
        assert runner.wait_idle(60)
        status = client.get(f"/api/status/{report_id}", headers=bearer("guest")).json()
        assert status["status"] == "done" and status["expires_at"] == "2026-12-08T15:00:00Z"
        assert len(files_of(storage, report_id)) == 4

        clock.at = DEC_1 + timedelta(days=7, minutes=30)
        assert clean_up(accounts, files, store).guest_reports == 1
        assert files_of(storage, report_id) == [] and db.user_is_guest("guest-1") is None
        # Back on Jan 5 in the same browser: the old sign-in is gone, so the site makes them a new guest
        clock.at = datetime(2027, 1, 5, 10, tzinfo=timezone.utc)
        assert client.get(f"/api/status/{report_id}", headers=bearer("guest")).status_code == 404


# ---------------------------------------------------------------------------
# The requests to Supabase
# ---------------------------------------------------------------------------

def test_the_database_requests_for_expiry_and_sign_ins():
    expired = {**REPORT, "status": "done", "expires_at": "2026-12-08T15:00:00+00:00", "deleted_at": None}
    api = FakeDataApi((200, [expired], {}), (204, None, {"content-range": "*/1"}),
                      (200, {"id": "g", "is_anonymous": True}, {}), (404, {}, {}),
                      (200, {}, {}), (204, None, {}), (404, {}, {}), (204, None, {}))
    db = database(api)
    assert [r.id for r in db.expired_reports(DEC_1)] == ["a" * 32]
    assert api.params(0) == {"select": "*", "deleted_at": "is.null", "expires_at": "lte.2026-12-01T15:00:00+00:00"}
    assert db.keep_reports("u1") == 1
    assert api.requests[1].method == "PATCH" and api.params(1) == {"owner_id": "eq.u1", "expires_at": "not.is.null"}
    assert json.loads(api.requests[1].content) == {"expires_at": None}
    assert db.user_is_guest("g") is True and db.user_is_guest("gone") is None
    assert str(api.requests[2].url) == f"{URL}/auth/v1/admin/users/g"
    db.delete_user("g")
    db.delete_user("gone")  # already deleted is fine
    assert api.requests[4].method == "DELETE" and api.requests[4].headers["apikey"] == "sb_secret_test"
    # The sign-up check record goes with the sign-in
    assert str(api.requests[5].url).startswith(f"{URL}/rest/v1/signup_checks?") and api.params(5) == {"user_id": "eq.g"}


def test_a_users_reports_leave_out_deleted_ones():
    api = FakeDataApi((200, [], {}))
    database(api).reports_of("u1")
    assert api.params()["deleted_at"] == "is.null"


def test_deleting_files_sends_every_path(tmp_path):
    storage = FakeStorage()
    _, files = remote(tmp_path, storage)
    requests = []
    files._http = httpx.Client(transport=httpx.MockTransport(lambda r: requests.append(r) or httpx.Response(200, json=[])),
                               headers=files._http.headers)
    files.delete("a" * 32)
    assert requests[0].method == "DELETE" and requests[0].url.path == "/storage/v1/object/reports"
    assert sorted(json.loads(requests[0].content)["prefixes"]) == sorted(
        [f"{'a' * 32}/report.json", f"{'a' * 32}/report.pdf", f"{'a' * 32}/notebook.ipynb", f"internal/{'a' * 32}/analysis.json"])


def test_a_deleted_report_keeps_nothing_about_the_file():
    with pytest.raises(ValueError, match="keeps no file name"):
        ReportRecord(id="a" * 32, owner_id="u1", dataset_name="w.csv", status="done", created_at=DEC_1, deleted_at=DEC_1)
    with pytest.raises(ValueError, match="needs its file name"):
        ReportRecord(id="a" * 32, owner_id="u1", status="done", created_at=DEC_1)
    gone = ReportRecord(id="a" * 32, status="done", created_at=DEC_1, deleted_at=DEC_1)  # no owner once deleted
    assert gone.owner_id is None
