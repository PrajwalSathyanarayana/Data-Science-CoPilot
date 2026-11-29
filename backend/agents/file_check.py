"""The quick file check (no AI, no cost): which columns can be predicted, and which questions this file needs.

Run when a file is chosen, and again by the server before an analysis is queued, so a column that can't be
predicted is refused before anything is spent. It reuses the rules the analysis itself uses: the tools' ID rule,
the planner's date reading and target rule, and the loader's record of mixed units.
"""
from typing import List, Optional

import numpy as np
import pandas as pd

from ..config import READY_MIN_CLASS_ROWS, TARGET_FAR_VALUE_IQR, TARGET_WARN_MISSING_SHARE
from ..models import FileQuestion, TargetVerdict
from ..utils.column_rules import looks_like_id
from ..utils.file_handler import LoadedFile
from ..utils.formatting import format_number, format_pct
from .planner import read_date_column
from .planner_context import check_target

UNCLEAR_LABEL = "Classification or regression (Strata will choose)"
PROBLEM_LABELS = {"classification": "Classification", "regression": "Regression", "unclear": UNCLEAR_LABEL}


def _holds_dates(series: pd.Series) -> bool:
    return pd.api.types.is_datetime64_any_dtype(series) or read_date_column(series) is not None


def _far_values(values: pd.Series) -> Optional[str]:
    """A warning when a few numbers sit far from all the others (one 200 among 1-to-7 counts)."""
    q1, q3 = values.quantile(0.25), values.quantile(0.75)
    spread = q3 - q1
    if spread <= 0:
        return None
    far = values[(values > q3 + TARGET_FAR_VALUE_IQR * spread) | (values < q1 - TARGET_FAR_VALUE_IQR * spread)]
    if far.empty or len(far) > max(1, len(values) // 100):
        return None
    shown = ", ".join(format_number(v) for v in sorted(far.unique())[:3])
    return f"{len(far)} value(s) far from the rest ({shown}); a single row like that can pull a model off course"


def judge_target(df: pd.DataFrame, column: str) -> TargetVerdict:
    """OK, allowed with a warning, or can't be predicted, with the reason in plain words.

    A blocked reason reads after "it" ("it holds dates"), since the API answers "The column 'x' can't be
    predicted: it ...".
    """
    if column not in df.columns:
        return TargetVerdict(column=column, level="blocked", reason="isn't a column in this file")
    series = df[column]
    values = series.dropna()
    if values.empty:
        return TargetVerdict(column=column, level="blocked", reason="has no values")
    if _holds_dates(series):
        return TargetVerdict(column=column, level="blocked", reason="holds dates")
    if pd.api.types.is_numeric_dtype(values) and not pd.api.types.is_bool_dtype(values):
        numbers = values.to_numpy(dtype=float)
        if looks_like_id(np.unique(numbers), len(numbers)):
            return TargetVerdict(column=column, level="blocked", reason="looks like an ID (a different value in every row)")

    check = check_target(series)
    if check.verdict == "invalid":
        reason = check.reason
        if "different values" in reason and not pd.api.types.is_numeric_dtype(values):
            reason = f"holds {reason.split(' (')[0]}: free text or an ID"
        return TargetVerdict(column=column, level="blocked", reason=reason)

    warnings: List[str] = []
    missing = len(series) - len(values)
    if missing / len(series) > TARGET_WARN_MISSING_SHARE:
        warnings.append(
            f"missing in {missing:,} of {len(series):,} rows ({format_pct(100 * missing / len(series))}), "
            f"so a model could only learn from {len(values):,} rows"
        )
    if check.verdict in ("classification", "unclear"):
        counts = values.astype(str).value_counts()
        if check.verdict == "classification" and len(counts) >= 2 and int(counts.iloc[-1]) < READY_MIN_CLASS_ROWS:
            warnings.append(f"only {int(counts.iloc[-1])} rows have '{counts.index[-1]}', too few to learn that answer")
    if check.verdict in ("regression", "unclear") and pd.api.types.is_numeric_dtype(values):
        far = _far_values(values.astype(float))
        if far:
            warnings.append(far)
    if check.verdict == "unclear":
        warnings.insert(0, f"{check.reason}: it could be treated as categories or as a number")
    return TargetVerdict(
        column=column, level="warning" if warnings else "ok", problem_type=PROBLEM_LABELS[check.verdict],
        reason=check.reason, warnings=warnings,
    )


def judge_all_targets(df: pd.DataFrame) -> List[TargetVerdict]:
    """Every column, suitable ones first, then the ones with warnings, then the ones that can't be predicted."""
    order = {"ok": 0, "warning": 1, "blocked": 2}
    verdicts = [judge_target(df, str(c)) for c in df.columns]
    return sorted(verdicts, key=lambda v: order[v.level])


def file_questions(loaded: LoadedFile) -> List[FileQuestion]:
    """Only the questions this file needs: day/month order when the dates can't tell, and the unit to keep
    for each column written in several units."""
    questions: List[FileQuestion] = []
    df = loaded.df
    ambiguous = []
    example = None
    for column in df.columns:
        read = read_date_column(df[column])
        if read is not None and read[1] == "ambiguous":
            ambiguous.append(str(column))
            example = example or str(df[column].dropna().iloc[0])
    if ambiguous:
        questions.append(FileQuestion(
            kind="date_order", columns=ambiguous, example=example, setting="date_dayfirst",
            options=["day_first", "month_first"],
            prompt=f"Every day in {', '.join(ambiguous)} is 12 or less, so the order can't be told from the data. "
                   f"Is {example} day/month or month/day?",
        ))
    mixed = {**{c: info.get("counts", {}) for c, info in loaded.units_read.items() if len(info.get("counts", {})) > 1},
             **loaded.mixed_units}
    for column, counts in mixed.items():
        units = sorted(counts, key=lambda u: -counts[u])
        questions.append(FileQuestion(
            kind="unit", columns=[column], setting=f"units.{column}", options=units,
            prompt=f"{column} is written in several units ({', '.join(units)}). Which one should the report use?",
        ))
    return questions
