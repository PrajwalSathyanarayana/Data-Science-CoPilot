"""Utility — a stand-in for Claude that declines every request, for the browser tests (STRATA_FAKE_AI=1).

Each step then does what it does when Claude can't help: the plan, the insights and the suggestions fall back to
the tools' own findings, and the report still finishes with its charts, PDF and notebook. Nothing is sent
anywhere and nothing is spent. The app refuses to start with it in production.
"""
from types import SimpleNamespace
from typing import Any


def _declined(**request: Any) -> SimpleNamespace:
    # Shaped like the SDK's response to a declined request
    return SimpleNamespace(
        content=[SimpleNamespace(type="thinking", thinking="")],
        stop_reason="refusal",
        stop_details=SimpleNamespace(category="stand_in_for_browser_tests"),
        model=request.get("model", "stand-in"),
        usage=SimpleNamespace(input_tokens=0, output_tokens=0, iterations=None),
    )


class DecliningClient:
    """Answers every request (plain or beta) with a refusal."""

    def __init__(self) -> None:
        self.messages = SimpleNamespace(create=_declined)
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=_declined))
