"""Whether the file can support a model: measured by Python, blocked only where no model could learn anything.

The measurements reuse what the tools already decided: the correlation tool's usable columns (IDs, free text and
constant columns are already left out there) and its near-copies of the target (columns that give the answer
away). They go to the LLM as tagged facts, so it can judge the cases in between and write cautions with real
numbers. Python only blocks the clear cases: one value in the target, too few rows, a class with almost no rows,
or nothing to learn from.
"""
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from ..config import READY_MIN_CLASS_ROWS, READY_MIN_FEATURES, READY_MIN_ROWS
from ..models import AnalysisRun, Readiness, ToolResult
from ..utils.json_safe import to_json_safe
from .model_choices import model_kind

READINESS_SOURCE = "model_readiness"
NAMES_LISTED_MAX = 20  # usable columns named in the facts; the count is always given


def _tool_payload(run: AnalysisRun, name: str) -> Optional[Dict[str, Any]]:
    result = next((r for r in run.tool_results if r.tool_name == name), None)
    return result.payload if result is not None and result.success else None


def _feature_columns(run: AnalysisRun, df: pd.DataFrame, target: Optional[str]) -> Tuple[List[str], List[str]]:
    """(usable columns besides the target, columns that copy the target).

    From the correlation tool when it ran; otherwise every column with more than one value, as a rough guide.
    """
    correlation = _tool_payload(run, "correlation_analyzer")
    if correlation is None:
        usable = [str(c) for c in df.columns if str(c) != target and df[c].nunique(dropna=True) > 1]
        return usable, []
    leaks = [
        next(c for c in pair["columns"] if c != target)
        for pair in correlation.get("pairs", [])
        if target is not None and pair.get("involves_target") and pair.get("near_duplicate")
    ]
    usable = [c["name"] for c in correlation.get("measured_columns", []) if c["name"] != target and c["name"] not in leaks]
    return usable, list(dict.fromkeys(leaks))


def assess_readiness(run: AnalysisRun, df: pd.DataFrame) -> Tuple[Readiness, ToolResult]:
    """Python's readiness verdict, and the measurements as a summary the fact sheet can tag."""
    target = run.plan.target_column
    kind = model_kind(run.plan)
    usable, leaks = _feature_columns(run, df, target)
    lines: List[str] = [f"Rows in the file: {len(df):,}"]
    reasons: List[str] = []
    payload: Dict[str, Any] = {"rows": len(df), "usable_columns": usable, "leaking_columns": leaks}

    min_features = READY_MIN_FEATURES if target is not None else max(READY_MIN_FEATURES, 2)
    shown = ", ".join(usable[:NAMES_LISTED_MAX]) + (" ..." if len(usable) > NAMES_LISTED_MAX else "")
    lines.append(f"Usable columns besides the target: {len(usable)} ({shown or 'none'})")
    if leaks:
        lines.append(f"Columns that copy the target, to leave out of a model: {', '.join(leaks)}")

    if target is not None and target in df.columns:
        values = df[target].dropna()
        payload["target_rows"] = len(values)
        lines.append(f"Rows with a value in {target}: {len(values):,}; missing: {len(df) - len(values):,}")
        if kind is None:
            reasons.append(f"The kind of values in {target} isn't clear, so no model type can be matched to it.")
        if len(values) < READY_MIN_ROWS:
            reasons.append(f"Only {len(values):,} rows have a value in {target}; a model needs at least {READY_MIN_ROWS}.")
        if kind == "classifier":
            counts = values.astype(str).value_counts()
            payload["class_rows"] = {str(k): int(v) for k, v in counts.items()}
            for label, count in counts.head(10).items():
                lines.append(f"- {target} = '{label}': {int(count):,} rows")
            if len(counts) < 2:
                reasons.append(f"{target} has only one value, so there is nothing to tell apart.")
            elif int(counts.iloc[-1]) < READY_MIN_CLASS_ROWS:
                reasons.append(
                    f"Only {int(counts.iloc[-1])} rows have '{counts.index[-1]}' in {target}; "
                    "a model can't learn that answer from so few."
                )

    if len(usable) < min_features:
        what = f"to predict {target}" if target is not None else "to find groups with"
        reasons.append(f"There are no usable columns {what} (IDs, free text, constant and copied columns are left out).")

    summary = ToolResult(tool_name=READINESS_SOURCE, success=True, payload=to_json_safe(payload), summary="\n".join(lines))
    if reasons:
        return Readiness(level="not_ready", blocked_by_python=True, reasons=reasons), summary
    return Readiness(level="ready"), summary
