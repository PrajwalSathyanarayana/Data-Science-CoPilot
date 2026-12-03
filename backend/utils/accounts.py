"""Utility — who is calling, and what their report limits allow, for the API routes.

Every request names its caller with a sign-in token ("Authorization: Bearer <token>"): a signed-in user, or a
guest's anonymous sign-in. The token is checked by an `Authenticator` (Supabase's, once connected; a fake in the
tests). Before an analysis starts, the caller's limits and the site's budget are checked; when it ends, its real
cost and outcome are recorded, with a refund if the failure was ours.

Every account passes the sign-up checks once. Supabase asks the server before creating one; a guest who turns
their sign-in into an account isn't a new account, so they're checked when they first start an analysis as one.

An account with two-step sign-in on must have passed the code step: Supabase marks each sign-in with the steps it
passed ("aal1" password only, "aal2" with the code), and an "aal1" sign-in to such an account is refused.

A guest's report expires GUEST_REPORT_KEEP_DAYS after it was made. Signing up turns the guest's sign-in into an
account with the same ID; the first request the server sees from it as an account removes the expiry. Signing in
to an account they already had (a different ID) moves the report there instead, with a ticket the website asked
for while it was still the guest; the moved report keeps counting for the guest, not the account.

When no account system is configured (local development and the existing tests), the app runs in open mode: no
sign-in and no limits. The app refuses to start that way in production.
"""
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional, Protocol, Set, Tuple

from fastapi import HTTPException, Request

from ..config import GUEST_REPORT_KEEP_DAYS, TWO_STEP_CHECK_SECONDS, USER_REPORTS_PER_DAY, USER_REPORTS_PER_MONTH
from ..db import AccountsDatabase, FailureKind, ReportRecord
from .guest_tickets import GUEST_TICKET_SECONDS, make_ticket, ticket_guest
from ..models import AnalysisRun
from .metrics_log import llm_totals
from .notifier import LogNotifier, Notifier
from .report_store import utc_now
from .signup_guard import admit_account, network_id
from .usage_limits import Caller, check_can_start, day_start, next_reset, record_outcome, record_start

logger = logging.getLogger(__name__)

SIGN_IN_NEEDED = "Please sign in, or continue as a guest, to analyse a file."
NOT_A_GUEST = "Only a guest's report can be moved to an account."
SIGN_IN_TO_MOVE = "Sign in to the account the guest report should move to."
TICKET_NOT_VALID = "This guest report can't be moved: the link to it isn't valid or has expired."
TWO_STEP_NEEDED = "Enter the code from your authenticator app to finish signing in."
CHECK_UNAVAILABLE = "We couldn't check your sign-in just now. Please try again in a moment."
# Fallback reasons that mean the AI couldn't be reached: the report finished, but with less in it, so it's refunded
AI_UNREACHABLE = {
    "the AI planner could not be reached",
    "the AI insight writer could not be reached",
    "the AI suggestions writer could not be reached",
}


@dataclass(frozen=True)
class Identity:
    user_id: str
    is_guest: bool  # a guest's anonymous sign-in
    two_step_passed: bool = False  # the sign-in included the authenticator-app code ("aal2")


class Authenticator(Protocol):
    def identify(self, token: str) -> Optional[Identity]:
        """The caller a sign-in token belongs to, or None if it isn't a valid, current token."""


@dataclass
class FakeAuthenticator:
    """For tests: a fixed table of tokens."""

    tokens: Dict[str, Identity] = field(default_factory=dict)

    def identify(self, token: str) -> Optional[Identity]:
        return self.tokens.get(token)


def client_ip(request: Request) -> Optional[str]:
    """The caller's IP address as the server sees it. On Railway every request arrives through Railway's own proxy,
    which replaces X-Forwarded-For with the address that connected to it (a made-up header from the caller is
    dropped), and uvicorn reads that header (--proxy-headers in the Dockerfile). The website calls the server
    directly, so this is the visitor's own address, not a forwarding site's."""
    return request.client.host if request.client is not None else None


def failure_kind(job_failure: Optional[str], run: Optional[AnalysisRun]) -> Optional[FailureKind]:
    """What to record for a finished job: the job's own failure, or "ai_unavailable" for a report that finished
    without the AI because it couldn't be reached."""
    if job_failure is not None:
        return job_failure  # type: ignore[return-value]
    if run is None:
        return None
    reasons = {run.plan.fallback_reason,
               run.insights.fallback_reason if run.insights is not None else None,
               run.suggestions.fallback_reason if run.suggestions is not None else None}
    return "ai_unavailable" if reasons & AI_UNREACHABLE else None


@dataclass
class Accounts:
    db: AccountsDatabase
    auth: Authenticator
    notifier: Notifier = field(default_factory=LogNotifier)
    now: Callable[[], datetime] = utc_now
    # Accounts whose reports this server has already made permanent, so it's done once, not on every request
    _kept: Set[str] = field(default_factory=set, repr=False)
    _admitted: Set[str] = field(default_factory=set, repr=False)  # accounts known to have passed the sign-up checks
    _two_step: Dict[str, Tuple[bool, float]] = field(default_factory=dict, repr=False)  # user -> (on?, when checked)
    clock: Callable[[], float] = time.monotonic

    def identify(self, request: Request) -> Identity:
        """The signed-in user or guest making this request. 401 without a valid token."""
        header = request.headers.get("authorization", "")
        token = header[7:].strip() if header.lower().startswith("bearer ") else ""
        identity = self.auth.identify(token) if token else None
        if identity is None:
            raise HTTPException(status_code=401, detail=SIGN_IN_NEEDED)
        if not identity.is_guest and not identity.two_step_passed and self._two_step_on(identity.user_id):
            # A password alone can't reach an account that turned two-step sign-in on
            raise HTTPException(status_code=401, detail={"message": TWO_STEP_NEEDED, "reason": "two_step_needed"})
        if not identity.is_guest and identity.user_id not in self._kept:
            self._keep_reports(identity.user_id)
        return identity

    def _two_step_on(self, user_id: str) -> bool:
        known = self._two_step.get(user_id)
        if known is not None and self.clock() - known[1] < TWO_STEP_CHECK_SECONDS:
            return known[0]
        try:
            on = self.db.user_has_two_step(user_id)
        except Exception:  # noqa: BLE001 - refused rather than let a password-only sign-in through unchecked
            logger.exception("Couldn't check whether an account has two-step sign-in on")
            raise HTTPException(status_code=503, detail=CHECK_UNAVAILABLE)
        self._two_step[user_id] = (on, self.clock())
        return on

    def _keep_reports(self, user_id: str) -> None:
        # A guest who signed up keeps the reports they made as a guest
        try:
            self.db.keep_reports(user_id)
        except Exception:  # noqa: BLE001 - tried again on their next request; the clean-up checks too
            logger.exception("Couldn't remove the expiry from a new account's reports")
            return
        self._kept.add(user_id)

    def forget(self, user_id: str) -> None:
        """After an account is deleted."""
        self._kept.discard(user_id)
        self._admitted.discard(user_id)
        self._two_step.pop(user_id, None)

    def _admit(self, caller: Caller) -> None:
        """403 (or 429 for the network limit) if this account hasn't passed the sign-up checks and doesn't now."""
        if caller.user_id in self._admitted:
            return
        if not self.db.signup_checked(caller.user_id):
            now = self.now()
            decision = admit_account(self.db, caller.user_id, self.db.user_email(caller.user_id), caller.network, now)
            if not decision.allowed:
                network_limit = decision.reason == "network_signups"
                raise HTTPException(status_code=429 if network_limit else 403, detail={
                    "message": decision.message,
                    "reason": decision.reason,
                    "resets_on": (day_start(now) + timedelta(days=1)).isoformat() if network_limit else None,
                })
        self._admitted.add(caller.user_id)

    def visible_report(self, identity: Identity, report_id: str) -> Optional[ReportRecord]:
        """The report if this caller may see it now: their own (or an example), not deleted, not expired."""
        report = self.db.report_for_user(report_id, identity.user_id)
        return report if report is not None and not self._expired(report) else None

    def reports_for(self, identity: Identity) -> List[ReportRecord]:
        return [report for report in self.db.reports_of(identity.user_id) if not self._expired(report)]

    def _expired(self, report: ReportRecord) -> bool:
        # Gone the moment its time is up, even before the clean-up deletes its files
        return report.expires_at is not None and report.expires_at <= self.now()

    def caller(self, request: Request, identity: Identity) -> Caller:
        ip = client_ip(request)
        return Caller(identity.user_id, identity.is_guest, network_id(ip) if ip else None)

    def check_limits(self, caller: Caller) -> None:
        """429 with a message the person can act on when a limit or the site's budget stops a new report."""
        if not caller.is_guest:
            self._admit(caller)
        now = self.now()
        decision = check_can_start(self.db, caller, now)
        if not decision.allowed:
            raise HTTPException(status_code=429, detail={
                "message": decision.message,
                "reason": decision.reason,
                "resets_on": next_reset(now, decision.reason).isoformat() if decision.reason != "guest_used" else None,
            })

    def report_progress(self, report_id: str, status: str, step: str) -> None:
        self.db.update_report(report_id, status=status, step=step)

    def mark_interrupted(self, message: str) -> int:
        """At startup: reports the last shutdown cut off are failed, and refunded (the failure was ours)."""
        cut_off = self.db.unfinished_reports()
        for report in cut_off:
            self.report_finished(report.id, "failed", message, "unexpected", None)
        return len(cut_off)

    def report_started(self, caller: Caller, report_id: str, dataset_name: str) -> None:
        now = self.now()
        expires = now + timedelta(days=GUEST_REPORT_KEEP_DAYS) if caller.is_guest else None
        self.db.add_report(ReportRecord(id=report_id, owner_id=caller.user_id, dataset_name=dataset_name,
                                        status="queued", created_at=now, expires_at=expires,
                                        made_as_guest=caller.is_guest))
        record_start(self.db, caller, now)

    def report_finished(
        self, report_id: str, status: str, error: Optional[str], job_failure: Optional[str], run: Optional[AnalysisRun],
    ) -> None:
        """Store the outcome and real cost; a failure that was ours is refunded."""
        report = self.db.get_report(report_id)
        if report is None:
            return
        now = self.now()
        report = self.db.update_report(report_id, status=status, step=status, error=error, finished_at=now)
        cost = (llm_totals(run.all_llm_calls).get("cost_usd") or 0.0) if run is not None else 0.0
        record_outcome(self.db, self.notifier, report, cost, failure_kind(job_failure, run), now)

    def guest_ticket(self, identity: Identity) -> Tuple[str, datetime]:
        """A ticket the website keeps while a guest signs in to an existing account, and when it stops working."""
        if not identity.is_guest:
            raise HTTPException(status_code=403, detail=NOT_A_GUEST)
        now = self.now()
        return make_ticket(identity.user_id, now.timestamp()), now + timedelta(seconds=GUEST_TICKET_SECONDS)

    def move_guest_reports(self, identity: Identity, ticket: str) -> int:
        """Bring the ticket's guest reports to the signed-in account. Returns how many moved (0 if there was
        nothing to move, or the guest signed up as this very account and already has them)."""
        if identity.is_guest:
            raise HTTPException(status_code=403, detail=SIGN_IN_TO_MOVE)
        guest_id = ticket_guest(ticket, self.now().timestamp())
        if guest_id is None:
            raise HTTPException(status_code=400, detail=TICKET_NOT_VALID)
        if guest_id == identity.user_id:
            return 0
        # Only a guest's reports ever move: once a guest has become an account, its reports are that account's
        if self.db.user_is_guest(guest_id) is not True:
            return 0
        moved = self.db.move_guest_reports(guest_id, identity.user_id, self.now())
        if moved:
            logger.info("Moved %d guest report(s) to an account", moved)
        return moved

    def usage(self, caller: Caller) -> Dict[str, Any]:
        decision = check_can_start(self.db, caller, self.now())
        return {
            "can_start": decision.allowed,
            "message": decision.message,
            "reason": decision.reason,  # the same reasons a refused analysis gives
            "reports_left_today": decision.reports_left_today,
            "reports_left_this_month": decision.reports_left_this_month,
            # The limits themselves, so the account page can show "1 of 2" without its own copy of the numbers
            "reports_per_day": None if caller.is_guest else USER_REPORTS_PER_DAY,
            "reports_per_month": None if caller.is_guest else USER_REPORTS_PER_MONTH,
            "is_guest": caller.is_guest,
        }
