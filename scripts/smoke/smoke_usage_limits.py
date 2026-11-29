"""Smoke test for backend/utils/usage_limits.py: one month of reports on a fake database. Offline, free.

Run from the project root:
    python -m scripts.smoke.smoke_usage_limits
"""
from datetime import datetime, timedelta, timezone

from backend.db import FakeDatabase, ReportRecord
from backend.utils.notifier import RecordingNotifier
from backend.utils.usage_limits import Caller, check_can_start, record_outcome, record_start, site_status
from scripts.smoke.common import SmokeRunner

START = datetime(2026, 11, 2, 9, tzinfo=timezone.utc)


def main() -> None:
    runner = SmokeRunner("usage_limits: a month on the free budget")
    db, notifier = FakeDatabase(), RecordingNotifier()
    priya, guest = Caller("user-priya", False), Caller("anon-1", True, "a" * 64)
    counter = iter(range(1, 1000))

    def run(caller, when, cost, failure=None):
        record_start(db, caller, when)
        report = ReportRecord(id=f"{next(counter):032x}", owner_id=caller.user_id, dataset_name="shop_orders.csv",
                              status="done", created_at=when)
        db.add_report(report)
        return record_outcome(db, notifier, report, cost, failure, when)

    runner.section("Priya, signed in")
    run(priya, START, 0.21), run(priya, START + timedelta(hours=1), 0.21)
    runner.check("third report today refused", (False, "daily"), (check_can_start(db, priya, START).allowed, check_can_start(db, priya, START).reason))
    run(priya, START + timedelta(days=1), 0.14, failure="ai_unavailable")
    runner.check("our failure was refunded: 2 left that day", 2, check_can_start(db, priya, START + timedelta(days=1, hours=1)).reports_left_today)

    runner.section("A guest")
    run(guest, START, 0.18)
    runner.check("second guest report refused", "guest_used", check_can_start(db, guest, START + timedelta(days=3)).reason)

    runner.section("The site's budget")
    for day in range(3, 28):
        run(Caller(f"user-{day}", False), START.replace(day=day), 0.5)
    status = site_status(db, START.replace(day=28))
    runner.check("warning shown, not yet paused", (True, False), (status.warning, status.paused))
    runner.check("owner emailed once", 1, len(notifier.sent))
    for n in range(4):
        run(Caller(f"user-late-{n}", False), START.replace(day=28), 0.5)
    runner.check("paused at $15 for everyone", ("site_paused", "site_paused"),
                 (check_can_start(db, priya, START.replace(day=29)).reason, check_can_start(db, Caller("anon-9", True, "b" * 64), START.replace(day=29)).reason))
    db.update_settings(monthly_budget_usd=25)
    runner.check("topping up reopens reports", True, check_can_start(db, priya, START.replace(day=29)).allowed)
    print(f"\nmonth's spend: ${db.spend_since(START.replace(day=1, hour=0)):.2f}")
    runner.finish()


if __name__ == "__main__":
    main()
