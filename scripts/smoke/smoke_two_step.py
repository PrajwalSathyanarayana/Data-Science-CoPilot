"""Smoke test for two-step sign-in (in-memory database, offline, free).

The example: priya@gmail.com turned two-step sign-in on; sam@gmail.com didn't. Priya signing in with only her
password is stopped and asked for her app's code; with the code she gets in. Sam gets in with his password.

Run from the project root:
    python -m scripts.smoke.smoke_two_step
"""
import tempfile

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.db import FakeDatabase
from backend.utils.accounts import Accounts, FakeAuthenticator, Identity
from backend.utils.report_store import ReportStore
from scripts.smoke.common import SmokeRunner


def main() -> None:
    runner = SmokeRunner("two-step sign-in: a password alone can't reach a protected account")
    db = FakeDatabase()
    db.add_user("user-priya", is_guest=False, email="priya@gmail.com", two_step=True)
    db.add_user("user-sam", is_guest=False, email="sam@gmail.com")
    tokens = {"priya-password": Identity("user-priya", False), "priya-code": Identity("user-priya", False, two_step_passed=True),
              "sam-password": Identity("user-sam", False)}
    app = create_app(ReportStore(tempfile.mkdtemp()), accounts=Accounts(db, FakeAuthenticator(tokens)), cleanup_every_seconds=None)
    with TestClient(app) as client:
        status = lambda name: client.get("/api/me/usage", headers={"Authorization": f"Bearer {name}"}).status_code
        runner.section("Priya (two-step on)")
        runner.check("password only: asked for the code", 401, status("priya-password"))
        runner.check("with the code: let in", 200, status("priya-code"))
        runner.section("Sam (two-step off)")
        runner.check("password only: let in", 200, status("sam-password"))
    runner.finish()


if __name__ == "__main__":
    main()
