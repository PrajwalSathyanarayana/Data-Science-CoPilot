"""Utility — protections against one person making many accounts or guest reports.

- **Scrambled network IDs:** an IP address is turned into a 64-character keyed hash, so "the same network" can be
  recognised without storing the address. IPv6 addresses are grouped by their first 64 bits, the block a single
  home or phone normally gets, so one household doesn't look like millions of networks.
- **Sign-ups per network:** at most SIGNUPS_PER_NETWORK_PER_DAY new accounts a day from one network.
- **Throwaway email addresses:** refused, using the public disposable-email-domains list (CC0, in
  backend/assets/disposable_email_domains.txt), checked against the domain and every parent domain.
- **One check per account:** every account passes these checks once, recorded by its ID. Supabase asks the server
  before it creates an account (backend/routes/auth_hook.py); a guest who turns their guest sign-in into an account
  isn't a new account, so they are checked the first time they start an analysis as one.

The bot check (Cloudflare Turnstile) is done by Supabase itself, for sign-ups, sign-ins, password resets and guest
sign-ins, so it can't be skipped by calling Supabase directly.
"""
import hashlib
import hmac
import ipaddress
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import FrozenSet, Optional

from ..config import DOWNLOAD_SIGNING_KEY, NETWORK_EVENTS_KEEP_DAYS, SIGNUPS_PER_NETWORK_PER_DAY
from ..db import AccountsDatabase
from .usage_limits import day_start

DISPOSABLE_LIST = Path(__file__).resolve().parent.parent / "assets" / "disposable_email_domains.txt"

MESSAGES = {
    "bad_email": "Please enter a valid email address.",
    "disposable_email": "Please use a permanent email address. Temporary inboxes can't be used to sign up.",
    "network_signups": "Too many accounts have been created from your network today. Please try again tomorrow.",
}


# ---------------------------------------------------------------------------
# Scrambled network IDs
# ---------------------------------------------------------------------------

def network_id(ip: str, key: str = DOWNLOAD_SIGNING_KEY) -> Optional[str]:
    """The 64-character scrambled form of an IP address's network, or None if `ip` isn't an address.

    A keyed hash (HMAC-SHA256), so nobody can turn it back into the address or build a table of all addresses
    without the server's key. IPv6 is grouped by its /64 block.
    """
    try:
        address = ipaddress.ip_address(ip.strip())
    except ValueError:
        return None
    if address.version == 6 and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    network = str(ipaddress.ip_network(f"{address}/64", strict=False).network_address) if address.version == 6 else str(address)
    return hmac.new(key.encode(), f"network:{network}".encode(), hashlib.sha256).hexdigest()


# ---------------------------------------------------------------------------
# Throwaway email addresses
# ---------------------------------------------------------------------------

@lru_cache(maxsize=1)
def disposable_domains() -> FrozenSet[str]:
    lines = DISPOSABLE_LIST.read_text(encoding="utf-8").splitlines()
    return frozenset(line.strip().lower() for line in lines if line.strip() and not line.startswith("#"))


def email_domain(email: str) -> Optional[str]:
    """The domain of a plausible email address, lower case, or None."""
    text = email.strip().lower()
    if text.count("@") != 1:
        return None
    local, domain = text.split("@")
    if not local or "." not in domain or domain.startswith(".") or domain.endswith(".") or " " in text:
        return None
    return domain


def is_disposable(email: str) -> bool:
    """True for addresses at a throwaway service, including its subdomains (x.mailinator.com)."""
    domain = email_domain(email)
    if domain is None:
        return False
    parts = domain.split(".")
    blocked = disposable_domains()
    return any(".".join(parts[i:]) in blocked for i in range(len(parts) - 1))


# ---------------------------------------------------------------------------
# Sign-ups per network
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SignupDecision:
    allowed: bool
    reason: Optional[str] = None
    message: Optional[str] = None


def check_signup(db: AccountsDatabase, email: Optional[str], network: Optional[str], now: datetime) -> SignupDecision:
    """Whether a new account may be created: a real, permanent email address, and room left for this network.
    `email` is None for a Google, Microsoft or GitHub sign-in that shares no address: only the network is checked."""
    if email is not None:
        if email_domain(email) is None:
            return SignupDecision(False, "bad_email", MESSAGES["bad_email"])
        if is_disposable(email):
            return SignupDecision(False, "disposable_email", MESSAGES["disposable_email"])
    if network is not None and db.count_network_events(network, "signup", day_start(now)) >= SIGNUPS_PER_NETWORK_PER_DAY:
        return SignupDecision(False, "network_signups", MESSAGES["network_signups"])
    return SignupDecision(True)


def record_signup(db: AccountsDatabase, network: Optional[str], now: datetime) -> None:
    """Count a new account against its network, and clear network records past their keeping time."""
    if network is not None:
        db.add_network_event(network, "signup", at=now)
    db.delete_network_events_before(now - timedelta(days=NETWORK_EVENTS_KEEP_DAYS))


def admit_account(db: AccountsDatabase, user_id: str, email: Optional[str], network: Optional[str],
                  now: datetime) -> SignupDecision:
    """Run the sign-up checks for an account and, if it passes, count it against its network and record that it
    was checked, so it's never checked or counted twice."""
    decision = check_signup(db, email, network, now)
    if decision.allowed:
        record_signup(db, network, now)
        db.mark_signup_checked(user_id, now)
    return decision
