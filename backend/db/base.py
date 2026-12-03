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
        """A user's view: their own reports and the examples only (as row level security allows), never deleted ones."""
    def reports_of(self, user_id: str) -> List[ReportRecord]:
        """A user's reports that haven't been deleted, newest first."""
    def unfinished_reports(self) -> List[ReportRecord]:
        """Reports still queued or running: at startup, the ones the last shutdown cut off."""
    def expired_reports(self, now: datetime) -> List[ReportRecord]:
        """Guest reports past their expiry time and not yet deleted."""
    def keep_reports(self, user_id: str) -> int:
        """Remove the expiry from the user's reports (the guest signed up). Returns how many had one."""
    def move_guest_reports(self, guest_id: str, account_id: str, now: datetime) -> int:
        """Give the guest's live reports to the account they signed in to: the account becomes the owner, the
        expiry goes, and `moved_from` keeps the guest. Deleted and expired reports stay. Returns how many moved."""
    def count_reports(self, user_id: str, since: datetime, guest_reports: bool = True) -> int:
        """Reports the user started since `since` that count against their limits (refunded ones don't; deleted
        ones still do). A moved report counts for the guest who started it, not for the account it moved to.
        `guest_reports=False` leaves out reports made as a guest: an account's free guest report is extra."""
    def count_refunds(self, user_id: str, since: datetime) -> int:
        """The user's refunded reports since `since` (refunds are capped per day), counted the same way."""
    def spend_since(self, since: datetime) -> float:
        """Real cost of every report started since `since`, refunded ones included (the money was spent)."""

    # --- site settings ---
    def get_settings(self) -> SiteSettings: ...
    def update_settings(self, **fields) -> SiteSettings: ...

    # --- network protections ---
    def add_network_event(self, network: str, kind: NetworkEventKind, at: Optional[datetime] = None) -> None: ...
    def count_network_events(self, network: str, kind: NetworkEventKind, since: datetime) -> int: ...
    def delete_network_events_before(self, cutoff: datetime) -> int: ...

    # --- sign-up checks ---
    def signup_checked(self, user_id: str) -> bool:
        """Whether this account has passed the sign-up checks."""
    def mark_signup_checked(self, user_id: str, at: datetime) -> None: ...

    # --- sign-ins (Supabase Auth, through its admin API with the same secret key) ---
    def user_is_guest(self, user_id: str) -> Optional[bool]:
        """True for a guest's anonymous sign-in, False for an account, None if there is no such sign-in."""
    def user_has_two_step(self, user_id: str) -> bool:
        """Whether the account has a confirmed authenticator app (two-step sign-in on)."""
    def user_email(self, user_id: str) -> Optional[str]:
        """The account's email address, or None (no such sign-in, or a provider that shared none)."""
    def stale_guests(self, older_than: datetime) -> List[str]:
        """Guest sign-ins made before `older_than` with no report left."""
    def delete_user(self, user_id: str) -> None:
        """Delete the sign-in and, with it, the profile and its sign-up check. Their reports must already be
        deleted: the rows stay, with no owner, as usage records."""


class UsernameTaken(Exception):
    """Another user already has this username (usernames are unique ignoring capitals)."""


class ReportNotFound(Exception):
    """No report with this ID."""
