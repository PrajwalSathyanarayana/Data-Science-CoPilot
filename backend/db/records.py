"""Pydantic models for the database's rows (supabase/migrations/0001_initial_schema.sql), as the app sees them."""
from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator

ReportStatus = Literal["queued", "running", "done", "failed"]
# Why a report failed: the user's file or choice ("file_unreadable", "unknown_target"), or ours (refunded, D-036)
FailureKind = Literal["file_unreadable", "unknown_target", "unexpected", "ai_unavailable", "timeout"]
NetworkEventKind = Literal["signup", "guest_report"]
OUR_FAILURES = {"unexpected", "ai_unavailable", "timeout"}


class Profile(BaseModel):
    id: str
    first_name: str = Field(min_length=1, max_length=60)
    last_name: str = Field(min_length=1, max_length=60)
    username: str = Field(pattern=r"^[A-Za-z0-9_]{3,30}$")
    created_at: datetime


class ReportRecord(BaseModel):
    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    owner_id: Optional[str] = None  # None only for example reports
    is_example: bool = False
    dataset_name: str = Field(min_length=1, max_length=200)
    status: ReportStatus
    step: str = ""
    error: Optional[str] = None
    failure: Optional[FailureKind] = None
    refunded: bool = False
    cost_usd: float = Field(default=0.0, ge=0)
    created_at: datetime
    finished_at: Optional[datetime] = None

    @model_validator(mode="after")
    def _owner_unless_example(self) -> "ReportRecord":
        # The same rule as the table's check: every report belongs to someone, except our example reports
        if not self.is_example and self.owner_id is None:
            raise ValueError("a report needs an owner unless it is an example report")
        return self


class SiteSettings(BaseModel):
    monthly_budget_usd: float = Field(default=15.0, ge=0)
    warning_at_usd: float = Field(default=12.0, ge=0)
    warning_sent_for: Optional[date] = None  # the first day of the month whose warning email was sent
