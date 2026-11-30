"""Utility — deleting reports and accounts, and the regular clean-up of what has expired.

Deleting a report removes all its files (the page, PDF, notebook and full results) and clears its file name and
error. Its row stays as a bare usage record (owner, when, whether it finished, cost): the monthly spend and the
report limits are counted from these rows, so deleting can't make money look unspent or give back a day's reports.

Deleting an account deletes every report as above, then the sign-in and the profile. The usage records stay with
no owner, so nothing links them back to the person.

The clean-up runs every hour on the server:
- guest reports past their 7 days are deleted, and the guest's sign-in once nothing of theirs is left
  (a guest who signed up in the meantime keeps everything)
- guest sign-ins over 7 days old that never ran a report (or deleted it) are deleted
- scrambled network records older than 31 days are deleted
- files chosen for a preview and left unused for over an hour are deleted
"""
import logging
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

from fastapi import HTTPException

from ..config import GUEST_REPORT_KEEP_DAYS, NETWORK_EVENTS_KEEP_DAYS
from ..db import ReportRecord
from .accounts import Accounts, Identity
from .report_files import ReportFiles
from .report_store import ReportStore, is_report_id

logger = logging.getLogger(__name__)

NOT_FOUND = "No report with this ID."
STILL_RUNNING = "This report is still being made. You can delete it once it has finished."
ACCOUNT_STILL_RUNNING = "A report is still being made. You can delete your account once it has finished."
GUEST_HAS_NO_ACCOUNT = "Guests don't have an account to delete. You can delete your report instead."
CONFIRM_MISMATCH = "Type your username exactly as it is shown to confirm."
NO_PROFILE_CONFIRMATION = "delete"  # what to type when the account never chose a username


def erase(accounts: Accounts, files: ReportFiles, report: ReportRecord, at: Optional[datetime] = None) -> None:
    """Delete a report's files, then everything in its row except the usage record. Files first: if they can't
    be deleted, the row is left as it was and the deletion can be tried again."""
    files.delete(report.id)
    accounts.db.update_report(report.id, dataset_name=None, error=None, step="", expires_at=None,
                              deleted_at=at or accounts.now())


def delete_report(accounts: Accounts, files: ReportFiles, identity: Identity, report_id: str) -> None:
    """The caller deletes one of their reports. 404 for anything that isn't theirs, 409 while it's still running."""
    report = accounts.visible_report(identity, report_id) if is_report_id(report_id) else None
    if report is None or report.is_example:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if report.status in ("queued", "running"):
        raise HTTPException(status_code=409, detail=STILL_RUNNING)
    erase(accounts, files, report)


def delete_account(accounts: Accounts, files: ReportFiles, identity: Identity, confirm: str) -> None:
    """The caller deletes their account, confirmed by typing their username (capitals don't matter)."""
    if identity.is_guest:
        raise HTTPException(status_code=403, detail=GUEST_HAS_NO_ACCOUNT)
    profile = accounts.db.get_profile(identity.user_id)
    expected = profile.username if profile is not None else NO_PROFILE_CONFIRMATION
    if confirm.strip().lower() != expected.lower():
        raise HTTPException(status_code=400, detail=CONFIRM_MISMATCH)
    reports = accounts.db.reports_of(identity.user_id)
    if any(report.status in ("queued", "running") for report in reports):
        raise HTTPException(status_code=409, detail=ACCOUNT_STILL_RUNNING)
    for report in reports:
        erase(accounts, files, report)
    accounts.db.delete_user(identity.user_id)
    accounts.forget(identity.user_id)


@dataclass
class CleanupResult:
    guest_reports: int = 0
    guests: int = 0
    unused_guests: int = 0
    kept_for_new_accounts: int = 0
    network_records: int = 0
    previews: int = 0
    failed: int = 0


def clean_up(accounts: Accounts, files: ReportFiles, store: ReportStore, now: Optional[datetime] = None) -> CleanupResult:
    """Delete what has expired. One report that can't be deleted is logged and tried again next time."""
    now = now or accounts.now()
    db, result = accounts.db, CleanupResult()
    guests = set()
    for report in db.expired_reports(now):
        if report.status in ("queued", "running"):
            continue  # finished first, then deleted
        try:
            if report.owner_id is not None:
                is_guest = db.user_is_guest(report.owner_id)
                if is_guest is False:
                    # They signed up before the server saw them as an account: everything they made stays
                    result.kept_for_new_accounts += db.keep_reports(report.owner_id)
                    continue
                if is_guest:
                    guests.add(report.owner_id)
            erase(accounts, files, report, at=now)
            result.guest_reports += 1
        except Exception:  # noqa: BLE001 - one failure mustn't stop the rest
            logger.exception("Couldn't delete an expired guest report")
            result.failed += 1

    for guest in guests:
        try:
            if not db.reports_of(guest):  # nothing of theirs left
                db.delete_user(guest)
                result.guests += 1
        except Exception:  # noqa: BLE001
            logger.exception("Couldn't delete an expired guest's sign-in")
            result.failed += 1

    for guest in db.stale_guests(now - timedelta(days=GUEST_REPORT_KEEP_DAYS)):
        try:
            db.delete_user(guest)
            result.unused_guests += 1
        except Exception:  # noqa: BLE001
            logger.exception("Couldn't delete an unused guest sign-in")
            result.failed += 1

    result.network_records = db.delete_network_events_before(now - timedelta(days=NETWORK_EVENTS_KEEP_DAYS))
    result.previews = store.delete_expired_previews()
    return result


class CleanupSchedule:
    """Runs `clean_up` in a background thread: first after `first_run` seconds, then every `every` seconds."""

    def __init__(self, accounts: Accounts, files: ReportFiles, store: ReportStore, every: float, first_run: float) -> None:
        self._args = (accounts, files, store)
        self._every, self._first_run = every, first_run
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="strata-cleanup", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=10)

    def _loop(self) -> None:
        wait = self._first_run
        while not self._stop.wait(wait):
            try:
                result = clean_up(*self._args)
                logger.info("Clean-up: %s", result)
            except Exception:  # noqa: BLE001 - the server keeps running; the next run tries again
                logger.exception("Clean-up failed")
            wait = self._every
