"""Smoke test for backend/utils/signup_guard.py: sign-up protections on a fake database. Offline, free.

Run from the project root:
    python -m scripts.smoke.smoke_signup_guard
"""
from datetime import datetime, timedelta, timezone

from backend.db import FakeDatabase
from backend.utils.signup_guard import check_signup, disposable_domains, network_id, record_signup, verify_bot_check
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

    runner.section("Bot check")
    runner.check("genuine token accepted, Cloudflare down refused", (True, False), (
        verify_bot_check("t", None, secret="s", post=lambda url, fields: {"success": True}),
        verify_bot_check("t", None, secret="s", post=lambda url, fields: (_ for _ in ()).throw(OSError("down"))),
    ))
    runner.check("no secret in production refused", False, verify_bot_check("t", None, secret="", app_env="production"))
    runner.finish()


if __name__ == "__main__":
    main()
