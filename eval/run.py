"""Run Strata on the benchmark: the 25 real files, the 10 fault copies, and repeats of 5 files.

Run from the project root, after `python -m eval.download` and `python -m eval.faults`:
    python -m eval.run --dry                        free: a stand-in for Claude that declines everything
    python -m eval.run --dry --only iris adult      just these
    python -m eval.run --live --confirm             real Claude calls: COSTS MONEY (about $10-15 for all 45)

Strata runs in-process exactly as the server runs it (the same upload route, job runner and storage), with
accounts off. Every file is uploaded the way a new user would: no target chosen, no settings, so Strata has to
find the target itself. Results go to eval/runs/<when>-<mode>/ (not committed): run.json lists every upload
with its outcome, time and cost; reports/<report_id>/ holds Strata's full results (analysis.json, PDF, notebook).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from eval import download as dl
from eval import faults as F

EVAL_DIR = Path(__file__).resolve().parent
RUNS_DIR = EVAL_DIR / "runs"
REPEATED = ["titanic", "adult", "wine-quality", "bike-sharing", "air-quality"]  # 3 runs each: is Strata consistent?
REPEAT_RUNS = 3
UPLOAD_SETTINGS = "{}"  # a new user's upload: no target, nothing else chosen
POLL_SECONDS = 1.0
TIMEOUT_SECONDS = 900
ESTIMATED_COST_PER_FILE_USD = 0.30


@dataclass(frozen=True)
class Upload:
    name: str  # unique in a run: slug, fault name, or slug#2 for a repeat
    group: str  # clean | fault | repeat
    path: Path
    expect: str  # analysed | refused_too_large


def uploads(only: set[str] | None = None, data_dir: Path = dl.DATA_DIR) -> list[Upload]:
    """Every upload in a full run, in order: clean files, fault copies, then the repeats."""
    datasets = dl.load_manifest()
    sources = {d["slug"]: d for d in datasets}
    items = [Upload(d["slug"], "clean", dl.saved_path(d, data_dir), d.get("expect", "analysed")) for d in datasets]
    items += [Upload(f.name, "fault", F.fault_path(f, sources[f.source], data_dir), "analysed") for f in F.FAULTS]
    for slug in REPEATED:
        for n in range(2, REPEAT_RUNS + 1):
            items.append(Upload(f"{slug}#{n}", "repeat", dl.saved_path(sources[slug], data_dir), "analysed"))
    if only:
        items = [u for u in items if u.name in only or u.name.split("#")[0] in only]
    return items


def git_commit() -> str:
    """The commit being measured, marked when files are changed but not committed."""
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                                check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--", "backend"], capture_output=True, text=True,
                               check=True).stdout.strip()
        return commit + ("+changes" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def run_one(client, store, metrics, upload: Upload) -> dict:
    """Upload one file, follow it to the end, and return what happened (never raises for a failed report)."""
    data = upload.path.read_bytes()
    record = {"name": upload.name, "group": upload.group, "file": upload.path.name, "bytes": len(data),
              "expect": upload.expect}
    start = time.perf_counter()
    response = client.post("/api/analyze", files={"file": (upload.path.name, data)},
                           data={"config": UPLOAD_SETTINGS})
    record["http_status"] = response.status_code
    if response.status_code != 202:
        record.update(status="refused", error=response.json().get("detail"),
                      seconds=round(time.perf_counter() - start, 1))
        record["as_expected"] = upload.expect == "refused_too_large" and response.status_code == 413
        return record

    report_id = response.json()["report_id"]
    while True:
        status = client.get(f"/api/status/{report_id}").json()
        if status["status"] in ("done", "failed") or time.perf_counter() - start > TIMEOUT_SECONDS:
            break
        time.sleep(POLL_SECONDS)
    record.update(report_id=report_id, status=status["status"], error=status.get("error"),
                  seconds=round(time.perf_counter() - start, 1))
    record["as_expected"] = upload.expect == "analysed" and status["status"] == "done"
    line = next((e for e in reversed(metrics.read()) if e.get("report_id") == report_id), {})
    llm = line.get("llm") or {}
    record["cost_usd"] = llm.get("cost_usd", 0.0)
    record["llm_calls"] = llm.get("calls", 0)
    if status["status"] == "done":
        plan = store.load_analysis(report_id)["plan"]
        record["suggested_target"] = plan.get("target_column")
        record["problem_type"] = plan.get("problem_type")
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Strata on the benchmark datasets.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry", action="store_true", help="free: Claude is replaced by a stand-in that declines")
    mode.add_argument("--live", action="store_true", help="real Claude calls (needs --confirm): costs money")
    parser.add_argument("--confirm", action="store_true", help="confirms a --live run may spend money")
    parser.add_argument("--only", nargs="+", help="run only these names (slugs or fault names)")
    args = parser.parse_args(argv)

    items = uploads(set(args.only) if args.only else None)
    if not items:
        print("Nothing to run: no names matched --only")
        return 1
    missing = [u.path.name for u in items if not u.path.exists()]
    if missing:
        print(f"Missing files (run python -m eval.download and python -m eval.faults first): {missing}")
        return 1
    if args.live and not args.confirm:
        print(f"A live run makes real Claude calls: {len(items)} uploads, roughly "
              f"${len(items) * ESTIMATED_COST_PER_FILE_USD:.0f}. Add --confirm to run it.")
        return 1

    # Imported here so --help and the checks above work without the server's settings
    from fastapi.testclient import TestClient

    from backend.app import create_app
    from backend.config import AGENT_LLM_SETTINGS
    from backend.utils.fake_ai import DecliningClient
    from backend.utils.job_runner import JobRunner
    from backend.utils.metrics_log import MetricsLog
    from backend.utils.report_store import ReportStore

    mode_name = "live" if args.live else "dry"
    run_dir = RUNS_DIR / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{mode_name}"
    run_dir.mkdir(parents=True)
    store = ReportStore(str(run_dir / "reports"))
    metrics = MetricsLog(str(run_dir / "metrics.jsonl"))
    runner = JobRunner(store, metrics=metrics, client=None if args.live else DecliningClient())
    run = {
        "mode": mode_name,
        "started": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "commit": git_commit(),
        "models": {agent: s.get("model") for agent, s in AGENT_LLM_SETTINGS.items()},
        "upload_settings": json.loads(UPLOAD_SETTINGS),
        "uploads": [],
    }
    print(f"{mode_name.upper()} run of {len(items)} uploads -> {run_dir.relative_to(EVAL_DIR.parent)}")

    with TestClient(create_app(store, runner, fake_ai=False)) as client:
        for upload in items:
            record = run_one(client, store, metrics, upload)
            run["uploads"].append(record)
            # Saved after every upload, so a stopped run keeps what it finished
            (run_dir / "run.json").write_text(json.dumps(run, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            verdict = "PASS" if record["as_expected"] else "FAIL"
            detail = record.get("suggested_target") or record.get("error") or ""
            print(f"{verdict}  {upload.name:<30} {record['status']:<8} {record['seconds']:>6} s  "
                  f"${record.get('cost_usd', 0):.3f}  {str(detail)[:60]}")

    done = run["uploads"]
    run["finished"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    run["total_cost_usd"] = round(sum(r.get("cost_usd", 0) for r in done), 4)
    (run_dir / "run.json").write_text(json.dumps(run, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    ok = sum(r["as_expected"] for r in done)
    print(f"\n{ok} of {len(done)} uploads went as expected; cost ${run['total_cost_usd']:.2f}")
    return 0 if ok == len(done) else 1


if __name__ == "__main__":
    sys.exit(main())
