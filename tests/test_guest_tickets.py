"""Tests for the guest's ticket that lets their report follow them to an account they sign in to."""
from backend.utils.guest_tickets import GUEST_TICKET_SECONDS, make_ticket, ticket_guest
from backend.utils.signed_links import signed_link

NOW = 1_800_000_000.0


def test_a_ticket_names_its_guest_until_it_expires():
    ticket = make_ticket("anon-1", NOW)
    assert ticket_guest(ticket, NOW) == "anon-1"
    assert ticket_guest(ticket, NOW + GUEST_TICKET_SECONDS) == "anon-1"
    assert ticket_guest(ticket, NOW + GUEST_TICKET_SECONDS + 1) is None


def test_a_changed_ticket_is_refused():
    guest, expires, sig = make_ticket("anon-1", NOW).split(".")
    assert ticket_guest(f"anon-2.{expires}.{sig}", NOW) is None  # someone else's guest
    assert ticket_guest(f"{guest}.{int(expires) + 3600}.{sig}", NOW) is None  # a longer life
    assert ticket_guest(f"{guest}.{expires}.{sig[:-1]}x", NOW) is None


def test_malformed_tickets_are_refused():
    for ticket in ["", "anon-1", "anon-1.123", ".123.abc", "anon-1.soon.abc", "a.b.c.d"]:
        assert ticket_guest(ticket, NOW) is None


def test_a_download_links_signature_is_never_a_ticket():
    link = signed_link("a" * 32, "report.pdf", NOW)
    sig = link.split("sig=")[1]
    expires = link.split("expires=")[1].split("&")[0]
    assert ticket_guest(f"{'a' * 32}.{expires}.{sig}", NOW) is None
