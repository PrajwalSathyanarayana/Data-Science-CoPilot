"""Tests for two-step sign-in: an account that turned it on can't be reached with a password-only sign-in."""
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.db import FakeDatabase
from backend.utils.accounts import TWO_STEP_NEEDED, Accounts, FakeAuthenticator, Identity
from backend.utils.job_runner import JobRunner
from backend.utils.report_store import ReportStore
from tests.llm_fakes import ScriptedClient
from tests.test_supabase import FakeDataApi, checker, database, token

NOW = datetime(2026, 12, 1, 15, tzinfo=timezone.utc)
TOKENS = {
    "priya-password": Identity("user-priya", False, two_step_passed=False),
    "priya-code": Identity("user-priya", False, two_step_passed=True),
    "sam-password": Identity("user-sam", False),
    "guest": Identity("guest-1", True),
}


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def site(tmp_path):
    db, clock = FakeDatabase(), Clock()
    db.add_user("user-priya", is_guest=False, email="priya@gmail.com", two_step=True)
    db.add_user("user-sam", is_guest=False, email="sam@gmail.com")
    calls = []
    original = db.user_has_two_step
    db.user_has_two_step = lambda user_id: calls.append(user_id) or original(user_id)
    accounts = Accounts(db, FakeAuthenticator(TOKENS), now=lambda: NOW, clock=clock)
    store = ReportStore(str(tmp_path))
    app = create_app(store, JobRunner(store, client=ScriptedClient([])), accounts=accounts, cleanup_every_seconds=None)
    with TestClient(app) as client:
        yield client, db, clock, calls


def usage(client, name):
    return client.get("/api/me/usage", headers={"Authorization": f"Bearer {name}"})


def test_a_password_alone_cant_reach_an_account_with_two_step_on(site):
    client, *_ = site
    response = usage(client, "priya-password")
    assert response.status_code == 401
    assert response.json()["detail"] == {"message": TWO_STEP_NEEDED, "reason": "two_step_needed"}
    assert usage(client, "priya-code").status_code == 200


def test_accounts_without_two_step_and_guests_are_not_asked(site):
    client, _, _, calls = site
    assert usage(client, "sam-password").status_code == 200
    assert usage(client, "guest").status_code == 200
    assert calls == ["user-sam"]  # guests are never checked


def test_the_answer_is_remembered_for_a_few_minutes(site):
    client, db, clock, calls = site
    usage(client, "priya-password")
    usage(client, "priya-password")
    assert calls == ["user-priya"]  # a report page checking status every 2 seconds doesn't ask Supabase each time
    clock.t += 301
    usage(client, "priya-password")
    assert calls == ["user-priya", "user-priya"]


def test_turning_two_step_on_takes_effect_once_the_remembered_answer_expires(site):
    client, db, clock, _ = site
    assert usage(client, "sam-password").status_code == 200
    db.add_user("user-sam", is_guest=False, email="sam@gmail.com", two_step=True)
    clock.t += 301
    assert usage(client, "sam-password").status_code == 401


def test_when_the_check_cant_be_made_the_sign_in_is_refused_not_let_through(site):
    client, db, _, _ = site

    def down(user_id):
        raise ConnectionError("Supabase unreachable")

    db.user_has_two_step = down
    response = usage(client, "sam-password")
    assert response.status_code == 503


def test_the_steps_passed_are_read_from_the_supabase_token():
    assert checker().identify(token(aal="aal2")).two_step_passed is True
    assert checker().identify(token(aal="aal1")).two_step_passed is False
    assert checker().identify(token()).two_step_passed is False  # no claim: treated as password only


def test_two_step_is_on_only_with_a_confirmed_authenticator():
    api = FakeDataApi((200, {"id": "u", "factors": [{"status": "verified", "factor_type": "totp"}]}, {}),
                      (200, {"id": "u", "factors": [{"status": "unverified", "factor_type": "totp"}]}, {}),
                      (200, {"id": "u"}, {}), (404, {}, {}))
    db = database(api)
    assert [db.user_has_two_step("u") for _ in range(4)] == [True, False, False, False]
