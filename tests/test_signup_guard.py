"""Tests for backend/utils/signup_guard.py — scrambled networks, throwaway emails, sign-ups per network, bot check."""
from datetime import datetime, timedelta, timezone

from backend.db import FakeDatabase
from backend.utils.signup_guard import (
    MESSAGES,
    check_signup,
    disposable_domains,
    email_domain,
    is_disposable,
    network_id,
    admit_account,
    record_signup,
)

NOW = datetime(2026, 11, 29, 15, tzinfo=timezone.utc)
KEY = "test-key"


# ---------------------------------------------------------------------------
# Scrambled network IDs
# ---------------------------------------------------------------------------

def test_network_ids_never_contain_the_address():
    scrambled = network_id("203.0.113.7", KEY)
    assert len(scrambled) == 64 and "203" not in scrambled
    assert network_id("203.0.113.7", KEY) == scrambled  # the same network is recognised
    assert network_id("203.0.113.8", KEY) != scrambled
    assert network_id("203.0.113.7", "another-key") != scrambled  # can't be matched without the server's key


def test_ipv6_is_grouped_by_household_block():
    a = network_id("2001:db8:abcd:12::1", KEY)
    assert a == network_id("2001:db8:abcd:12:ffff::99", KEY)  # same /64: one home or phone
    assert a != network_id("2001:db8:abcd:13::1", KEY)
    assert network_id("::ffff:203.0.113.7", KEY) == network_id("203.0.113.7", KEY)  # IPv4 written as IPv6


def test_non_addresses_give_no_id():
    assert network_id("not-an-ip", KEY) is None and network_id("", KEY) is None


# ---------------------------------------------------------------------------
# Throwaway email addresses
# ---------------------------------------------------------------------------

def test_the_public_list_is_loaded_and_common_providers_are_not_on_it():
    domains = disposable_domains()
    assert len(domains) > 5000 and {"mailinator.com", "10minutemail.com"} <= domains
    assert not {"gmail.com", "outlook.com", "yahoo.com", "icloud.com", "ualberta.ca"} & domains


def test_throwaway_addresses_and_their_subdomains_are_caught():
    assert is_disposable("someone@mailinator.com")
    assert is_disposable("Someone@MAILINATOR.COM ")
    assert is_disposable("x@team.mailinator.com")
    assert not is_disposable("priya@gmail.com") and not is_disposable("p@cs.ualberta.ca")


def test_email_shapes():
    assert email_domain("priya@gmail.com") == "gmail.com"
    for bad in ("no-at-sign", "a@b", "@gmail.com", "a@@gmail.com", "a b@gmail.com", "a@gmail."):
        assert email_domain(bad) is None, bad


# ---------------------------------------------------------------------------
# Sign-ups
# ---------------------------------------------------------------------------

def test_three_signups_a_day_per_network():
    db, net = FakeDatabase(), network_id("203.0.113.7", KEY)
    for _ in range(3):
        assert check_signup(db, "priya@gmail.com", net, NOW).allowed
        record_signup(db, net, NOW)
    decision = check_signup(db, "fourth@gmail.com", net, NOW)
    assert (decision.allowed, decision.reason, decision.message) == (False, "network_signups", MESSAGES["network_signups"])
    assert check_signup(db, "fourth@gmail.com", network_id("198.51.100.1", KEY), NOW).allowed  # another network
    assert check_signup(db, "fourth@gmail.com", net, NOW + timedelta(days=1)).allowed  # tomorrow


def test_throwaway_and_malformed_emails_are_refused_before_counting():
    db = FakeDatabase()
    assert check_signup(db, "x@mailinator.com", None, NOW).reason == "disposable_email"
    assert check_signup(db, "not an email", None, NOW).reason == "bad_email"


def test_old_network_records_are_cleared_when_a_signup_is_recorded():
    db, net = FakeDatabase(), network_id("203.0.113.7", KEY)
    db.add_network_event(net, "signup", at=NOW - timedelta(days=40))
    record_signup(db, net, NOW)
    assert db.count_network_events(net, "signup", NOW - timedelta(days=60)) == 1  # only today's


def test_a_sign_in_with_no_shared_email_is_checked_by_network_only():
    db, net = FakeDatabase(), network_id("203.0.113.7", KEY)
    assert check_signup(db, None, net, NOW).allowed
    for _ in range(3):
        record_signup(db, net, NOW)
    assert check_signup(db, None, net, NOW).reason == "network_signups"


def test_an_admitted_account_is_counted_and_recorded_once():
    db, net = FakeDatabase(), network_id("203.0.113.7", KEY)
    assert admit_account(db, "u-1", "priya@gmail.com", net, NOW).allowed
    assert db.signup_checked("u-1") and db.count_network_events(net, "signup", NOW - timedelta(days=1)) == 1
    refused = admit_account(db, "u-2", "x@mailinator.com", net, NOW)
    assert refused.reason == "disposable_email" and not db.signup_checked("u-2")
    assert db.count_network_events(net, "signup", NOW - timedelta(days=1)) == 1  # refused ones aren't counted
