"""The database as the app uses it: one interface, two implementations.

`FakeDatabase` (backend/db/fake.py) keeps everything in memory for tests and CI, offline and free. The Supabase
implementation, added when the project is connected, talks to the real tables. Code that needs the database takes
an `AccountsDatabase`, so it runs unchanged on either.

The read rules mirror the row level security in the SQL: `report_for_user` returns a report only to its owner,
or to anyone for an example report.
"""
from datetime import datetime
from typing import List, Optional, Protocol

from .records import NetworkEventKind, Profile, ReportRecord, SiteSettings


class AccountsDatabase(Protocol):
    # --- profiles ---
    def get_profile(self, user_id: str) -> Optional[Profile]: ...
    def save_profile(self, profile: Profile) -> None:
        """Create or replace the user's profile. Raises UsernameTaken if another user has the username."""
    def username_taken(self, username: str, by_someone_else_than: Optional[str] = None) -> bool: ...

    # --- reports ---
    def add_report(self, report: ReportRecord) -> None: ...
    def update_report(self, report_id: str, **fields) -> ReportRecord: ...
    def get_report(self, report_id: str) -> Optional[ReportRecord]:
        """The server's view: any report."""
    def report_for_user(self, report_id: str, user_id: Optional[str]) -> Optional[ReportRecord]:
        """A user's view: their own reports and the examples only (as row level security allows)."""
    def reports_of(self, user_id: str) -> List[ReportRecord]:
        """A user's reports, newest first."""
    def unfinished_reports(self) -> List[ReportRecord]:
        """Reports still queued or running: at startup, the ones the last shutdown cut off."""
    def count_reports(self, user_id: str, since: datetime) -> int:
        """Reports the user started since `since` that count against their limits (refunded ones don't)."""
    def count_refunds(self, user_id: str, since: datetime) -> int:
        """The user's refunded reports since `since` (refunds are capped per day)."""
    def spend_since(self, since: datetime) -> float:
        """Real cost of every report started since `since`, refunded ones included (the money was spent)."""

    # --- site settings ---
    def get_settings(self) -> SiteSettings: ...
    def update_settings(self, **fields) -> SiteSettings: ...

    # --- network protections ---
    def add_network_event(self, network: str, kind: NetworkEventKind, at: Optional[datetime] = None) -> None: ...
    def count_network_events(self, network: str, kind: NetworkEventKind, since: datetime) -> int: ...
    def delete_network_events_before(self, cutoff: datetime) -> int: ...


class UsernameTaken(Exception):
    """Another user already has this username (usernames are unique ignoring capitals)."""


class ReportNotFound(Exception):
    """No report with this ID."""
