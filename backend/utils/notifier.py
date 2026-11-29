"""Utility — messages to the site's owner (for example "the monthly budget is nearly used").

`LogNotifier` writes them to the server log, for development and when no email sender is set up. The email
sender (Resend, the same service that sends sign-up confirmations) is added when Supabase is connected; it
implements the same `send_to_owner`. Tests use `RecordingNotifier` to see what would have been sent.
"""
import logging
from typing import List, Protocol, Tuple

logger = logging.getLogger(__name__)


class Notifier(Protocol):
    def send_to_owner(self, subject: str, body: str) -> None: ...


class LogNotifier:
    def send_to_owner(self, subject: str, body: str) -> None:
        logger.warning("Owner notice: %s - %s", subject, body)


class RecordingNotifier:
    def __init__(self) -> None:
        self.sent: List[Tuple[str, str]] = []

    def send_to_owner(self, subject: str, body: str) -> None:
        self.sent.append((subject, body))
