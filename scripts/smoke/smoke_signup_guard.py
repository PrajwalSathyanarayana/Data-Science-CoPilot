"""Smoke test for backend/utils/signup_guard.py: sign-up protections on a fake database. Offline, free.

Run from the project root:
    python -m scripts.smoke.smoke_signup_guard
"""
from datetime import datetime, timedelta, timezone

from backend.db import FakeDatabase
from backend.utils.signup_guard import admit_account, check_signup, disposable_domains, network_id, record_signup
from scripts.smoke.common import SmokeRunner

NOW = datetime(2026, 11, 29, 15, tzinfo=timezone.utc)


def main() -> None:
    runner = SmokeRunner("signup_guard: one person, one account")
    db = FakeDatabase()
    campus = network_id("203.0.113.7", "smoke-key")

    runner.section("Scrambled network IDs")
    runner.check("64 characters, no address in it", (64, False), (len(campus), "203.0.113.7" in campus))

    runner.section("Throwaway emails")
    runner.check("public list loaded", True, len(disposable_domains()) > 5000)
    runner.check("mailinator refused, gmail allowed", ("disposable_email", True),
                 (check_signup(db, "a@mailinator.com", campus, NOW).reason, check_signup(db, "a@gmail.com", campus, NOW).allowed))

    runner.section("Three sign-ups a day per network")
    for n in range(3):
        record_signup(db, campus, NOW + timedelta(minutes=n))
    runner.check("fourth today refused", "network_signups", check_signup(db, "d@gmail.com", campus, NOW).reason)
    runner.check("allowed again tomorrow", True, check_signup(db, "d@gmail.com", campus, NOW + timedelta(days=1)).allowed)

    runner.section("Checked once per account")
    home = network_id("198.51.100.1", "smoke-key")
    runner.check("admitted and recorded", (True, True), (admit_account(db, "u-1", "p@gmail.com", home, NOW).allowed,
                                                          db.signup_checked("u-1")))
    runner.check("throwaway email not recorded", ("disposable_email", False),
                 (admit_account(db, "u-2", "x@mailinator.com", home, NOW).reason, db.signup_checked("u-2")))
    runner.finish()


if __name__ == "__main__":
    main()
