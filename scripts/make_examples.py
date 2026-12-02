"""Make the four sample reports on made-up data, with real Claude calls. COSTS MONEY (about $0.15-0.25 each).

Runs each file in samples/ through the real app in-process (the same routes, job runner and storage a server
uses), with the settings in backend/utils/examples.py, and saves what the website needs in examples/<slug>/:
report.json, report.pdf, notebook.ipynb and meta.json. A sample is replaced only when its new run finished with
both downloads, so a failed run never leaves a half-made sample. Each run also adds a line to metrics/runs.jsonl.
Run from the project root:
    python -m scripts.make_examples --confirm
    python -m scripts.make_examples --confirm --only city-energy-daily
    python -m scripts.make_examples --rebuild     (free: no Claude calls)
Needs ANTHROPIC_API_KEY and DOWNLOAD_SIGNING_KEY in .env. Commit examples/ afterwards.

--rebuild remakes only report.pdf and notebook.ipynb from each sample's saved run (reports/<report_id>/
analysis.json on the computer that made it), for when the PDF or notebook layout changes. The findings stay
exactly the same.
"""
import argparse
import json
import logging
import os
import shutil
import sys
import tempfile
import time
from datetime import datetime
from typing import Any, Dict, Optional

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.config import EXAMPLES_DIR, REPORTS_DIR
from backend.models.analysis_run import AnalysisRun
from backend.tools.notebook_generator import generate_notebook
from backend.utils.file_handler import load_file
from backend.utils.report_builder import build_pdf
from backend.utils.examples import BY_SLUG, EXAMPLE_DOWNLOADS, EXAMPLES, Example
from backend.utils.job_runner import JobRunner
from backend.utils.metrics_log import MetricsLog
from backend.utils.report_store import ReportStore

SAMPLES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "samples")
POLL_SECONDS = 0.5
TIMEOUT_SECONDS = 600


def run_one(client: TestClient, store: ReportStore, metrics: MetricsLog, example: Example) -> Dict[str, Any]:
    """Analyse one sample file and, when it worked, replace examples/<slug>/ with the new report."""
    path = os.path.join(SAMPLES_DIR, example.file)
    with open(path, "rb") as handle:
        data = handle.read()
    print(f"\n{example.slug}: {example.file} ({len(data):,} bytes), settings {json.dumps(example.config)}")
    start = time.perf_counter()
    response = client.post("/api/analyze", files={"file": (example.file, data)}, data={"config": json.dumps(example.config)})
    if response.status_code != 202:
        return {"ok": False, "why": f"upload answered {response.status_code}: {response.text}"}
    report_id = response.json()["report_id"]

    last_step: Optional[str] = None
    while True:
        status = client.get(f"/api/status/{report_id}").json()
        if status["step"] != last_step:
            print(f"  {time.perf_counter() - start:6.1f} s  {status['status']:8} {status['step']}")
            last_step = status["step"]
        if status["status"] in ("done", "failed") or time.perf_counter() - start > TIMEOUT_SECONDS:
            break
        time.sleep(POLL_SECONDS)
    seconds = time.perf_counter() - start
    line = next((entry for entry in reversed(metrics.read()) if entry["report_id"] == report_id), {})
    cost = (line.get("llm") or {}).get("cost_usd")

    if status["status"] != "done":
        return {"ok": False, "why": f"{status['status']}: {status.get('error')}", "cost": cost, "seconds": seconds}
    folder = store.folder(report_id)
    missing = [name for name in EXAMPLE_DOWNLOADS if not os.path.isfile(os.path.join(folder, name))]
    if missing:
        return {"ok": False, "why": f"finished without {', '.join(missing)}", "cost": cost, "seconds": seconds}

    # Written next to the old sample first, then swapped in, so the old one stays until the new one is complete
    target = os.path.join(EXAMPLES_DIR, example.slug)
    fresh = target + ".new"
    shutil.rmtree(fresh, ignore_errors=True)
    os.makedirs(fresh)
    with open(os.path.join(fresh, "report.json"), "w", encoding="utf-8") as handle:
        # One line, as the server saves every report: the page reads it, nobody downloads it
        json.dump(status["result"], handle, ensure_ascii=False, separators=(",", ":"))
    meta = {"report_id": report_id, "dataset_name": status["dataset_name"], "created_at": status["created_at"],
            "finished_at": status["finished_at"], "settings": example.config}
    with open(os.path.join(fresh, "meta.json"), "w", encoding="utf-8") as handle:
        json.dump(meta, handle, indent=1)
    for name in EXAMPLE_DOWNLOADS:
        shutil.copyfile(os.path.join(folder, name), os.path.join(fresh, name))
    shutil.rmtree(target, ignore_errors=True)
    os.replace(fresh, target)

    plan = status["result"]["plan"]
    insights = status["result"].get("insights", [])
    print(f"  target: {plan.get('target_column')} ({plan['problem_type']}), {len(insights)} insights, "
          f"{len(status['result'].get('charts', []))} charts")
    return {"ok": True, "cost": cost, "seconds": seconds, "insights": len(insights)}


def rebuild_one(example: Example) -> Dict[str, Any]:
    """Remake one sample's PDF and notebook from its saved run, then swap them in. No Claude calls."""
    folder = os.path.join(EXAMPLES_DIR, example.slug)
    try:
        with open(os.path.join(folder, "meta.json"), encoding="utf-8") as handle:
            meta = json.load(handle)
    except OSError:
        return {"ok": False, "why": "not made yet: run it with --confirm first"}
    saved = os.path.join(REPORTS_DIR, meta["report_id"], "analysis.json")
    if not os.path.isfile(saved):
        return {"ok": False, "why": f"its saved run isn't on this computer ({saved}): remake it with --confirm"}
    with open(saved, encoding="utf-8") as handle:
        run = AnalysisRun.model_validate(json.load(handle))
    with open(os.path.join(SAMPLES_DIR, example.file), "rb") as handle:
        loaded = load_file(handle.read(), example.file)

    # Built in a folder beside the sample (same drive), so the finished files can be swapped in
    with tempfile.TemporaryDirectory(dir=EXAMPLES_DIR) as work:
        # The notebook is built from the tools' results, as the job builds it (before its own result was added)
        payloads = {r.tool_name: r.payload for r in run.tool_results if r.success and r.tool_name != "notebook_generator"}
        notebook = generate_notebook(
            loaded, meta["dataset_name"], meta["report_id"], tool_payloads=payloads, output_dir=work,
            insights=run.insights.insights if run.insights is not None else [], suggestions=run.suggestions,
            flags=run.plan.flags, date_dayfirst=example.config.get("date_dayfirst"),
        )
        if not notebook.success:
            return {"ok": False, "why": f"the notebook failed: {notebook.error}"}
        pdf = build_pdf(run, meta["dataset_name"], datetime.fromisoformat(meta["created_at"]), os.path.join(work, "report.pdf"))
        if not pdf.ok or pdf.charts_failed:
            return {"ok": False, "why": f"the PDF failed: {pdf.error or pdf.charts_failed}"}
        for name in EXAMPLE_DOWNLOADS:
            os.replace(os.path.join(work, name), os.path.join(folder, name))
    print(f"  {example.slug}: {pdf.pages} pages, {pdf.charts_placed} charts placed")
    return {"ok": True}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--confirm", action="store_true", help="required: confirms this makes real, paid Claude calls")
    parser.add_argument("--only", action="append", choices=sorted(BY_SLUG), help="make only this sample (repeatable)")
    parser.add_argument("--rebuild", action="store_true", help="free: remake only the PDFs and notebooks from the saved runs")
    args = parser.parse_args()
    chosen = [example for example in EXAMPLES if not args.only or example.slug in args.only]
    if args.rebuild:
        print("Remaking the PDFs and notebooks from the saved runs (no Claude calls)")
        rebuilt = {example.slug: rebuild_one(example) for example in chosen}
        for slug, result in rebuilt.items():
            print(f"  {'PASS' if result['ok'] else 'FAIL'} {slug}" + ("" if result["ok"] else f": {result['why']}"))
        if not all(result["ok"] for result in rebuilt.values()):
            sys.exit(1)
        return
    if not args.confirm:
        print("This makes real Claude calls and costs money (about $0.60-1.00 for all four). Add --confirm to run it.")
        return

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    store, metrics = ReportStore(), MetricsLog()
    runner = JobRunner(store, metrics=metrics)  # no client given: the real Claude client
    os.makedirs(EXAMPLES_DIR, exist_ok=True)

    results = {}
    with TestClient(create_app(store, runner)) as client:
        for example in chosen:
            results[example.slug] = run_one(client, store, metrics, example)

    print("\nSummary")
    total = 0.0
    for slug, result in results.items():
        cost = result.get("cost")
        total += cost or 0.0
        money = f"${cost:.4f}" if cost is not None else "cost unknown"
        seconds = f"{result['seconds']:.0f} s" if "seconds" in result else "-"
        if result["ok"]:
            print(f"  PASS {slug}: {result['insights']} insights, {money}, {seconds}")
        else:
            print(f"  FAIL {slug}: {result['why']} ({money}, {seconds}); the previous sample, if any, was kept")
    print(f"  Total cost: ${total:.4f}")
    if not all(result["ok"] for result in results.values()):
        sys.exit(1)
    print("\nDone. Check the pages at /samples/<slug>, then commit the examples/ folder.")


if __name__ == "__main__":
    main()
