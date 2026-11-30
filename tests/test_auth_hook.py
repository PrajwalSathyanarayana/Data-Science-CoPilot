"""Tests for the sign-up checks Supabase can't skip: the signed "before user created" call, a guest who turns
their sign-in into an account (checked when they first analyse), and unused guest sign-ins cleaned up."""
import base64
import hashlib
import hmac
import json
import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.db import FakeDatabase, ReportRecord
from backend.routes.auth_hook import hook_key, signature_valid
from backend.utils.accounts import Accounts, FakeAuthenticator, Identity
from backend.utils.deletion import clean_up
from backend.utils.job_runner import JobRunner
from backend.utils.notifier import RecordingNotifier
from backend.utils.report_files import LocalFiles
from backend.utils.report_store import ReportStore
from backend.utils.signup_guard import MESSAGES, network_id
from tests.llm_fakes import ScriptedClient
from tests.test_api import WEATHER
from tests.test_supabase import FakeDataApi, database

KEY = b"strata-test-hook-key-32-bytes!!!"
SECRET = "v1,whsec_" + base64.b64encode(KEY).decode()
NOW = datetime(2026, 12, 1, 15, tzinfo=timezone.utc)
HOME = "203.0.113.7"


def signed(payload, key=KEY, sent_at=None, message_id="msg_1"):
    body = json.dumps(payload).encode()
    timestamp = str(int(time.time() if sent_at is None else sent_at))
    signature = base64.b64encode(hmac.new(key, f"{message_id}.{timestamp}.".encode() + body, hashlib.sha256).digest()).decode()
    return body, {"webhook-id": message_id, "webhook-timestamp": timestamp, "webhook-signature": f"v1,{signature}",
                  "content-type": "application/json"}


def new_user(user_id="u-1", email="priya@gmail.com", ip=HOME, anonymous=False, provider="email"):
    return {"metadata": {"uuid": "x", "time": "2026-12-01T15:00:00Z", "name": "before-user-created", "ip_address": ip},
            "user": {"id": user_id, "email": email, "is_anonymous": anonymous, "app_metadata": {"provider": provider}}}


@pytest.fixture
def site(tmp_path):
    db = FakeDatabase()
    tokens = {"converted": Identity("guest-1", False), "temp": Identity("guest-2", False), "guest": Identity("guest-3", True)}
    accounts = Accounts(db, FakeAuthenticator(tokens), RecordingNotifier(), now=lambda: NOW)
    store = ReportStore(str(tmp_path))
    app = create_app(store, JobRunner(store, client=ScriptedClient([])), accounts=accounts, cleanup_every_seconds=None,
                     auth_hook_secret=SECRET)
    with TestClient(app) as client:
        yield client, db, accounts, store


def call_hook(client, payload, **sign):
    body, headers = signed(payload, **sign)
    return client.post("/api/auth/before-user-created", content=body, headers=headers)


# ---------------------------------------------------------------------------
# The signature
# ---------------------------------------------------------------------------

def test_the_dashboard_secret_and_a_real_signature():
    assert hook_key(SECRET) == KEY
    with pytest.raises(ValueError):
        hook_key("v1,whsec_not base64!")
    body, headers = signed({"a": 1})
    assert signature_valid(KEY, headers, body)
    # Another key, a changed body, an old call, or a missing header: refused
    assert not signature_valid(b"another-key", headers, body)
    assert not signature_valid(KEY, headers, body + b" ")
    old_body, old = signed({"a": 1}, sent_at=time.time() - 600)
    assert not signature_valid(KEY, old, old_body)
    assert not signature_valid(KEY, {k: v for k, v in headers.items() if k != "webhook-id"}, body)


def test_one_of_several_signatures_is_enough():
    # During a secret change Supabase may send signatures from both secrets
    body, headers = signed({"a": 1})
    headers["webhook-signature"] = "v1,AAAA " + headers["webhook-signature"]
    assert signature_valid(KEY, headers, body)


def test_a_malformed_secret_stops_the_app_at_start(tmp_path):
    with pytest.raises(ValueError, match="whsec"):
        create_app(ReportStore(str(tmp_path)), auth_hook_secret="not-a-secret!")


# ---------------------------------------------------------------------------
# The hook
# ---------------------------------------------------------------------------

def test_a_real_permanent_email_is_let_through_and_recorded(site):
    client, db, *_ = site
    response = call_hook(client, new_user())
    assert (response.status_code, response.json()) == (200, {})
    assert db.signup_checked("u-1")
    assert db.count_network_events(network_id(HOME), "signup", NOW - timedelta(days=1)) == 1


def test_a_throwaway_email_is_stopped_with_a_message_supabase_shows(site):
    client, db, *_ = site
    response = call_hook(client, new_user(email="x@mailinator.com"))
    assert response.status_code == 400
    assert response.json() == {"error": {"http_code": 400, "message": MESSAGES["disposable_email"]}}
    assert not db.signup_checked("u-1")


def test_the_fourth_account_from_one_network_in_a_day_is_stopped(site):
    client, *_ = site
    for n in range(3):
        assert call_hook(client, new_user(user_id=f"u-{n}", email=f"p{n}@gmail.com")).status_code == 200
    fourth = call_hook(client, new_user(user_id="u-4", email="p4@gmail.com"))
    assert fourth.status_code == 429 and fourth.json()["error"]["message"] == MESSAGES["network_signups"]
    assert call_hook(client, new_user(user_id="u-5", email="p5@gmail.com", ip="198.51.100.1")).status_code == 200


def test_a_github_sign_up_with_no_shared_email_is_checked_by_network_only(site):
    client, db, *_ = site
    assert call_hook(client, new_user(email=None, provider="github")).status_code == 200
    assert db.signup_checked("u-1")


def test_a_guest_sign_in_is_let_through_without_counting(site):
    client, db, *_ = site
    assert call_hook(client, new_user(email=None, anonymous=True)).status_code == 200
    assert not db.signup_checked("u-1")
    assert db.count_network_events(network_id(HOME), "signup", NOW - timedelta(days=1)) == 0


def test_unsigned_or_forged_calls_are_refused(site):
    client, db, *_ = site
    body = json.dumps(new_user()).encode()
    assert client.post("/api/auth/before-user-created", content=body).status_code == 401
    assert call_hook(client, new_user(), key=b"someone-elses-key").status_code == 401
    assert call_hook(client, {"user": {}}).status_code == 400  # signed, but not a new-user call
    assert not db.signup_checked("u-1")


def test_without_the_secret_every_sign_up_is_refused(tmp_path):
    accounts = Accounts(FakeDatabase(), FakeAuthenticator({}))
    with TestClient(create_app(ReportStore(str(tmp_path)), accounts=accounts, cleanup_every_seconds=None,
                               auth_hook_secret="")) as client:
        response = call_hook(client, new_user())
    assert response.status_code == 503 and "error" in response.json()


# ---------------------------------------------------------------------------
# A guest who turns their sign-in into an account
# ---------------------------------------------------------------------------

def analyse(client, token):
    return client.post("/api/analyze", data={"config": "{}"}, files={"file": ("weather.csv", WEATHER)},
                       headers={"Authorization": f"Bearer {token}"})


def test_a_converted_guest_is_checked_when_they_first_analyse(site):
    client, db, *_ = site
    db.add_user("guest-1", is_guest=False, email="priya@gmail.com")  # was a guest, added an email: same ID
    assert analyse(client, "converted").status_code != 403
    assert db.signup_checked("guest-1")


def test_a_converted_guest_with_a_throwaway_email_cant_analyse(site):
    client, db, *_ = site
    db.add_user("guest-2", is_guest=False, email="x@mailinator.com")
    response = analyse(client, "temp")
    assert response.status_code == 403
    assert response.json()["detail"] == {"message": MESSAGES["disposable_email"], "reason": "disposable_email", "resets_on": None}
    assert not db.signup_checked("guest-2")


def test_an_account_already_checked_isnt_checked_or_counted_again(site):
    client, db, *_ = site
    db.add_user("guest-1", is_guest=False, email="x@mailinator.com")  # changed to a throwaway address later
    db.mark_signup_checked("guest-1", NOW)
    assert analyse(client, "converted").status_code != 403


# ---------------------------------------------------------------------------
# Guest sign-ins that never ran a report
# ---------------------------------------------------------------------------

def test_unused_guest_sign_ins_are_deleted_after_7_days(site):
    _, db, accounts, store = site
    db.add_user("idle", is_guest=True, created_at=NOW - timedelta(days=8))
    db.add_user("recent", is_guest=True, created_at=NOW - timedelta(days=2))
    db.add_user("with-report", is_guest=True, created_at=NOW - timedelta(days=8))
    db.add_user("account", is_guest=False, created_at=NOW - timedelta(days=30))
    db.add_report(ReportRecord(id="a" * 32, owner_id="with-report", dataset_name="w.csv", status="done",
                               created_at=NOW - timedelta(days=2), expires_at=NOW + timedelta(days=5)))
    result = clean_up(accounts, LocalFiles(store), store, now=NOW)
    assert result.unused_guests == 1
    assert [db.user_is_guest(u) for u in ("idle", "recent", "with-report", "account")] == [None, True, True, False]


def test_the_database_requests_for_sign_up_checks():
    api = FakeDataApi((200, [{"id": "g-1"}, {"id": "g-2"}], {}), (200, [], {}), (201, None, {}),
                      (200, {"id": "u", "email": "p@gmail.com"}, {}), (200, {"id": "u", "email": ""}, {}))
    db = database(api)
    assert db.stale_guests(NOW) == ["g-1", "g-2"]
    assert api.requests[0].method == "POST" and api.requests[0].url.path == "/rest/v1/rpc/stale_guests"
    assert json.loads(api.requests[0].content) == {"older_than": "2026-12-01T15:00:00+00:00"}
    assert db.signup_checked("u") is False
    db.mark_signup_checked("u", NOW)
    assert json.loads(api.requests[2].content) == {"user_id": "u", "checked_at": "2026-12-01T15:00:00+00:00"}
    assert api.params(2) == {"on_conflict": "user_id"}
    assert db.user_email("u") == "p@gmail.com" and db.user_email("u") is None
