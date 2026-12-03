"""Tests for the API with accounts on: sign-in, limits before an analysis, owners, refunds, the budget banner."""
import json
import os
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.db import FakeDatabase, ReportRecord
from backend.utils.accounts import Accounts, FakeAuthenticator, Identity, failure_kind
from backend.utils.job_runner import JobRunner
from backend.utils.metrics_log import MetricsLog
from backend.utils.notifier import RecordingNotifier
from backend.utils.report_store import ReportStore
from tests.llm_fakes import ScriptedClient, answer, make_response
from tests.test_api import WEATHER, WEATHER_ANSWER

NOW = datetime(2026, 11, 29, 15, tzinfo=timezone.utc)
PRIYA = {"Authorization": "Bearer priya-token"}
SAM = {"Authorization": "Bearer sam-token"}
GUEST = {"Authorization": "Bearer guest-token"}
SIGNED_UP = {"Authorization": "Bearer signed-up-token"}
DECLINED = make_response("", stop_reason="refusal")


@pytest.fixture
def site(tmp_path):
    """An app with accounts on, a fake database and sign-in, and a fake Claude that plans and then declines the rest
    (so each report finishes with the tools' own lines)."""
    store = ReportStore(str(tmp_path))
    db, notifier = FakeDatabase(), RecordingNotifier()
    auth = FakeAuthenticator({"priya-token": Identity("user-priya", False), "sam-token": Identity("user-sam", False),
                              "guest-token": Identity("anon-1", True),
                              # the same person after signing up from the guest session: same ID, now an account
                              "signed-up-token": Identity("anon-1", False)})
    accounts = Accounts(db, auth, notifier, now=lambda: NOW)
    claude = ScriptedClient([answer(**WEATHER_ANSWER), DECLINED, DECLINED] * 10)
    runner = JobRunner(store, client=claude, metrics=MetricsLog(os.path.join(store.root, "metrics.jsonl")), accounts=accounts)
    with TestClient(create_app(store, runner, accounts=accounts)) as client:
        yield client, runner, db, notifier


def upload(client, headers):
    return client.post("/api/analyze", files={"file": ("weather_ddmm.csv", WEATHER)},
                       data={"config": json.dumps({"date_dayfirst": True})}, headers=headers)


def finish(client, runner, response, headers):
    assert response.status_code == 202, response.text
    assert runner.wait_idle(60)
    return client.get(f"/api/status/{response.json()['report_id']}", headers=headers).json()


# ---------------------------------------------------------------------------
# Who is calling
# ---------------------------------------------------------------------------

def test_an_analysis_needs_a_sign_in(site):
    client, _, _, _ = site
    for headers in ({}, {"Authorization": "Bearer made-up"}, {"Authorization": "priya-token"}):
        response = upload(client, headers)
        assert response.status_code == 401
        assert response.json()["detail"] == "Please sign in, or continue as a guest, to analyse a file."


def test_a_report_belongs_to_whoever_started_it(site):
    client, runner, db, _ = site
    status = finish(client, runner, upload(client, PRIYA), PRIYA)
    assert status["status"] == "done"
    record = db.get_report(status["report_id"])
    assert (record.owner_id, record.status, record.dataset_name) == ("user-priya", "done", "weather_ddmm.csv")
    # Someone else gets the same answer as for a report that doesn't exist
    assert client.get(f"/api/status/{status['report_id']}", headers=SAM).status_code == 404
    assert client.get(f"/api/status/{status['report_id']}").status_code == 401


# ---------------------------------------------------------------------------
# Limits, before anything runs
# ---------------------------------------------------------------------------

def test_the_third_report_of_the_day_is_refused_with_when_it_resets(site):
    client, runner, _, _ = site
    finish(client, runner, upload(client, PRIYA), PRIYA)
    finish(client, runner, upload(client, PRIYA), PRIYA)
    response = upload(client, PRIYA)
    assert response.status_code == 429
    assert response.json()["detail"] == {
        "message": "You've used today's 2 reports. You can start another tomorrow (the count resets at midnight UTC).",
        "reason": "daily", "resets_on": "2026-11-30",
    }
    assert upload(client, SAM).status_code == 202  # someone else isn't affected


def test_a_guest_gets_one_report(site):
    client, runner, _, _ = site
    finish(client, runner, upload(client, GUEST), GUEST)
    response = upload(client, GUEST)
    assert response.status_code == 429 and response.json()["detail"]["reason"] == "guest_used"
    assert response.json()["detail"]["resets_on"] is None  # it doesn't reset: signing up does


def test_the_free_guest_report_is_extra_after_signing_up(site):
    client, runner, db, _ = site
    db.add_user("anon-1", is_guest=True)
    report_id = finish(client, runner, upload(client, GUEST), GUEST)["report_id"]
    assert client.get("/api/me/usage", headers=GUEST).json()["reason"] == "guest_used"
    assert db.get_report(report_id).made_as_guest

    # Signing up keeps the guest's ID and their report, and still gives the full 2 today and 10 this month
    usage = client.get("/api/me/usage", headers=SIGNED_UP).json()
    assert (usage["can_start"], usage["reports_left_today"], usage["reports_left_this_month"]) == (True, 2, 10)
    assert [r["report_id"] for r in client.get("/api/me/reports", headers=SIGNED_UP).json()["reports"]] == [report_id]
    finish(client, runner, upload(client, SIGNED_UP), SIGNED_UP)
    assert client.get("/api/me/usage", headers=SIGNED_UP).json()["reports_left_today"] == 1
    assert db.get_report(report_id).made_as_guest  # the guest report keeps its mark


def test_usage_shows_whats_left(site):
    client, runner, _, _ = site
    assert client.get("/api/me/usage", headers=PRIYA).json() == {
        "can_start": True, "message": None, "reason": None, "reports_left_today": 2, "reports_left_this_month": 10,
        "reports_per_day": 2, "reports_per_month": 10, "is_guest": False,
    }
    finish(client, runner, upload(client, PRIYA), PRIYA)
    assert client.get("/api/me/usage", headers=PRIYA).json()["reports_left_today"] == 1


def test_usage_gives_the_reason_a_new_report_cant_start(site):
    # The page shows the matching title ("Today's reports are used") before anyone fills in the form
    client, runner, _, _ = site
    for _ in range(2):
        finish(client, runner, upload(client, PRIYA), PRIYA)
    usage = client.get("/api/me/usage", headers=PRIYA).json()
    assert (usage["can_start"], usage["reason"]) == (False, "daily")
    assert usage["message"].startswith("You've used today's 2 reports")


def test_my_reports_lists_only_mine(site):
    client, runner, _, _ = site
    mine = finish(client, runner, upload(client, PRIYA), PRIYA)["report_id"]
    finish(client, runner, upload(client, SAM), SAM)
    listed = client.get("/api/me/reports", headers=PRIYA).json()["reports"]
    assert [r["report_id"] for r in listed] == [mine]
    assert (listed[0]["status"], listed[0]["step"], listed[0]["dataset_name"]) == ("done", "done", "weather_ddmm.csv")


# ---------------------------------------------------------------------------
# Cost, refunds and the budget
# ---------------------------------------------------------------------------

def test_the_real_cost_is_recorded(site):
    client, runner, db, _ = site
    status = finish(client, runner, upload(client, PRIYA), PRIYA)
    # The fake planner call: 900 input and 400 output tokens at the analysis model's price
    assert db.get_report(status["report_id"]).cost_usd == pytest.approx((900 * 4 + 400 * 20) / 1_000_000)


def test_a_report_that_failed_because_of_us_is_refunded(site, monkeypatch):
    client, runner, db, _ = site

    def broken(*args, **kwargs):
        raise RuntimeError("a bug")

    monkeypatch.setattr("backend.utils.job_runner.run_analysis", broken)
    status = finish(client, runner, upload(client, PRIYA), PRIYA)
    record = db.get_report(status["report_id"])
    assert (record.status, record.failure, record.refunded) == ("failed", "unexpected", True)
    assert client.get("/api/me/usage", headers=PRIYA).json()["reports_left_today"] == 2  # not counted
    assert status["counts_toward_limit"] is False  # the progress page says it doesn't count


def test_a_report_that_failed_because_of_the_file_counts(site, monkeypatch):
    client, runner, _, _ = site
    from backend.utils.file_handler import FileLoadError

    def unreadable(*args, **kwargs):
        raise FileLoadError("The file has no data rows.")

    monkeypatch.setattr("backend.utils.job_runner.run_analysis", unreadable)
    status = finish(client, runner, upload(client, PRIYA), PRIYA)
    assert (status["status"], status["error"], status["counts_toward_limit"]) == (
        "failed", "The file has no data rows.", True)


def test_a_finished_report_has_no_limit_note(site):
    client, runner, _, _ = site
    assert finish(client, runner, upload(client, PRIYA), PRIYA)["counts_toward_limit"] is None


def test_the_banner_and_the_pause(site):
    client, _, db, _ = site
    assert client.get("/api/site").json() == {"warning": False, "paused": False, "banner": None}
    db.add_report(ReportRecord(id="f" * 32, owner_id="user-sam", dataset_name="a.csv", status="done",
                               created_at=NOW, cost_usd=12.5))
    assert client.get("/api/site").json() == {"warning": True, "paused": False,
                                              "banner": "Only a few reports are left this month."}
    db.update_report("f" * 32, cost_usd=15.0)
    assert client.get("/api/site").json()["paused"] is True
    response = upload(client, PRIYA)
    assert response.status_code == 429 and response.json()["detail"]["reason"] == "site_paused"


def test_the_owner_is_emailed_when_a_report_takes_spend_past_the_warning(site):
    client, runner, db, notifier = site
    db.add_report(ReportRecord(id="e" * 32, owner_id="user-sam", dataset_name="a.csv", status="done",
                               created_at=NOW, cost_usd=11.999))
    finish(client, runner, upload(client, PRIYA), PRIYA)
    assert len(notifier.sent) == 1 and "nearly used" in notifier.sent[0][0]


# ---------------------------------------------------------------------------
# Open mode and production
# ---------------------------------------------------------------------------

def test_open_mode_has_no_limits_and_no_account_routes(tmp_path):
    store = ReportStore(str(tmp_path))
    with TestClient(create_app(store, JobRunner(store, client=ScriptedClient([])))) as client:
        assert client.get("/api/site").json()["banner"] is None
        assert client.get("/api/me/usage").status_code == 404


def test_production_refuses_to_start_without_accounts(tmp_path):
    with pytest.raises(RuntimeError, match="Accounts must be configured in production"):
        create_app(ReportStore(str(tmp_path)), app_env="production")


def test_ai_unreachable_counts_as_our_failure():
    from backend.agents.orchestrator import run_analysis
    from backend.utils.file_handler import load_file
    import anthropic
    import httpx2

    error = anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages"))
    run = run_analysis(load_file(WEATHER, "w.csv"), client=ScriptedClient([error]))
    assert failure_kind(None, run) == "ai_unavailable"
    assert failure_kind("file_unreadable", run) == "file_unreadable"


# ---------------------------------------------------------------------------
# Choosing a username on the sign-up form
# ---------------------------------------------------------------------------

def test_a_username_is_available_until_someone_has_it_in_any_case(site):
    from backend.db import Profile
    client, _, db, _ = site
    assert client.get("/api/usernames/Priya_S").json() == {"username": "Priya_S", "available": True, "reason": None}
    db.save_profile(Profile(id="user-priya", first_name="Priya", last_name="S", username="Priya_S", created_at=NOW))
    taken = client.get("/api/usernames/priya_s").json()
    assert (taken["available"], taken["reason"]) == (False, "That username is taken. Try another.")


def test_a_username_must_fit_the_rule_and_not_be_reserved(site):
    client, _, _, _ = site
    assert client.get("/api/usernames/ab").json()["reason"] == "Use 3 to 30 letters, digits or underscores."
    assert client.get("/api/usernames/has-dash").json()["available"] is False
    assert client.get("/api/usernames/Admin").json()["reason"] == "That username is reserved. Try another."


def test_usernames_need_the_account_system(tmp_path):
    store = ReportStore(str(tmp_path))
    with TestClient(create_app(store, JobRunner(store, client=ScriptedClient([])))) as client:
        assert client.get("/api/usernames/priya").status_code == 404


# ---------------------------------------------------------------------------
# Download your data
# ---------------------------------------------------------------------------

def test_download_your_data_has_the_profile_and_every_report(site):
    from backend.db import Profile
    client, runner, db, _ = site
    db.save_profile(Profile(id="user-priya", first_name="Priya", last_name="S", username="Priya_S", created_at=NOW))
    done = finish(client, runner, upload(client, PRIYA), PRIYA)
    finish(client, runner, upload(client, SAM), SAM)
    response = client.get("/api/me/export", headers=PRIYA)
    assert response.status_code == 200
    assert response.headers["content-disposition"].startswith('attachment; filename="strata-data-')
    data = response.json()
    assert data["account"]["username"] == "Priya_S"
    assert [r["report_id"] for r in data["reports"]] == [done["report_id"]]  # Sam's report isn't in it
    report = data["reports"][0]
    assert (report["dataset_name"], report["status"]) == ("weather_ddmm.csv", "done")
    assert report["result"] == done["result"]  # the same as the report page shows
    text = response.text
    assert "cost_usd" not in text and "input_tokens" not in text  # what stays on the server stays there


def test_download_your_data_leaves_out_deleted_reports(site):
    client, runner, _, _ = site
    report_id = finish(client, runner, upload(client, PRIYA), PRIYA)["report_id"]
    assert client.delete(f"/api/me/reports/{report_id}", headers=PRIYA).status_code == 204
    assert client.get("/api/me/export", headers=PRIYA).json()["reports"] == []


def test_guests_have_no_account_data_to_download(site):
    client, _, _, _ = site
    response = client.get("/api/me/export", headers=GUEST)
    assert response.status_code == 403
    assert client.get("/api/me/export").status_code == 401


# ---------------------------------------------------------------------------
# A guest signs in to an account they already have: the guest report follows them
# ---------------------------------------------------------------------------

def guest_report(client, runner, db):
    db.add_user("anon-1", is_guest=True)
    status = finish(client, runner, upload(client, GUEST), GUEST)
    assert status["expires_at"] is not None
    return status["report_id"]


def test_a_guests_report_moves_to_the_account_they_sign_in_to(site):
    client, runner, db, _ = site
    report_id = guest_report(client, runner, db)
    ticket = client.post("/api/me/guest-ticket", headers=GUEST).json()["ticket"]  # asked for while still a guest

    moved = client.post("/api/me/claim-guest-report", json={"ticket": ticket}, headers=SAM)
    assert moved.status_code == 200 and moved.json() == {"moved": 1}
    mine = client.get("/api/me/reports", headers=SAM).json()["reports"]
    assert [(r["report_id"], r["expires_at"]) for r in mine] == [(report_id, None)]  # kept for good
    assert client.get(f"/api/status/{report_id}", headers=SAM).status_code == 200
    assert client.get(f"/api/status/{report_id}", headers=GUEST).status_code == 404
    # It was the guest's free report: Sam still has both of today's, and the guest can't start another
    assert client.get("/api/me/usage", headers=SAM).json()["reports_left_today"] == 2
    assert client.get("/api/me/usage", headers=GUEST).json()["reason"] == "guest_used"
    # Claiming again moves nothing
    assert client.post("/api/me/claim-guest-report", json={"ticket": ticket}, headers=SAM).json() == {"moved": 0}


def test_only_a_guest_gets_a_ticket_and_only_an_account_can_claim(site):
    client, runner, db, _ = site
    guest_report(client, runner, db)
    assert client.post("/api/me/guest-ticket", headers=SAM).status_code == 403
    ticket = client.post("/api/me/guest-ticket", headers=GUEST).json()["ticket"]
    assert client.post("/api/me/claim-guest-report", json={"ticket": ticket}, headers=GUEST).status_code == 403
    assert client.post("/api/me/claim-guest-report", json={"ticket": ticket}).status_code == 401


def test_a_changed_or_made_up_ticket_is_refused(site):
    client, runner, db, _ = site
    guest_report(client, runner, db)
    ticket = client.post("/api/me/guest-ticket", headers=GUEST).json()["ticket"]
    changed = "user-priya" + ticket[len("anon-1"):]  # aimed at Priya's reports
    for bad in (changed, "anon-1.9999999999.made-up", "not a ticket"):
        response = client.post("/api/me/claim-guest-report", json={"ticket": bad}, headers=SAM)
        assert response.status_code == 400, bad
    assert client.get("/api/me/reports", headers=SAM).json()["reports"] == []


def test_a_guest_who_already_became_an_account_keeps_their_reports(site):
    client, runner, db, _ = site
    report_id = guest_report(client, runner, db)
    ticket = client.post("/api/me/guest-ticket", headers=GUEST).json()["ticket"]
    db.add_user("anon-1", is_guest=False)  # they created an account with this sign-in after all
    assert client.post("/api/me/claim-guest-report", json={"ticket": ticket}, headers=SAM).json() == {"moved": 0}
    assert db.get_report(report_id).owner_id == "anon-1"

