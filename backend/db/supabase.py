"""The real accounts database: the Supabase tables, reached through Supabase's Data API with the server's secret key.

The secret key skips row level security, so this class is the only place the server writes reports, costs,
settings and network records. It behaves exactly like `FakeDatabase` (the same tests run against both), and its
`report_for_user` applies the same read rule as the row level security for the user's own view.
Sign-ins (to ask whether one is a guest, or delete one) go through Supabase Auth's admin API with the same key.
"""
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx2 as httpx

from .base import ReportNotFound, UsernameTaken
from .records import NetworkEventKind, Profile, ReportRecord, SiteSettings

TIMEOUT_SECONDS = 10.0
UNIQUE_VIOLATION = "23505"  # Postgres' code for a duplicate key


class SupabaseError(Exception):
    """The database answered with an error. The message has the status and Postgres' reason, never a key."""


def _iso(moment: datetime) -> str:
    return (moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).isoformat()


def _like_exact(text: str) -> str:
    # ilike treats "_" and "%" as wildcards: escape them so a username matches only itself, ignoring capitals
    return text.replace("\\", "\\\\").replace("_", "\\_").replace("%", "\\%")


def _counts_for(user_id: str) -> Dict[str, str]:
    """The filter for reports that count against this user's limits: their own, except ones moved to them from a
    guest, plus the ones moved away from them (a guest's report counts for that guest wherever it went)."""
    return {"or": f"(and(owner_id.eq.{user_id},moved_from.is.null),moved_from.eq.{user_id})"}


def _count(response: httpx.Response) -> int:
    # "Prefer: count=exact" answers with a Content-Range like "0-4/5", or "*/0" when nothing matches
    return int(response.headers.get("content-range", "*/0").rsplit("/", 1)[-1])


class SupabaseDatabase:
    def __init__(self, url: str, secret_key: str, client: Optional[httpx.Client] = None) -> None:
        headers = {"apikey": secret_key}
        if secret_key.startswith("eyJ"):
            # The older service_role key is itself a token, and also goes in Authorization
            headers["Authorization"] = f"Bearer {secret_key}"
        self._http = client or httpx.Client(timeout=TIMEOUT_SECONDS)
        self._http.headers.update(headers)
        self._rest = f"{url.rstrip('/')}/rest/v1"
        self._admin = f"{url.rstrip('/')}/auth/v1/admin/users"

    # --- the Data API ---

    def _call(self, method: str, table: str, params: Optional[Dict[str, str]] = None, json: Any = None,
              prefer: Optional[str] = None) -> httpx.Response:
        headers = {"Prefer": prefer} if prefer else {}
        response = self._http.request(method, f"{self._rest}/{table}", params=params, json=json, headers=headers)
        if response.status_code >= 400:
            try:
                body = response.json()
            except ValueError:
                body = {}
            error = SupabaseError(f"{method} {table}: {response.status_code} {body.get('message', '')}".strip())
            error.code = body.get("code")  # type: ignore[attr-defined]
            raise error
        return response

    def _rows(self, table: str, **params: str) -> List[Dict[str, Any]]:
        return self._call("GET", table, params={"select": "*", **params}).json()

    def _counted(self, table: str, **params: str) -> int:
        return _count(self._call("GET", table, params={"select": "id", "limit": "1", **params}, prefer="count=exact"))

    # --- profiles ---

    def get_profile(self, user_id: str) -> Optional[Profile]:
        rows = self._rows("profiles", id=f"eq.{user_id}")
        return Profile.model_validate(rows[0]) if rows else None

    def username_taken(self, username: str, by_someone_else_than: Optional[str] = None) -> bool:
        rows = self._call("GET", "profiles", params={"select": "id", "username": f"ilike.{_like_exact(username)}"}).json()
        return any(row["id"] != by_someone_else_than for row in rows)

    def save_profile(self, profile: Profile) -> None:
        if self.username_taken(profile.username, by_someone_else_than=profile.id):
            raise UsernameTaken(profile.username)
        try:
            self._call("POST", "profiles", json=profile.model_dump(mode="json"),
                       params={"on_conflict": "id"}, prefer="resolution=merge-duplicates,return=minimal")
        except SupabaseError as exc:
            # Two people choosing the same name at the same moment: the unique index decides
            if getattr(exc, "code", None) == UNIQUE_VIOLATION:
                raise UsernameTaken(profile.username) from exc
            raise

    # --- reports ---

    def add_report(self, report: ReportRecord) -> None:
        try:
            self._call("POST", "reports", json=report.model_dump(mode="json"), prefer="return=minimal")
        except SupabaseError as exc:
            if getattr(exc, "code", None) == UNIQUE_VIOLATION:
                raise ValueError(f"report {report.id} already exists") from exc
            raise

    def update_report(self, report_id: str, **fields) -> ReportRecord:
        current = self.get_report(report_id)
        if current is None:
            raise ReportNotFound(report_id)
        # Checked against the record's rules before anything is sent
        updated = ReportRecord.model_validate({**current.model_dump(), **fields})
        changes = {name: value for name, value in updated.model_dump(mode="json").items() if name in fields}
        rows = self._call("PATCH", "reports", params={"id": f"eq.{report_id}"}, json=changes,
                          prefer="return=representation").json()
        if not rows:
            raise ReportNotFound(report_id)
        return ReportRecord.model_validate(rows[0])

    def get_report(self, report_id: str) -> Optional[ReportRecord]:
        rows = self._rows("reports", id=f"eq.{report_id}")
        return ReportRecord.model_validate(rows[0]) if rows else None

    def report_for_user(self, report_id: str, user_id: Optional[str]) -> Optional[ReportRecord]:
        report = self.get_report(report_id)
        if report is None:
            return None
        if report.deleted_at is not None:
            return None
        return report if report.is_example or (user_id is not None and report.owner_id == user_id) else None

    def reports_of(self, user_id: str) -> List[ReportRecord]:
        rows = self._rows("reports", owner_id=f"eq.{user_id}", deleted_at="is.null", order="created_at.desc")
        return [ReportRecord.model_validate(row) for row in rows]

    def unfinished_reports(self) -> List[ReportRecord]:
        return [ReportRecord.model_validate(row) for row in self._rows("reports", status="in.(queued,running)")]

    def expired_reports(self, now: datetime) -> List[ReportRecord]:
        rows = self._rows("reports", deleted_at="is.null", expires_at=f"lte.{_iso(now)}")
        return [ReportRecord.model_validate(row) for row in rows]

    def keep_reports(self, user_id: str) -> int:
        response = self._call("PATCH", "reports", params={"owner_id": f"eq.{user_id}", "expires_at": "not.is.null"},
                              json={"expires_at": None}, prefer="return=minimal,count=exact")
        return _count(response)

    def move_guest_reports(self, guest_id: str, account_id: str, now: datetime) -> int:
        response = self._call("PATCH", "reports", params={
            "owner_id": f"eq.{guest_id}", "deleted_at": "is.null", "is_example": "is.false",
            "or": f"(expires_at.is.null,expires_at.gt.{_iso(now)})",
        }, json={"owner_id": account_id, "moved_from": guest_id, "expires_at": None}, prefer="return=minimal,count=exact")
        return _count(response)

    def count_reports(self, user_id: str, since: datetime, guest_reports: bool = True) -> int:
        only = {} if guest_reports else {"made_as_guest": "is.false"}
        return self._counted("reports", **_counts_for(user_id), created_at=f"gte.{_iso(since)}",
                             refunded="is.false", is_example="is.false", **only)

    def count_refunds(self, user_id: str, since: datetime) -> int:
        return self._counted("reports", **_counts_for(user_id), created_at=f"gte.{_iso(since)}", refunded="is.true")

    def spend_since(self, since: datetime) -> float:
        # A month holds about a hundred reports at the budget, well under the Data API's 1000-row page
        rows = self._call("GET", "reports", params={"select": "cost_usd", "created_at": f"gte.{_iso(since)}"}).json()
        return round(sum(float(row["cost_usd"]) for row in rows), 6)

    # --- site settings ---

    def get_settings(self) -> SiteSettings:
        rows = self._rows("site_settings", id="eq.1")
        return SiteSettings.model_validate(rows[0]) if rows else SiteSettings()

    def update_settings(self, **fields) -> SiteSettings:
        updated = SiteSettings.model_validate({**self.get_settings().model_dump(), **fields})
        changes = {name: value for name, value in updated.model_dump(mode="json").items() if name in fields}
        rows = self._call("PATCH", "site_settings", params={"id": "eq.1"}, json=changes,
                          prefer="return=representation").json()
        return SiteSettings.model_validate(rows[0]) if rows else updated

    # --- network protections ---

    def add_network_event(self, network: str, kind: NetworkEventKind, at: Optional[datetime] = None) -> None:
        if len(network) != 64:
            raise ValueError("network must be the 64-character scrambled form, never a raw address")
        row: Dict[str, Any] = {"network": network, "kind": kind}
        if at is not None:
            row["created_at"] = _iso(at)
        self._call("POST", "network_events", json=row, prefer="return=minimal")

    def count_network_events(self, network: str, kind: NetworkEventKind, since: datetime) -> int:
        return self._counted("network_events", network=f"eq.{network}", kind=f"eq.{kind}",
                             created_at=f"gte.{_iso(since)}")

    def delete_network_events_before(self, cutoff: datetime) -> int:
        response = self._call("DELETE", "network_events", params={"created_at": f"lt.{_iso(cutoff)}"},
                              prefer="return=minimal,count=exact")
        return _count(response)

    # --- sign-ins ---

    def _user(self, user_id: str) -> Optional[Dict[str, Any]]:
        response = self._http.get(f"{self._admin}/{user_id}")
        if response.status_code == 404:
            return None
        if response.status_code >= 400:
            raise SupabaseError(f"GET user: {response.status_code}")
        return response.json()

    def user_is_guest(self, user_id: str) -> Optional[bool]:
        user = self._user(user_id)
        return bool(user.get("is_anonymous", False)) if user is not None else None

    def user_has_two_step(self, user_id: str) -> bool:
        user = self._user(user_id)
        factors = (user or {}).get("factors") or []
        return any(f.get("status") == "verified" for f in factors if isinstance(f, dict))

    def user_email(self, user_id: str) -> Optional[str]:
        user = self._user(user_id)
        return (user.get("email") or None) if user is not None else None

    def stale_guests(self, older_than: datetime) -> List[str]:
        rows = self._call("POST", "rpc/stale_guests", json={"older_than": _iso(older_than)}).json()
        return [str(row["id"]) for row in rows]

    def delete_user(self, user_id: str) -> None:
        response = self._http.delete(f"{self._admin}/{user_id}")
        if response.status_code >= 400 and response.status_code != 404:  # already gone is fine
            raise SupabaseError(f"DELETE user: {response.status_code}")
        self._call("DELETE", "signup_checks", params={"user_id": f"eq.{user_id}"}, prefer="return=minimal")

    # --- sign-up checks ---

    def signup_checked(self, user_id: str) -> bool:
        return bool(self._call("GET", "signup_checks", params={"select": "user_id", "user_id": f"eq.{user_id}"}).json())

    def mark_signup_checked(self, user_id: str, at: datetime) -> None:
        self._call("POST", "signup_checks", json={"user_id": user_id, "checked_at": _iso(at)},
                   params={"on_conflict": "user_id"}, prefer="resolution=merge-duplicates,return=minimal")
