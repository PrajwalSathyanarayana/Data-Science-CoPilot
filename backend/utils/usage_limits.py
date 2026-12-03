"""Utility — who may start a report, the site's monthly budget, and refunds.

Before a report starts, `check_can_start` answers yes or no with a message the person can act on. Limits:
guests 1 report (and at most 3 guest reports a day from one network); signed-in users 2 a day and 10 a month;
everyone stops when the month's real spend reaches the budget. After a report ends, `record_outcome` stores its
real cost, refunds it when the failure was ours (at most 3 a day per person), and, the first time the month's
spend passes the warning level, tells the owner so they can top up. Days and months are counted in UTC.

Counts come from the reports table itself, so they can never drift from what was actually run.
"""
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Literal, Optional

from ..config import (
    GUEST_REPORTS,
    GUEST_REPORTS_PER_NETWORK_PER_DAY,
    REFUNDS_PER_USER_PER_DAY,
    USER_REPORTS_PER_DAY,
    USER_REPORTS_PER_MONTH,
)
from ..db import OUR_FAILURES, AccountsDatabase, FailureKind, ReportRecord
from .notifier import Notifier

LimitReason = Literal["guest_used", "network_guests", "daily", "monthly", "site_paused"]
EPOCH = datetime(2000, 1, 1, tzinfo=timezone.utc)
_PER_DAY = f"{USER_REPORTS_PER_DAY} report{'s' if USER_REPORTS_PER_DAY != 1 else ''}"
MESSAGES = {
    "guest_used": f"You've used your free report. Sign up for {_PER_DAY} a day and {USER_REPORTS_PER_MONTH} a month.",
    "network_guests": "Many free reports have been made from your network today. Sign up, or try again tomorrow.",
    "daily": f"You've used today's {_PER_DAY}. You can start another tomorrow (the count resets at midnight UTC).",
    "monthly": f"You've used this month's {USER_REPORTS_PER_MONTH} reports. They reset on the 1st.",
    "site_paused": "Strata has reached its free limit for this month. New analyses reopen on the 1st; your reports and downloads still work.",
}
WARNING_BANNER = "Only a few reports are left this month."


@dataclass(frozen=True)
class Caller:
    """Who is asking: a signed-in user, or a guest's anonymous sign-in, with their scrambled network."""

    user_id: str
    is_guest: bool
    network: Optional[str] = None  # 64-character scrambled IP, never the address itself


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: Optional[LimitReason] = None
    message: Optional[str] = None
    reports_left_today: Optional[int] = None  # signed-in users only
    reports_left_this_month: Optional[int] = None


@dataclass(frozen=True)
class SiteStatus:
    """What the website shows everyone. The dollar amounts stay on the server."""

    warning: bool  # show "Only a few reports are left this month."
    paused: bool


def day_start(now: datetime) -> datetime:
    return now.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)


def month_start(now: datetime) -> datetime:
    return day_start(now).replace(day=1)


def site_status(db: AccountsDatabase, now: datetime) -> SiteStatus:
    settings = db.get_settings()
    spend = db.spend_since(month_start(now))
    return SiteStatus(warning=spend >= settings.warning_at_usd, paused=spend >= settings.monthly_budget_usd)


def check_can_start(db: AccountsDatabase, caller: Caller, now: datetime) -> Decision:
    """Whether this person may start a report now. The site's budget is checked first: it applies to everyone."""
    if site_status(db, now).paused:
        return Decision(False, "site_paused", MESSAGES["site_paused"])

    if caller.is_guest:
        if db.count_reports(caller.user_id, EPOCH) >= GUEST_REPORTS:
            return Decision(False, "guest_used", MESSAGES["guest_used"])
        if caller.network is not None and db.count_network_events(
                caller.network, "guest_report", day_start(now)) >= GUEST_REPORTS_PER_NETWORK_PER_DAY:
            return Decision(False, "network_guests", MESSAGES["network_guests"])
        return Decision(True)

    # The free report made as a guest is extra: an account's 2 a day and 10 a month come on top of it
    today = db.count_reports(caller.user_id, day_start(now), guest_reports=False)
    month = db.count_reports(caller.user_id, month_start(now), guest_reports=False)
    left_today, left_month = USER_REPORTS_PER_DAY - today, USER_REPORTS_PER_MONTH - month
    if left_month <= 0:
        return Decision(False, "monthly", MESSAGES["monthly"], max(left_today, 0), 0)
    if left_today <= 0:
        return Decision(False, "daily", MESSAGES["daily"], 0, left_month)
    return Decision(True, reports_left_today=left_today, reports_left_this_month=left_month)


def record_start(db: AccountsDatabase, caller: Caller, now: datetime) -> None:
    """Note a guest report against the guest's network (signed-in reports are counted from the reports table)."""
    if caller.is_guest and caller.network is not None:
        db.add_network_event(caller.network, "guest_report", at=now)


def record_outcome(
    db: AccountsDatabase, notifier: Notifier, report: ReportRecord, cost_usd: float,
    failure: Optional[FailureKind], now: datetime,
) -> ReportRecord:
    """Store the report's real cost and outcome, refund it if the failure was ours, and warn the owner once a month.

    A refund means the report doesn't count against the person's limits; its cost still counts towards the
    site's spend, because the money was spent.
    """
    refund = bool(failure in OUR_FAILURES and report.owner_id is not None
                  and db.count_refunds(report.owner_id, day_start(now)) < REFUNDS_PER_USER_PER_DAY)
    updated = db.update_report(report.id, cost_usd=round(max(cost_usd, 0.0), 6), failure=failure, refunded=refund)
    _warn_owner_once(db, notifier, now)
    return updated


def _warn_owner_once(db: AccountsDatabase, notifier: Notifier, now: datetime) -> None:
    settings = db.get_settings()
    this_month = month_start(now).date()
    if settings.warning_sent_for == this_month:
        return
    spend = db.spend_since(month_start(now))
    if spend < settings.warning_at_usd:
        return
    db.update_settings(warning_sent_for=this_month)  # first, so two reports finishing together send one email
    left = max(settings.monthly_budget_usd - spend, 0.0)
    notifier.send_to_owner(
        "Strata: the monthly budget is nearly used",
        f"This month's AI spend is ${spend:.2f} of ${settings.monthly_budget_usd:.2f} (${left:.2f} left). "
        "The site now shows \"Only a few reports are left this month.\" and pauses new reports at the budget. "
        "To keep it running, add credit in the Anthropic console, then raise monthly_budget_usd in site_settings.",
    )


def next_reset(now: datetime, reason: LimitReason) -> date:
    """When a limit lifts: tomorrow for the daily one, the 1st of next month for monthly limits and the pause."""
    if reason == "daily" or reason == "network_guests":
        return (day_start(now) + timedelta(days=1)).date()
    first = month_start(now)
    return (first.replace(year=first.year + 1, month=1) if first.month == 12 else first.replace(month=first.month + 1)).date()
