"""Shared test setup. Runs before any test module imports the backend."""
import os
from functools import lru_cache

import pytest

# config.py requires a download signing key; tests use a fixed one when .env has none (the real key is never needed)
os.environ.setdefault("DOWNLOAD_SIGNING_KEY", "test-signing-key-not-a-secret")


@lru_cache(maxsize=1)
def stand_in_chart_pdf() -> bytes:
    """A small real one-page PDF, used in place of a Plotly chart so most tests don't start a browser."""
    from fpdf import FPDF

    pdf = FPDF(unit="pt", format=(450, 250))
    pdf.add_page()
    pdf.set_fill_color(29, 78, 216)
    pdf.rect(40, 40, 120, 160, style="F")
    return bytes(pdf.output())


@pytest.fixture(autouse=True)
def quick_chart_export(request, monkeypatch):
    """Every test gets the stand-in chart export, except those marked @pytest.mark.real_charts, which use
    Plotly's real export (a headless Chrome, 8-15 s for a full report)."""
    if request.node.get_closest_marker("real_charts"):
        return

    def export(items):
        return {key: stand_in_chart_pdf() for key, _, _, _ in items}, {}

    monkeypatch.setattr("backend.utils.report_builder.export_charts", export)


def pytest_configure(config):
    config.addinivalue_line("markers", "real_charts: uses Plotly's real chart export (needs its headless Chrome)")
