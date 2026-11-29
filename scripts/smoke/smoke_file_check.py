"""Smoke test for backend/agents/file_check.py and POST /api/preview. Offline: no AI is ever called.

Run from the project root:
    python -m scripts.smoke.smoke_file_check
"""
import json
import logging
import os
import tempfile

from fastapi.testclient import TestClient

from backend.agents.file_check import judge_all_targets
from backend.app import create_app
from backend.utils.file_handler import load_file
from backend.utils.job_runner import JobRunner
from backend.utils.report_store import ReportStore, is_report_id
from scripts.smoke.common import SmokeRunner
from tests.llm_fakes import ScriptedClient


def main() -> None:
    logging.disable(logging.CRITICAL)
    runner = SmokeRunner("file_check: targets and questions before any paid call")
    shop = open("tests/sample_data/shop_orders.csv", "rb").read()
    verdicts = {v.column: v for v in judge_all_targets(load_file(shop, "shop_orders.csv").df)}

    runner.section("shop_orders.csv: every column as a target")
    runner.check("suitable", 10, sum(v.level == "ok" for v in verdicts.values()))
    runner.check("with a warning", ["basket_items", "delivery_days", "loyalty_points", "support_calls"],
                 sorted(c for c, v in verdicts.items() if v.level == "warning"))
    runner.check("order_id (was passing as regression)", ("blocked", "looks like an ID (a different value in every row)"),
                 (verdicts["order_id"].level, verdicts["order_id"].reason))
    runner.check("order_date (was called an ID or free text)", "holds dates", verdicts["order_date"].reason)
    runner.check("loyalty_points (was passing at 93.3% missing)",
                 ["missing in 280 of 300 rows (93.3%), so a model could only learn from 20 rows"], verdicts["loyalty_points"].warnings)

    store = ReportStore(tempfile.mkdtemp())
    jobs = JobRunner(store, client=ScriptedClient([]))
    with TestClient(create_app(store, jobs)) as client:
        runner.section("The API refuses before queueing")
        body = client.post("/api/preview", files={"file": ("shop_orders.csv", shop)}).json()
        runner.check("preview answers with an ID and no questions", (32, []), (len(body["preview_id"]), body["questions"]))
        refused = client.post("/api/analyze", data={"preview_id": body["preview_id"], "config": json.dumps({"target_column": "notes"})})
        runner.check("blocked target: 400 with the reason", (400, "The column 'notes' can't be predicted: it holds text with 300 different values: free text or an ID."),
                     (refused.status_code, refused.json()["detail"]))
        runner.check("no job was started", [], [n for n in os.listdir(store.root) if is_report_id(n)])
    runner.finish()


if __name__ == "__main__":
    main()
