"""Smoke test for the API with accounts on (fake sign-in and database, fake AI). Offline, free.

Run from the project root:
    python -m scripts.smoke.smoke_accounts
"""
import json
import logging
import os
import tempfile
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.db import FakeDatabase
from backend.utils.accounts import Accounts, FakeAuthenticator, Identity
from backend.utils.job_runner import JobRunner
from backend.utils.metrics_log import MetricsLog
from backend.utils.notifier import RecordingNotifier
from backend.utils.report_store import ReportStore
from scripts.smoke.common import SmokeRunner
from tests.llm_fakes import ScriptedClient, answer, make_response
from tests.test_api import WEATHER, WEATHER_ANSWER


def main() -> None:
    logging.disable(logging.CRITICAL)
    runner = SmokeRunner("accounts: sign-in, limits and owners on the API")
    store, db = ReportStore(tempfile.mkdtemp()), FakeDatabase()
    auth = FakeAuthenticator({"p": Identity("user-priya", False), "g": Identity("anon-1", True)})
    accounts = Accounts(db, auth, RecordingNotifier(), now=lambda: datetime(2026, 11, 29, 15, tzinfo=timezone.utc))
    declined = make_response("", stop_reason="refusal")
    jobs = JobRunner(store, client=ScriptedClient([answer(**WEATHER_ANSWER), declined, declined] * 5),
                     metrics=MetricsLog(os.path.join(store.root, "m.jsonl")), accounts=accounts)
    priya, guest = {"Authorization": "Bearer p"}, {"Authorization": "Bearer g"}

    def upload(headers):
        return client.post("/api/analyze", files={"file": ("w.csv", WEATHER)},
                           data={"config": json.dumps({"date_dayfirst": True})}, headers=headers)

    with TestClient(create_app(store, jobs, accounts=accounts)) as client:
        runner.section("Sign-in")
        runner.check("no sign-in refused", 401, upload({}).status_code)
        runner.section("Signed-in limits")
        for _ in range(2):
            upload(priya)
            jobs.wait_idle(60)
        third = upload(priya)
        runner.check("third today refused", (429, "daily"), (third.status_code, third.json()["detail"]["reason"]))
        runner.check("usage shows none left today", 0, client.get("/api/me/usage", headers=priya).json()["reports_left_today"])
        runner.section("Guest")
        upload(guest)
        jobs.wait_idle(60)
        runner.check("second guest report refused", "guest_used", upload(guest).json()["detail"]["reason"])
        runner.section("Owners")
        mine = client.get("/api/me/reports", headers=priya).json()["reports"]
        runner.check("Priya sees her two reports", 2, len(mine))
        runner.check("the guest can't open Priya's report", 404,
                     client.get(f"/api/status/{mine[0]['report_id']}", headers=guest).status_code)
    runner.finish()


if __name__ == "__main__":
    main()
