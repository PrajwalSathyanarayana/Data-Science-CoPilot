"""Developer tool — fetch a report's full results (analysis.json) and save them on this computer.

With Supabase in .env, it reads the private bucket's internal/<report_id>/analysis.json using the server's secret
key; otherwise it reads the local reports folder. The website and its users can never get this file.
Free: no AI calls.

Run from the project root:
    python -m scripts.fetch_analysis <report_id>
The file is saved to reports/<report_id>/analysis.json (the reports folder is never committed).
"""
import json
import os
import sys

from backend.models import AnalysisRun
from backend.utils.accounts_setup import files_from_config
from backend.utils.metrics_log import llm_totals
from backend.utils.report_files import LocalFiles
from backend.utils.report_store import ANALYSIS_FILE, ReportStore, is_report_id


def main() -> None:
    if len(sys.argv) != 2 or not is_report_id(sys.argv[1]):
        sys.exit("Usage: python -m scripts.fetch_analysis <report_id>   (the 32-character ID)")
    report_id = sys.argv[1]
    store = ReportStore()
    remote = files_from_config(store=store)
    files = remote or LocalFiles(store)
    print(f"Reading from {'Supabase Storage' if remote else 'the local reports folder'}")

    saved = files.analysis(report_id)
    if saved is None:
        sys.exit(f"No analysis.json for report {report_id}")
    if remote is not None:
        os.makedirs(store.folder(report_id), exist_ok=True)
        with open(os.path.join(store.folder(report_id), ANALYSIS_FILE), "w", encoding="utf-8") as handle:
            json.dump(saved, handle, indent=2)

    run = AnalysisRun.model_validate(saved)
    totals = llm_totals(run.all_llm_calls)
    insights = run.insights.insights if run.insights is not None else []
    print(f"Saved:        {os.path.join(store.folder(report_id), ANALYSIS_FILE)}")
    print(f"Plan:         {run.plan.plan_source}{' (' + run.plan.fallback_reason + ')' if run.plan.fallback_reason else ''}")
    print(f"Tools:        {sum(r.success for r in run.tool_results)} of {len(run.tool_results)} succeeded")
    print(f"Insights:     {len(insights)} ({run.insights.source if run.insights is not None else 'none'})")
    print(f"AI calls:     {totals['calls']}, {totals['input_tokens']} input / {totals['output_tokens']} output tokens")
    print(f"Cost:         ${totals.get('cost_usd') or 0:.4f}")


if __name__ == "__main__":
    main()
