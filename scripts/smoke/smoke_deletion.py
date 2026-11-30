"""Smoke test for deleting and the clean-up (in-memory database, stand-in Supabase Storage, offline, free).

The example: a guest analyses weather.csv on Dec 1, 2026 at 3:00 pm and never signs up. Their report shows when it
expires (Dec 8, 3:00 pm); on Dec 8 the clean-up deletes its 4 files and the guest's sign-in, and keeps a bare usage
record so December's spend still counts the $0.13 it cost. A second guest signs up on Dec 3 and keeps theirs.

Run from the project root:
    python -m scripts.smoke.smoke_deletion
"""
import tempfile
from datetime import datetime, timedelta, timezone

import httpx2 as httpx

from backend.db import FakeDatabase, ReportRecord
from backend.utils.accounts import Accounts, FakeAuthenticator
from backend.utils.deletion import clean_up, erase
from backend.utils.report_files import SupabaseFiles
from backend.utils.report_store import ReportStore
from scripts.smoke.common import SmokeRunner
from tests.test_report_files import FakeStorage

DEC_1 = datetime(2026, 12, 1, 15, tzinfo=timezone.utc)
NAMES = ("report.json", "report.pdf", "notebook.ipynb", "analysis.json")


def main() -> None:
    runner = SmokeRunner("deleting reports and the clean-up")
    db, storage, store = FakeDatabase(), FakeStorage(), ReportStore(tempfile.mkdtemp())
    files = SupabaseFiles("https://proj.supabase.co", "sb_secret_x", store, client=httpx.Client(transport=httpx.MockTransport(storage)))
    accounts = Accounts(db, FakeAuthenticator({}), now=lambda: DEC_1)
    for report_id, guest in (("a" * 32, "guest-1"), ("b" * 32, "guest-2")):
        db.add_user(guest, is_guest=True)
        db.add_report(ReportRecord(id=report_id, owner_id=guest, dataset_name="weather.csv", status="done",
                                   cost_usd=0.13, created_at=DEC_1, expires_at=DEC_1 + timedelta(days=7)))
        for name in NAMES:
            storage.objects[f"internal/{report_id}/{name}" if name == "analysis.json" else f"{report_id}/{name}"] = b"{}"
    db.add_user("guest-2", is_guest=False)  # signed up on Dec 3

    runner.section("Dec 7: nothing expired yet")
    runner.check("nothing deleted", 0, clean_up(accounts, files, store, now=DEC_1 + timedelta(days=6)).guest_reports)

    runner.section("Dec 8, 4:00 pm: the hourly clean-up")
    result = clean_up(accounts, files, store, now=DEC_1 + timedelta(days=7, hours=1))
    runner.check("guest report deleted", 1, result.guest_reports)
    runner.check("guest sign-in deleted", (1, None), (result.guests, db.user_is_guest("guest-1")))
    runner.check("its 4 files gone", 0, sum("a" * 32 in path for path in storage.objects))
    row = db.get_report("a" * 32)
    runner.check("usage record left: no name, no owner, its cost", (None, None, 0.13), (row.dataset_name, row.owner_id, row.cost_usd))
    runner.check("December's spend unchanged", 0.26, db.spend_since(DEC_1 - timedelta(days=1)))
    runner.check("the guest who signed up keeps theirs", (1, 4), (result.kept_for_new_accounts, sum("b" * 32 in p for p in storage.objects)))

    runner.section("Deleting a report")
    erase(accounts, files, db.get_report("b" * 32))
    runner.check("files gone, still counted for the limits", (0, 1),
                 (sum("b" * 32 in p for p in storage.objects), db.count_reports("guest-2", DEC_1 - timedelta(days=1))))
    runner.finish()


if __name__ == "__main__":
    main()
