"""Tests for backend/utils/usage_limits.py — report limits, the monthly budget, refunds and the owner's warning."""
from datetime import date, datetime, timedelta, timezone

import pytest

from backend.db import FakeDatabase, ReportRecord
from backend.utils.notifier import RecordingNotifier
from backend.utils.usage_limits import (
    MESSAGES,
    WARNING_BANNER,
    Caller,
    check_can_start,
    next_reset,
    record_outcome,
    record_start,
    site_status,
)

NOW = datetime(2026, 11, 29, 15, tzinfo=timezone.utc)
PRIYA = Caller("user-priya", is_guest=False)
GUEST = Caller("anon-1", is_guest=True, network="a" * 64)
_ids = iter(range(1, 10_000))


def add(db, owner="user-priya", when=NOW, cost=0.2, refunded=False):
    report = ReportRecord(id=f"{next(_ids):032x}", owner_id=owner, dataset_name="shop_orders.csv", status="done",
                          created_at=when, cost_usd=cost, refunded=refunded)
    db.add_report(report)
    return report


@pytest.fixture
def db():
    return FakeDatabase()


# ---------------------------------------------------------------------------
# Signed-in users: 2 a day, 10 a month
# ---------------------------------------------------------------------------

def test_a_new_user_can_start_and_sees_whats_left(db):
    decision = check_can_start(db, PRIYA, NOW)
    assert decision.allowed and (decision.reports_left_today, decision.reports_left_this_month) == (2, 10)


def test_the_third_report_of_the_day_is_refused(db):
    add(db), add(db)
    decision = check_can_start(db, PRIYA, NOW)
    assert (decision.allowed, decision.reason, decision.message) == (False, "daily", MESSAGES["daily"])
    assert decision.reports_left_this_month == 8
    assert check_can_start(db, PRIYA, NOW + timedelta(days=1)).allowed  # a new day


def test_the_eleventh_report_of_the_month_is_refused(db):
    for day in range(1, 11):
        add(db, when=NOW.replace(day=day))
    decision = check_can_start(db, PRIYA, NOW)
    assert (decision.allowed, decision.reason) == (False, "monthly")
    assert check_can_start(db, PRIYA, datetime(2026, 12, 1, tzinfo=timezone.utc)).allowed  # next month


def test_refunded_reports_dont_count(db):
    add(db, refunded=True), add(db, refunded=True), add(db)
    assert check_can_start(db, PRIYA, NOW).reports_left_today == 1


def test_other_peoples_reports_dont_count(db):
    add(db, owner="user-sam"), add(db, owner="user-sam")
    assert check_can_start(db, PRIYA, NOW).allowed


# ---------------------------------------------------------------------------
# Guests: 1 report, at most 3 a day per network
# ---------------------------------------------------------------------------

def test_a_guest_gets_one_report_ever(db):
    assert check_can_start(db, GUEST, NOW).allowed
    add(db, owner=GUEST.user_id, when=NOW - timedelta(days=20))
    decision = check_can_start(db, GUEST, NOW)
    assert (decision.allowed, decision.reason, decision.message) == (False, "guest_used", MESSAGES["guest_used"])


def test_a_network_gets_three_guest_reports_a_day(db):
    for n in range(3):
        record_start(db, Caller(f"anon-{n}", True, GUEST.network), NOW)
    new_guest = Caller("anon-new", True, GUEST.network)
    assert check_can_start(db, new_guest, NOW).reason == "network_guests"
    assert check_can_start(db, Caller("anon-new", True, "b" * 64), NOW).allowed  # another network
    assert check_can_start(db, new_guest, NOW + timedelta(days=1)).allowed  # tomorrow


def test_signed_in_reports_dont_use_the_network_guest_allowance(db):
    record_start(db, PRIYA, NOW)
    assert db.count_network_events(GUEST.network, "guest_report", NOW.replace(hour=0)) == 0


# ---------------------------------------------------------------------------
# The site's monthly budget
# ---------------------------------------------------------------------------

def test_warning_from_12_dollars_and_pause_at_15(db):
    add(db, owner="user-sam", cost=11.99)
    status = site_status(db, NOW)
    assert (status.warning, status.paused) == (False, False)
    add(db, owner="user-sam", cost=0.02)
    assert site_status(db, NOW).warning and not site_status(db, NOW).paused
    add(db, owner="user-sam", cost=3.0)
    assert site_status(db, NOW).paused
    decision = check_can_start(db, PRIYA, NOW)
    assert (decision.allowed, decision.reason, decision.message) == (False, "site_paused", MESSAGES["site_paused"])
    assert check_can_start(db, GUEST, NOW).reason == "site_paused"  # everyone


def test_last_months_spend_doesnt_count(db):
    add(db, owner="user-sam", cost=20.0, when=datetime(2026, 10, 31, 23, tzinfo=timezone.utc))
    assert not site_status(db, NOW).paused


def test_topping_up_reopens_reports_at_once(db):
    add(db, owner="user-sam", cost=15.0)
    assert check_can_start(db, PRIYA, NOW).reason == "site_paused"
    db.update_settings(monthly_budget_usd=25.0)
    assert check_can_start(db, PRIYA, NOW).allowed


def test_the_banner_text_matches_the_decision():
    assert WARNING_BANNER == "Only a few reports are left this month."


# ---------------------------------------------------------------------------
# After a report: cost, refunds, the owner's email
# ---------------------------------------------------------------------------

def test_cost_is_stored_and_a_user_error_is_not_refunded(db):
    report = add(db, cost=0)
    updated = record_outcome(db, RecordingNotifier(), report, 0.209, "file_unreadable", NOW)
    assert (updated.cost_usd, updated.failure, updated.refunded) == (0.209, "file_unreadable", False)


def test_our_failures_are_refunded_up_to_three_a_day(db):
    notifier = RecordingNotifier()
    refunded = [record_outcome(db, notifier, add(db, cost=0), 0.1, kind, NOW).refunded
                for kind in ("unexpected", "ai_unavailable", "timeout", "unexpected")]
    assert refunded == [True, True, True, False]  # the 4th in a day isn't
    assert check_can_start(db, PRIYA, NOW).reports_left_today == 1  # only the unrefunded one counts


def test_the_owner_is_emailed_once_when_spend_passes_the_warning(db):
    notifier = RecordingNotifier()
    record_outcome(db, notifier, add(db, owner="user-sam", cost=0), 11.9, None, NOW)
    assert notifier.sent == []
    record_outcome(db, notifier, add(db, owner="user-sam", cost=0), 0.21, None, NOW)
    record_outcome(db, notifier, add(db, owner="user-sam", cost=0), 0.21, None, NOW)
    assert len(notifier.sent) == 1
    subject, body = notifier.sent[0]
    assert "nearly used" in subject and "$12.11 of $15.00" in body and "Anthropic console" in body
    assert db.get_settings().warning_sent_for == date(2026, 11, 1)


def test_the_warning_email_comes_again_next_month(db):
    notifier = RecordingNotifier()
    record_outcome(db, notifier, add(db, owner="user-sam", cost=0), 12.5, None, NOW)
    december = datetime(2026, 12, 3, tzinfo=timezone.utc)
    record_outcome(db, notifier, add(db, owner="user-sam", cost=0, when=december), 12.5, None, december)
    assert len(notifier.sent) == 2


# ---------------------------------------------------------------------------
# When limits lift
# ---------------------------------------------------------------------------

def test_limits_lift_tomorrow_or_on_the_first():
    assert next_reset(NOW, "daily") == date(2026, 11, 30)
    assert next_reset(NOW, "monthly") == date(2026, 12, 1)
    assert next_reset(datetime(2026, 12, 15, tzinfo=timezone.utc), "site_paused") == date(2027, 1, 1)
