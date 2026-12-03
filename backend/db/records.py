"""Pydantic models for the database's rows (supabase/migrations/0001_initial_schema.sql), as the app sees them."""
from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator

ReportStatus = Literal["queued", "running", "done", "failed"]
# Why a report failed: the user's file or choice ("file_unreadable", "unknown_target"), or ours (refunded)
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
    """One analysis. Deleting a report removes its files and its file name and error, but keeps this row as a bare
    usage record (when, whether it finished, its cost), so the monthly spend and the limits stay right."""

    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    owner_id: Optional[str] = None  # None for example reports, and once the owner's account is deleted
    # The guest this report was moved from, when they signed in to an account they already had: the limits count
    # it for that guest, not for the account
    moved_from: Optional[str] = None
    # Started by a guest: their one free report. It counts for the guest, but not against the account they become
    made_as_guest: bool = False
    is_example: bool = False
    dataset_name: Optional[str] = Field(default=None, min_length=1, max_length=200)  # None once deleted
    status: ReportStatus
    step: str = ""
    error: Optional[str] = None
    failure: Optional[FailureKind] = None
    refunded: bool = False
    cost_usd: float = Field(default=0.0, ge=0)
    created_at: datetime
    finished_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None  # a guest's report: deleted at this time unless they sign up first
    deleted_at: Optional[datetime] = None

    @model_validator(mode="after")
    def _owner_and_name(self) -> "ReportRecord":
        # The same rules as the table's checks: a live report belongs to someone (except our example reports)
        # and has its file name; a deleted one keeps nothing about the file
        if self.deleted_at is None:
            if not self.is_example and self.owner_id is None:
                raise ValueError("a report needs an owner unless it is an example report")
            if self.dataset_name is None:
                raise ValueError("a report needs its file name until it is deleted")
        elif self.dataset_name is not None or self.error is not None:
            raise ValueError("a deleted report keeps no file name or error")
        return self


class SiteSettings(BaseModel):
    monthly_budget_usd: float = Field(default=15.0, ge=0)
    warning_at_usd: float = Field(default=12.0, ge=0)
    warning_sent_for: Optional[date] = None  # the first day of the month whose warning email was sent
