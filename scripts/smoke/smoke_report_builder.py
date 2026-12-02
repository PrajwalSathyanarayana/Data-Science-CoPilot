"""Smoke test for backend/utils/report_builder.py: a real PDF of shop_orders.csv with Plotly's real chart export.

Offline (no AI): the insights and suggestions are scripted, the tools and charts are real. Needs Plotly's
headless Chrome (python -c "import plotly.io as pio; pio.get_chrome()"). Run from the project root:
    python -m scripts.smoke.smoke_report_builder
    python -m scripts.smoke.smoke_report_builder --keep   (also saves the PDF as report_preview.pdf)
"""
import argparse
import logging
import shutil
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from pypdf import PdfReader

from backend.agents.insight_generator import build_insight_context, generate_insights
from backend.models import Hypothesis, HypothesisResult, ModelSuggestion, Readiness
from backend.utils.report_builder import build_pdf
from scripts.smoke.common import SmokeRunner
from scripts.smoke.smoke_insight_generator import offline_shop_run
from tests.llm_fakes import ScriptedClient, answer


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--keep", action="store_true", help="save the PDF as report_preview.pdf")
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    runner = SmokeRunner("report_builder: report.pdf with the website's own charts")

    run, df = offline_shop_run()
    _, sheet = build_insight_context(run, [str(c) for c in df.columns])
    delivery = next(f for f, line in sheet.lines.items() if "delivery_days & rating" in line)
    drafts = [{"category": "relationships", "headline": "Orders that take longer to arrive tend to get lower ratings.",
               "detail": f"delivery_days & rating: Pearson {{{delivery}.1}}.", "charts": ["rel_7"]}]
    run.insights = generate_insights(run, df, client=ScriptedClient([answer(insights=drafts), answer(flagged=[])]))
    run.suggestions = HypothesisResult(
        hypotheses=[Hypothesis(number=1, statement="Late orders may get lower ratings.", how_to_check="Compare by delivery week.")],
        models=[ModelSuggestion(number=1, class_name="KMeans", display_name="K means", why="Scale the columns first.")],
        section="groups", choose_target_hint=True, readiness=Readiness(),
    )

    folder = Path(tempfile.mkdtemp())
    started = time.perf_counter()
    result = build_pdf(run, "shop_orders.csv", datetime(2026, 11, 29, tzinfo=timezone.utc), str(folder / "report.pdf"))
    seconds = time.perf_counter() - started
    charts = next(r for r in run.tool_results if r.tool_name == "visualization_analyzer").payload["charts"]
    reader = PdfReader(str(folder / "report.pdf"))
    text = "\n".join(page.extract_text() for page in reader.pages)

    runner.section("The PDF")
    runner.check("built", (True, None), (result.ok, result.error))
    runner.check("every chart placed, none failed", (len(charts), []), (result.charts_placed, result.charts_failed))
    runner.check("Letter pages", (612, 792), tuple(round(float(v)) for v in reader.pages[0].mediabox[2:]))
    runner.check("sections in the website's order", True, all(
        text.index(a) < text.index(b) for a, b in [("Spotted in your data", "Key findings"), ("Key findings", "What to test next"),
                                                   ("What to test next", "Ways to find groups"), ("Checked:", "More about your data")]))
    runner.check("number filled in by Python", True, "delivery_days & rating: Pearson -0.72." in text)
    runner.check("built in under a minute", True, seconds < 60)
    print(f"\n{result.pages} pages, {result.charts_placed} charts, {seconds:.1f} s")
    if args.keep:
        shutil.copy(folder / "report.pdf", "report_preview.pdf")
        print("Saved as report_preview.pdf")
    runner.finish()


if __name__ == "__main__":
    main()
