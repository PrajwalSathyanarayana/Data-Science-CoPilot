"""An in-memory database for tests and CI: same behaviour as the Supabase tables, no network, no keys, no cost.

It follows the SQL's rules: usernames unique ignoring capitals, a user sees only their own reports plus the
examples, refunded reports don't count against limits but their cost still counts towards the monthly spend.
Deleted reports stay as usage records: hidden from their owner, still counted. Sign-ins are added with `add_user`.
"""
import threading
from datetime import datetime, timezone
from typing import Dict, List, Optional

from .base import ReportNotFound, UsernameTaken
from .records import NetworkEventKind, Profile, ReportRecord, SiteSettings


def _now() -> datetime:
    return datetime.now(timezone.utc)


class FakeDatabase:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._profiles: Dict[str, Profile] = {}
        self._reports: Dict[str, ReportRecord] = {}
        self._settings = SiteSettings()
        self._network: List[tuple] = []  # (network, kind, at)
        self._users: Dict[str, dict] = {}  # sign-in id -> {"is_guest", "email", "created_at"}
        self._checked: Dict[str, datetime] = {}  # accounts that passed the sign-up checks

    # --- sign-ins ---

    def add_user(self, user_id: str, is_guest: bool, email: Optional[str] = None,
                 created_at: Optional[datetime] = None, two_step: bool = False) -> None:
        """For tests: a sign-in, as Supabase Auth would have it. Adding an existing ID changes it (a guest who
        signed up keeps their ID and when it was made)."""
        with self._lock:
            made = self._users.get(user_id, {}).get("created_at") or created_at or _now()
            self._users[user_id] = {"is_guest": is_guest, "email": email, "created_at": made, "two_step": two_step}

    def user_is_guest(self, user_id: str) -> Optional[bool]:
        with self._lock:
            user = self._users.get(user_id)
            return user["is_guest"] if user is not None else None

    def user_has_two_step(self, user_id: str) -> bool:
        with self._lock:
            user = self._users.get(user_id)
            return bool(user and user.get("two_step"))

    def user_email(self, user_id: str) -> Optional[str]:
        with self._lock:
            user = self._users.get(user_id)
            return user["email"] if user is not None else None

    def stale_guests(self, older_than: datetime) -> List[str]:
        with self._lock:
            live_owners = {r.owner_id for r in self._reports.values() if r.deleted_at is None}
            return [user_id for user_id, user in self._users.items()
                    if user["is_guest"] and user["created_at"] < older_than and user_id not in live_owners]

    def signup_checked(self, user_id: str) -> bool:
        with self._lock:
            return user_id in self._checked

    def mark_signup_checked(self, user_id: str, at: datetime) -> None:
        with self._lock:
            self._checked[user_id] = at

    def delete_user(self, user_id: str) -> None:
        with self._lock:
            live = [r for r in self._reports.values() if r.owner_id == user_id and r.deleted_at is None]
            if live:
                # The table's check would refuse to leave a live report without an owner
                raise ValueError("delete the user's reports before the user")
            self._users.pop(user_id, None)
            self._profiles.pop(user_id, None)
            self._checked.pop(user_id, None)
            for report_id, report in list(self._reports.items()):
                if report.owner_id == user_id:
                    self._reports[report_id] = report.model_copy(update={"owner_id": None})

    # --- profiles ---

    def get_profile(self, user_id: str) -> Optional[Profile]:
        with self._lock:
            return self._profiles.get(user_id)

    def username_taken(self, username: str, by_someone_else_than: Optional[str] = None) -> bool:
        wanted = username.lower()
        with self._lock:
            return any(p.username.lower() == wanted and p.id != by_someone_else_than for p in self._profiles.values())

    def save_profile(self, profile: Profile) -> None:
        if self.username_taken(profile.username, by_someone_else_than=profile.id):
            raise UsernameTaken(profile.username)
        with self._lock:
            self._profiles[profile.id] = profile

    # --- reports ---

    def add_report(self, report: ReportRecord) -> None:
        with self._lock:
            if report.id in self._reports:
                raise ValueError(f"report {report.id} already exists")
            self._reports[report.id] = report

    def update_report(self, report_id: str, **fields) -> ReportRecord:
        with self._lock:
            current = self._reports.get(report_id)
            if current is None:
                raise ReportNotFound(report_id)
            updated = ReportRecord.model_validate({**current.model_dump(), **fields})
            self._reports[report_id] = updated
            return updated

    def get_report(self, report_id: str) -> Optional[ReportRecord]:
        with self._lock:
            return self._reports.get(report_id)

    def report_for_user(self, report_id: str, user_id: Optional[str]) -> Optional[ReportRecord]:
        report = self.get_report(report_id)
        if report is None:
            return None
        if report.deleted_at is not None:
            return None
        return report if report.is_example or (user_id is not None and report.owner_id == user_id) else None

    def reports_of(self, user_id: str) -> List[ReportRecord]:
        with self._lock:
            mine = [r for r in self._reports.values() if r.owner_id == user_id and r.deleted_at is None]
        return sorted(mine, key=lambda r: r.created_at, reverse=True)

    def unfinished_reports(self) -> List[ReportRecord]:
        with self._lock:
            return [r for r in self._reports.values() if r.status in ("queued", "running")]

    def expired_reports(self, now: datetime) -> List[ReportRecord]:
        with self._lock:
            return [r for r in self._reports.values()
                    if r.deleted_at is None and r.expires_at is not None and r.expires_at <= now]

    def keep_reports(self, user_id: str) -> int:
        with self._lock:
            kept = [i for i, r in self._reports.items() if r.owner_id == user_id and r.expires_at is not None]
            for report_id in kept:
                self._reports[report_id] = self._reports[report_id].model_copy(update={"expires_at": None})
            return len(kept)

    def move_guest_reports(self, guest_id: str, account_id: str, now: datetime) -> int:
        with self._lock:
            moving = [i for i, r in self._reports.items()
                      if r.owner_id == guest_id and r.deleted_at is None and not r.is_example
                      and (r.expires_at is None or r.expires_at > now)]
            for report_id in moving:
                self._reports[report_id] = self._reports[report_id].model_copy(
                    update={"owner_id": account_id, "moved_from": guest_id, "expires_at": None})
            return len(moving)

    def count_reports(self, user_id: str, since: datetime, guest_reports: bool = True) -> int:
        with self._lock:
            return sum(1 for r in self._reports.values()
                       if _counts_for(r) == user_id and r.created_at >= since and not r.refunded and not r.is_example
                       and (guest_reports or not r.made_as_guest))

    def count_refunds(self, user_id: str, since: datetime) -> int:
        with self._lock:
            return sum(1 for r in self._reports.values() if _counts_for(r) == user_id and r.created_at >= since and r.refunded)

    def spend_since(self, since: datetime) -> float:
        with self._lock:
            return round(sum(r.cost_usd for r in self._reports.values() if r.created_at >= since), 6)

    # --- site settings ---

    def get_settings(self) -> SiteSettings:
        with self._lock:
            return self._settings

    def update_settings(self, **fields) -> SiteSettings:
        with self._lock:
            self._settings = SiteSettings.model_validate({**self._settings.model_dump(), **fields})
            return self._settings

    # --- network protections ---

    def add_network_event(self, network: str, kind: NetworkEventKind, at: Optional[datetime] = None) -> None:
        if len(network) != 64:
            raise ValueError("network must be the 64-character scrambled form, never a raw address")
        with self._lock:
            self._network.append((network, kind, at or _now()))

    def count_network_events(self, network: str, kind: NetworkEventKind, since: datetime) -> int:
        with self._lock:
            return sum(1 for n, k, at in self._network if n == network and k == kind and at >= since)

    def delete_network_events_before(self, cutoff: datetime) -> int:
        with self._lock:
            before = len(self._network)
            self._network = [event for event in self._network if event[2] >= cutoff]
            return before - len(self._network)


def _counts_for(report: ReportRecord) -> Optional[str]:
    """Whose limits a report counts against: the guest it was moved from, otherwise its owner."""
    return report.moved_from or report.owner_id
