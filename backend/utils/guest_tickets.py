"""Utility — a guest's ticket for bringing their report to the account they sign in to.

Signing in to an account someone already has replaces the guest's sign-in in the browser, so the website asks for
this ticket first, while it is still the guest, and hands it back once the account is signed in. A ticket looks like
<guest id>.<expiry time>.<signature>: an HMAC-SHA256 of the guest's ID and the expiry, made with a secret only the
server knows, so it can't be made for someone else's guest or changed. It lasts a day, enough for a sign-in by email
link (whose links last an hour) or through Google or GitHub.
"""
import base64
import hashlib
import hmac
import time
from typing import Optional

from ..config import DOWNLOAD_SIGNING_KEY

GUEST_TICKET_SECONDS = 24 * 3600
_PURPOSE = "guest-report-move"  # so a ticket's signature can never pass for a download link's, or the other way


def _signature(guest_id: str, expires: int) -> str:
    message = f"{_PURPOSE}/{guest_id}/{expires}".encode()
    digest = hmac.new(DOWNLOAD_SIGNING_KEY.encode(), message, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def make_ticket(guest_id: str, now: Optional[float] = None) -> str:
    expires = int(now if now is not None else time.time()) + GUEST_TICKET_SECONDS
    return f"{guest_id}.{expires}.{_signature(guest_id, expires)}"


def ticket_guest(ticket: str, now: Optional[float] = None) -> Optional[str]:
    """The guest a valid, unexpired ticket was made for, or None."""
    parts = ticket.split(".")
    if len(parts) != 3 or not parts[0] or not parts[1].isdigit():
        return None
    guest_id, expires, sig = parts[0], int(parts[1]), parts[2]
    # Compared in constant time, so the response time never hints at how much of a guess was right
    if not hmac.compare_digest(_signature(guest_id, expires), sig):
        return None
    if (now if now is not None else time.time()) > expires:
        return None
    return guest_id
