"""Smoke test for the sign-up hook Supabase calls before creating an account (offline, free, signed with a test key).

The example: from one home network, priya@gmail.com, sam@gmail.com and lee@gmail.com sign up; a fourth account
the same day is stopped, and so is a throwaway mailinator.com address. A forged call is refused.

Run from the project root:
    python -m scripts.smoke.smoke_auth_hook
"""
import tempfile

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.db import FakeDatabase
from backend.utils.accounts import Accounts, FakeAuthenticator
from backend.utils.report_store import ReportStore
from scripts.smoke.common import SmokeRunner
from tests.test_auth_hook import SECRET, call_hook, new_user


def main() -> None:
    runner = SmokeRunner("auth hook: sign-up checks Supabase can't skip")
    db = FakeDatabase()
    app = create_app(ReportStore(tempfile.mkdtemp()), accounts=Accounts(db, FakeAuthenticator({})),
                     cleanup_every_seconds=None, auth_hook_secret=SECRET)
    with TestClient(app) as client:
        runner.section("One home network")
        codes = [call_hook(client, new_user(user_id=f"u-{n}", email=f"{name}@gmail.com")).status_code
                 for n, name in enumerate(("priya", "sam", "lee"))]
        runner.check("three accounts created", [200, 200, 200], codes)
        runner.check("fourth today stopped", 429, call_hook(client, new_user(user_id="u-4", email="kim@gmail.com")).status_code)
        runner.section("Other checks")
        runner.check("throwaway email stopped", 400,
                     call_hook(client, new_user(user_id="u-5", email="x@mailinator.com", ip="198.51.100.1")).status_code)
        runner.check("guest sign-in let through", 200, call_hook(client, new_user(user_id="g", email=None, anonymous=True)).status_code)
        runner.check("forged call refused", 401, call_hook(client, new_user(user_id="u-6"), key=b"forged").status_code)
        runner.check("recorded only the ones let in", [True, True, True, False],
                     [db.signup_checked(u) for u in ("u-0", "u-1", "u-2", "u-4")])
    runner.finish()


if __name__ == "__main__":
    main()
