"""Analyse one file through the real API, with real Claude calls. COSTS MONEY (about $0.12 per file).

Runs the app in-process (the same routes, job runner and storage a server would use), uploads one file, follows
its progress, then prints the plan, every tool's outcome, the insights, the timings, the tokens and the cost. The
report is saved in reports/<report_id>/ and one line is added to metrics/runs.jsonl. Run from the project root:
    python -m scripts.analyze_file --confirm
    python -m scripts.analyze_file --confirm --file tests/sample_data/shop_orders.csv
Needs ANTHROPIC_API_KEY and DOWNLOAD_SIGNING_KEY in .env.
"""
import argparse
import json
import logging
import os
import time

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.utils.job_runner import JobRunner
from backend.utils.metrics_log import MetricsLog
from backend.utils.report_store import ReportStore

POLL_SECONDS = 0.5
TIMEOUT_SECONDS = 600


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--confirm", action="store_true", help="required: confirms this makes real, paid Claude calls")
    parser.add_argument("--file", default="tests/sample_data/weather_ddmm.csv")
    parser.add_argument("--config", default='{"date_dayfirst": true}', help="the upload's settings as JSON")
    args = parser.parse_args()
    if not args.confirm:
        print("This makes real Claude calls and costs money. Add --confirm to run it.")
        return

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    store, metrics = ReportStore(), MetricsLog()
    runner = JobRunner(store, metrics=metrics)  # no client given: the real Claude client
    with open(args.file, "rb") as handle:
        data = handle.read()

    with TestClient(create_app(store, runner)) as client:
        print(f"Uploading {os.path.basename(args.file)} ({len(data):,} bytes), settings {args.config}")
        start = time.perf_counter()
        response = client.post("/api/analyze", files={"file": (os.path.basename(args.file), data)}, data={"config": args.config})
        print(f"  answered {response.status_code} in {(time.perf_counter() - start) * 1000:.0f} ms: {response.json()}")
        if response.status_code != 202:
            return
        report_id = response.json()["report_id"]

        # Follow the progress the way the website will
        last_step = None
        while True:
            status = client.get(f"/api/status/{report_id}").json()
            if status["step"] != last_step:
                print(f"  {time.perf_counter() - start:6.1f} s  {status['status']:8} {status['step']}")
                last_step = status["step"]
            if status["status"] in ("done", "failed") or time.perf_counter() - start > TIMEOUT_SECONDS:
                break
            time.sleep(POLL_SECONDS)

        if status["status"] != "done":
            print(f"\nResult: {status['status'].upper()} - {status.get('error')}")
        else:
            # The full results, read from the server's store: this script is a developer tool, so it shows the
            # internals the website never receives
            result = store.load_analysis(report_id)
            plan = result["plan"]
            print("\nPlan")
            print(f"  source: {plan['plan_source']}" + (f" ({plan['fallback_reason']})" if plan["fallback_reason"] else ""))
            print(f"  target: {plan['target_column']} (chosen by: {plan['target_source']})")
            print(f"  problem type: {plan['problem_type']} (decided by: {plan['problem_type_source']})")
            print(f"  focus columns: {plan['focus_columns']}")
            print(f"  rationale: {plan['rationale']}")
            print("\nTools")
            for tool in result["tool_results"]:
                print(f"  {'PASS' if tool['success'] else 'FAIL'} {tool['tool_name']}" + ("" if tool["success"] else f": {tool['error']}"))
            insights = result["insights"]
            print("\nInsights")
            print(f"  source: {insights['source']}" + (f" ({insights['fallback_reason']})" if insights["fallback_reason"] else ""))
            print(f"  stats: {insights['stats']}")
            critic = result.get("critic") or {}
            print(f"  review: {critic.get('status')}, note shown: {critic.get('show_note')}, stats: {critic.get('stats')}")
            for change in critic.get("changes", []):
                print(f"    round {change['round']}, insight {change['number']}: {change['problem']} -> {change['outcome']}"
                      f" ({change['reason']})")
            for item in insights["insights"]:
                key = " [KEY]" if item["key_finding"] else ""
                print(f"  {item['number']}. [{item['category']}]{key} {item['headline']}")
                print(f"     Details: {item['detail']}")
            for finding in insights["fallback_findings"]:
                print(f"  - [{finding['category']}] {finding['text']}")
            suggestions = result.get("suggestions") or {}
            readiness = suggestions.get("readiness") or {}
            print(f"\nWhat to test next ({suggestions.get('hypotheses_source')})")
            for item in suggestions.get("hypotheses", []):
                print(f"  {item['number']}. {item['statement']}\n     Check: {item['how_to_check']}")
            title = "Ways to find groups" if suggestions.get("section") == "groups" else "Models to try"
            print(f"\n{title} ({suggestions.get('models_source')}), readiness: {readiness.get('level')}")
            for reason in readiness.get("reasons", []) + readiness.get("cautions", []):
                print(f"  ! {reason}")
            for item in suggestions.get("models", []):
                print(f"  {item['number']}. {item['display_name']} ({item['class_name']}): {item['why']}")
            if suggestions.get("choose_target_hint"):
                print("  Choose a column to predict and re-run to get model suggestions (uses 1 report).")
            print(f"\nFinished early: {result['finished_early']}" + (f" ({result['finish_reason']})" if result["finish_reason"] else ""))
            download = client.get(status["downloads"]["notebook.ipynb"])
            print(f"Notebook download with its signed link: {download.status_code} ({len(download.content):,} bytes)")
            print(f"Report saved in reports/{report_id}/")

    line = next(entry for entry in reversed(metrics.read()) if entry["report_id"] == report_id)
    print("\nMetrics line (added to metrics/runs.jsonl):")
    print(json.dumps(line, indent=2))
    if "llm" in line:
        llm = line["llm"]
        print(f"\nLLM: {llm['calls']} call(s), {llm['input_tokens']:,} input tokens (estimated {llm['estimated_input_tokens']:,}), "
              f"{llm['output_tokens']:,} output tokens, {llm['latency_ms']:,} ms, cost ${llm['cost_usd']}")
        print(f"Whole job: {line['job_ms']:,} ms")


if __name__ == "__main__":
    main()
