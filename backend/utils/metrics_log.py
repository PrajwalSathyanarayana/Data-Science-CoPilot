"""Utility — writes one line per analysis to metrics/runs.jsonl: how big, how fast, how many tokens, what it cost.

These lines are the raw material for the project's speed, cost and reliability numbers. They never hold data
from the upload, column names or the file name: only sizes, counts, timings and outcomes.
"""
import json
import logging
import os
import threading
from typing import Any, Dict, List, Optional, Sequence

from ..config import MODEL_PRICES_PER_MILLION, METRICS_LOG_PATH
from ..models import AnalysisRun, JobRecord, LLMResponse
from .report_store import utc_now
from .token_manager import estimate_tokens

logger = logging.getLogger(__name__)


def call_cost_usd(call: LLMResponse) -> Optional[float]:
    """The price of one call, or None when the answering model has no price in config."""
    prices = MODEL_PRICES_PER_MILLION.get(call.model)
    if prices is None:
        return None
    input_price, output_price = prices
    return (call.input_tokens * input_price + call.output_tokens * output_price) / 1_000_000


def llm_totals(calls: Sequence[LLMResponse]) -> Dict[str, Any]:
    costs = [call_cost_usd(call) for call in calls]
    unpriced = sorted({call.model for call, cost in zip(calls, costs) if cost is None})
    if unpriced:
        logger.warning("No price in config for model(s) %s; cost left out", unpriced)
    return {
        "calls": len(calls),
        "input_tokens": sum(call.input_tokens for call in calls),
        "estimated_input_tokens": sum(call.estimated_input_tokens for call in calls),
        "output_tokens": sum(call.output_tokens for call in calls),
        "latency_ms": sum(call.latency_ms for call in calls),
        "models": sorted({call.model for call in calls}),
        "fallback_used": any(call.fallback_used for call in calls),
        "cost_usd": None if unpriced else round(sum(cost for cost in costs if cost is not None), 6),
    }


def run_line(
    job: JobRecord,
    file_type: str,
    file_bytes: int,
    queue_wait_ms: int,
    job_ms: int,
    run: Optional[AnalysisRun] = None,
    rows: Optional[int] = None,
    columns: Optional[int] = None,
    failure: Optional[str] = None,
) -> Dict[str, Any]:
    """Everything worth measuring about one analysis, as one JSON-ready dict."""
    line: Dict[str, Any] = {
        "logged_at": utc_now().isoformat(),
        "report_id": job.report_id,
        "status": job.status,
        "failure": failure,  # "file_unreadable" | "unknown_target" | "unexpected" | None
        "file": {"type": file_type, "bytes": file_bytes, "rows": rows, "columns": columns},
        "queue_wait_ms": queue_wait_ms,
        "job_ms": job_ms,
    }
    if run is not None:
        planner_calls = [call for call in run.llm_calls if call.agent == "planner"]
        summaries = sum(estimate_tokens(result.summary) for result in run.tool_results)
        payloads = sum(estimate_tokens(json.dumps(result.payload)) for result in run.tool_results)
        failed: List[str] = [result.tool_name for result in run.tool_results if not result.success]
        line.update({
            "step_timings_ms": run.step_timings_ms,
            "llm": llm_totals(run.all_llm_calls),
            "planner": {
                "source": run.plan.plan_source,
                "fallback_reason": run.plan.fallback_reason,
                # Answer passed every check on the first call (no retry, no fallback)
                "valid_first_try": run.plan.plan_source == "planner" and len(planner_calls) == 1,
                "target_source": run.plan.target_source,
                "problem_type": run.plan.problem_type,
                "problem_type_source": run.plan.problem_type_source,
                "focus_columns": len(run.plan.focus_columns),
                "flags": len(run.plan.flags),
            },
            "tools": {"ran": len(run.tool_results), "failed": failed, "finished_early": run.finished_early},
            "insights": None if run.insights is None else {
                "source": run.insights.source,
                "fallback_reason": run.insights.fallback_reason,
                "kept": len(run.insights.insights),
                "fallback_findings": len(run.insights.fallback_findings),
                **run.insights.stats.model_dump(),
            },
            "suggestions": None if run.suggestions is None else {
                "hypotheses_source": run.suggestions.hypotheses_source,
                "models_source": run.suggestions.models_source,
                "fallback_reason": run.suggestions.fallback_reason,
                "section": run.suggestions.section,
                "hypotheses": len(run.suggestions.hypotheses),
                "models": len(run.suggestions.models),
                "readiness": run.suggestions.readiness.level,
                "blocked_by_python": run.suggestions.readiness.blocked_by_python,
                **run.suggestions.stats.model_dump(),
            },
            "pdf": None if run.pdf is None else {
                "ok": run.pdf.ok,
                "pages": run.pdf.pages,
                "charts_placed": run.pdf.charts_placed,
                "charts_failed": len(run.pdf.charts_failed),
            },
            "critic": None if run.critic is None else {
                "status": run.critic.status,
                "show_note": run.critic.show_note,
                **run.critic.stats.model_dump(),
            },
            # What the LLM gets (summaries) vs the full results, in estimated tokens: the compression metric
            "tokens_est": {"summaries": summaries, "payloads": payloads},
        })
    return line


class MetricsLog:
    """Appends lines to a JSON Lines file. Safe from several threads; a failed write never fails the analysis."""

    def __init__(self, path: str = METRICS_LOG_PATH) -> None:
        self.path = path
        self._lock = threading.Lock()

    def write(self, line: Dict[str, Any]) -> None:
        try:
            with self._lock:
                os.makedirs(os.path.dirname(self.path), exist_ok=True)
                with open(self.path, "a", encoding="utf-8") as handle:
                    handle.write(json.dumps(line, allow_nan=False) + "\n")
        except (OSError, TypeError, ValueError):
            logger.exception("Could not write the metrics line for %s", line.get("report_id"))

    def read(self) -> List[Dict[str, Any]]:
        if not os.path.exists(self.path):
            return []
        with open(self.path, encoding="utf-8") as handle:
            return [json.loads(text) for text in handle if text.strip()]
