"""Pydantic models for the quick file check: each column's verdict as a target, and the questions that apply."""
from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field

TargetLevel = Literal["ok", "warning", "blocked"]
QuestionKind = Literal["date_order", "unit"]


class TargetVerdict(BaseModel):
    """One column judged as "the column to predict"."""

    column: str
    level: TargetLevel
    problem_type: Optional[str] = None  # "Classification", "Regression", or "Classification or regression (...)"
    reason: str  # what it holds, for an OK column; why it's a problem otherwise
    warnings: List[str] = Field(default_factory=list)


class FileQuestion(BaseModel):
    """A question this file needs answered before the analysis. Each answer maps to one upload setting."""

    kind: QuestionKind
    columns: List[str]
    prompt: str
    example: Optional[str] = None  # a value from the file, e.g. 03/04/2026
    setting: str  # where the answer goes: "date_dayfirst", or "units.<column>"
    options: List[str]  # for date_order: "day_first" | "month_first"; for unit: the units as written


class FilePreview(BaseModel):
    """What POST /api/preview answers: enough to fill the upload form, and the ID the analysis reuses."""

    preview_id: str
    dataset_name: str
    rows: int
    columns: int
    expires_at: datetime
    targets: List[TargetVerdict]
    questions: List[FileQuestion] = Field(default_factory=list)
    loading_notes: List[str] = Field(default_factory=list)
