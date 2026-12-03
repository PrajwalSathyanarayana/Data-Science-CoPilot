"""Tests for the accounts database: the fake's behaviour, and the SQL's access rules as written."""
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.db import FakeDatabase, Profile, ReportNotFound, ReportRecord, UsernameTaken

SQL = (Path(__file__).parent.parent / "supabase" / "migrations" / "0001_initial_schema.sql").read_text(encoding="utf-8")
NOW = datetime(2026, 11, 29, 12, tzinfo=timezone.utc)
PRIYA, SAM = "user-priya", "user-sam"


def report(n: int, owner=PRIYA, when=NOW, cost=0.2, **fields) -> ReportRecord:
    return ReportRecord(id=f"{n:032x}", owner_id=owner, dataset_name="shop_orders.csv", status="done",
                        created_at=when, cost_usd=cost, **fields)


def profile(user_id=PRIYA, username="priya_s") -> Profile:
    return Profile(id=user_id, first_name="Priya", last_name="Sharma", username=username, created_at=NOW)


@pytest.fixture
def db():
    return FakeDatabase()


# ---------------------------------------------------------------------------
# Profiles
# ---------------------------------------------------------------------------

def test_usernames_are_unique_ignoring_capitals(db):
    db.save_profile(profile())
    with pytest.raises(UsernameTaken):
        db.save_profile(profile(SAM, "PRIYA_S"))
    db.save_profile(profile(PRIYA, "Priya_S"))  # changing the capitals of your own username is fine
    assert db.get_profile(PRIYA).username == "Priya_S"


def test_usernames_only_use_letters_digits_and_underscores():
    with pytest.raises(ValidationError):
        profile(username="pri ya!")
    with pytest.raises(ValidationError):
        profile(username="ab")  # too short


# ---------------------------------------------------------------------------
# Reports: who sees what
# ---------------------------------------------------------------------------

def test_users_see_only_their_own_reports_and_the_examples(db):
    db.add_report(report(1, PRIYA))
    db.add_report(report(2, SAM))
    db.add_report(report(3, owner=None, is_example=True))
    assert db.report_for_user(f"{1:032x}", PRIYA) is not None
    assert db.report_for_user(f"{2:032x}", PRIYA) is None  # even with the right ID
    assert db.report_for_user(f"{3:032x}", PRIYA) is not None and db.report_for_user(f"{3:032x}", None) is not None
    assert db.report_for_user(f"{1:032x}", None) is None  # not signed in: examples only
    assert [r.id for r in db.reports_of(PRIYA)] == [f"{1:032x}"]


def test_a_report_needs_an_owner_unless_it_is_an_example():
    with pytest.raises(ValidationError):
        report(1, owner=None)
    assert report(1, owner=None, is_example=True).owner_id is None


def test_report_ids_must_be_our_format():
    with pytest.raises(ValidationError):
        ReportRecord(id="../../etc", owner_id=PRIYA, dataset_name="a.csv", status="done", created_at=NOW)


def test_updates_are_checked_like_new_rows(db):
    db.add_report(report(1))
    updated = db.update_report(f"{1:032x}", status="failed", failure="unexpected", refunded=True)
    assert (updated.status, updated.failure, updated.refunded) == ("failed", "unexpected", True)
    with pytest.raises(ValidationError):
        db.update_report(f"{1:032x}", status="exploded")
    with pytest.raises(ReportNotFound):
        db.update_report(f"{9:032x}", status="done")


# ---------------------------------------------------------------------------
# Usage and spend
# ---------------------------------------------------------------------------

def test_refunded_and_example_reports_dont_count_against_limits(db):
    day = NOW.replace(hour=0)
    db.add_report(report(1, when=NOW))
    db.add_report(report(2, when=NOW, refunded=True))  # our failure: free
    db.add_report(report(3, when=day - timedelta(days=1)))  # yesterday
    db.add_report(report(4, SAM, when=NOW))  # someone else
    assert db.count_reports(PRIYA, since=day) == 1
    assert db.count_reports(PRIYA, since=day - timedelta(days=2)) == 2


def test_a_report_made_as_a_guest_can_be_left_out_of_the_count(db):
    day = NOW.replace(hour=0)
    db.add_report(report(1, when=NOW, made_as_guest=True))  # the free one, from before signing up
    db.add_report(report(2, when=NOW))
    assert db.count_reports(PRIYA, since=day) == 2  # a guest's own check counts everything
    assert db.count_reports(PRIYA, since=day, guest_reports=False) == 1  # an account's limits skip the free one



def test_a_guests_live_reports_move_to_the_account_and_keep_counting_for_the_guest(db):
    guest = "anon-1"
    db.add_report(report(1, guest, when=NOW, expires_at=NOW + timedelta(days=7)))  # live: moves
    db.add_report(report(2, guest, when=NOW - timedelta(days=8), expires_at=NOW - timedelta(days=1)))  # expired: stays
    db.add_report(ReportRecord(id=f"{3:032x}", owner_id=guest, status="done", created_at=NOW, deleted_at=NOW))  # deleted: stays
    db.add_report(report(4, PRIYA, when=NOW))  # Priya's own

    assert db.move_guest_reports(guest, PRIYA, NOW) == 1
    moved = db.get_report(f"{1:032x}")
    assert (moved.owner_id, moved.moved_from, moved.expires_at) == (PRIYA, guest, None)
    assert db.get_report(f"{2:032x}").owner_id == guest and db.get_report(f"{3:032x}").owner_id == guest
    assert {r.id for r in db.reports_of(PRIYA)} == {f"{1:032x}", f"{4:032x}"}
    # Priya's limits see only the report she started; the guest still has used theirs
    day = NOW.replace(hour=0)
    assert db.count_reports(PRIYA, since=day) == 1
    assert db.count_reports(guest, since=day) == 2  # the moved one and the deleted one (deleted still count)
    assert db.move_guest_reports(guest, PRIYA, NOW) == 0  # nothing left to move


def test_monthly_spend_counts_every_report_including_refunded(db):
    month = NOW.replace(day=1, hour=0)
    db.add_report(report(1, cost=0.209))
    db.add_report(report(2, cost=0.135, refunded=True))  # the money was spent anyway
    db.add_report(report(3, cost=5.0, when=month - timedelta(days=1)))  # last month
    assert db.spend_since(month) == pytest.approx(0.344)


def test_settings_start_at_the_agreed_budget_and_can_be_raised(db):
    settings = db.get_settings()
    assert (settings.monthly_budget_usd, settings.warning_at_usd, settings.warning_sent_for) == (15.0, 12.0, None)
    assert db.update_settings(monthly_budget_usd=25.0).monthly_budget_usd == 25.0
    with pytest.raises(ValidationError):
        db.update_settings(monthly_budget_usd=-1)


# ---------------------------------------------------------------------------
# Network protections
# ---------------------------------------------------------------------------

def test_network_events_are_counted_per_network_and_kind_and_expire(db):
    net, other = "a" * 64, "b" * 64
    db.add_network_event(net, "signup", at=NOW - timedelta(hours=2))
    db.add_network_event(net, "signup", at=NOW - timedelta(days=40))
    db.add_network_event(net, "guest_report", at=NOW)
    db.add_network_event(other, "signup", at=NOW)
    assert db.count_network_events(net, "signup", since=NOW - timedelta(days=1)) == 1
    assert db.delete_network_events_before(NOW - timedelta(days=31)) == 1


def test_raw_addresses_are_refused(db):
    with pytest.raises(ValueError):
        db.add_network_event("192.168.0.1", "signup")


# ---------------------------------------------------------------------------
# The SQL's access rules, as written
# ---------------------------------------------------------------------------

def test_every_table_has_row_level_security_on():
    tables = re.findall(r"create table public\.(\w+)", SQL)
    assert sorted(tables) == ["network_events", "profiles", "reports", "site_settings"]
    for table in tables:
        assert f"alter table public.{table} enable row level security;" in SQL, table


def test_only_profiles_and_reports_are_readable_by_users():
    readable = set(re.findall(r'create policy "[^"]+" on public\.(\w+)\s+for select', SQL))
    assert readable == {"profiles", "reports"}
    assert "for select using (owner_id = auth.uid() or is_example)" in SQL
    # Nothing lets a user write a report, settings or network events
    assert not re.search(r"on public\.(reports|site_settings|network_events)\s+for (insert|update|delete|all)", SQL)


def test_users_can_change_only_their_names_and_username():
    assert "revoke update on public.profiles from authenticated;" in SQL
    assert "grant update (first_name, last_name, username) on public.profiles to authenticated;" in SQL


def test_report_files_are_in_a_private_bucket():
    assert "values ('reports', 'reports', false)" in SQL
