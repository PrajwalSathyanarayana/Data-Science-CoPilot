"""Tests for backend/utils/report_builder.py and chart_export.py — the PDF report and its charts."""
import io
import logging
from datetime import datetime, timezone

import pytest
from pypdf import PdfReader

import backend.utils.report_builder as report_builder
from backend.agents.insight_generator import generate_insights
from backend.models import (
    FallbackFinding,
    Hypothesis,
    HypothesisResult,
    InsightResult,
    ModelSuggestion,
    Readiness,
)
from backend.utils.chart_export import export_charts, for_print
from backend.utils.report_builder import CHART_MISSING, CHECKED_LINE, build_pdf
from tests.llm_fakes import ScriptedClient, answer
from tests.test_insight_generator import clean, good_drafts, offline_run
from tests.conftest import stand_in_chart_pdf

WHEN = datetime(2026, 11, 29, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def shop_run():
    """The shop file's real tools, three checked insights (linking real charts) and suggestions."""
    logging.disable(logging.CRITICAL)
    run, df = offline_run("shop_orders.csv")
    from backend.agents.insight_generator import build_insight_context
    _, sheet = build_insight_context(run, [str(c) for c in df.columns])

    def fact(words):
        return next(fact_id for fact_id, line in sheet.lines.items() if words in line)

    run.insights = generate_insights(run, df, client=ScriptedClient([answer(insights=good_drafts(fact)), clean()]))
    run.suggestions = HypothesisResult(
        hypotheses=[Hypothesis(number=1, statement="Late orders may be returned more often.",
                               how_to_check="Compare above and below the delivery_days median (5).")],
        models=[ModelSuggestion(number=1, class_name="LogisticRegression", display_name="Logistic regression",
                                why="A clear baseline with class weights.")],
        readiness=Readiness(level="cautions", cautions=["Leave out refund_issued, which copies returned."]),
    )
    logging.disable(logging.NOTSET)
    return run


def build(run, tmp_path, name="shop_orders.csv"):
    path = tmp_path / "report.pdf"
    result = build_pdf(run, name, WHEN, str(path))
    return result, path


def text_of(path):
    return "\n".join(page.extract_text() for page in PdfReader(str(path)).pages)


def charts_on(path):
    """How many chart blocks were placed, counted from the pages' drawing resources."""
    count = 0
    for page in PdfReader(str(path)).pages:
        xobjects = page["/Resources"].get("/XObject")
        if xobjects is not None:
            count += sum(1 for name in xobjects.get_object() if str(name).startswith("/StrataChart"))
    return count


# ---------------------------------------------------------------------------
# The report's content, in the website's order
# ---------------------------------------------------------------------------

def test_pdf_holds_every_section_in_the_report_pages_order(shop_run, tmp_path):
    result, path = build(shop_run, tmp_path)
    assert result.ok and result.error is None
    text = text_of(path)
    order = ["shop_orders.csv", "Predicting: Nothing chosen", "Spotted in your data", "Key findings",
             "What to test next", "Models to try", "Before you train a model", "Checked:", "More about your data"]
    positions = [text.index(part) for part in order]
    assert positions == sorted(positions)
    assert "Orders that take longer to arrive get lower ratings." in text  # the insight's headline
    assert "Technical details: delivery_days & rating: Pearson -0.72" in text  # printed in full, not toggled
    assert "How to check it: Compare above and below the delivery_days median (5)." in text
    assert "Logistic regression" in text and "(LogisticRegression)" in text and "Start here" in text


def test_every_chart_is_placed_once_and_none_fail(shop_run, tmp_path):
    result, path = build(shop_run, tmp_path)
    charts = next(r for r in shop_run.tool_results if r.tool_name == "visualization_analyzer").payload["charts"]
    linked = {c for i in shop_run.insights.insights for c in i.charts}
    assert result.charts_placed == charts_on(path) == len(charts)  # linked ones under insights, the rest in the appendix
    assert linked and result.charts_failed == []


def test_a_chart_two_insights_use_is_drawn_once_and_the_later_one_points_back(shop_run, tmp_path):
    run = shop_run.model_copy(deep=True)
    first, second = run.insights.insights[0], run.insights.insights[1]
    shared = first.charts[0]
    second.charts = [shared, *[c for c in second.charts if c != shared]]
    charts = next(r for r in run.tool_results if r.tool_name == "visualization_analyzer").payload["charts"]
    title = next(c["title"] for c in charts if c["id"] == shared)
    result, path = build(run, tmp_path)
    assert result.charts_placed == charts_on(path) == len(charts)  # no chart drawn twice
    text = " ".join(text_of(path).split())
    order = [i.number for i in run.insights.insights if i.key_finding] + [i.number for i in run.insights.insights if not i.key_finding]
    drawn_with, later = sorted((first.number, second.number), key=order.index)
    assert f'See "{title}" with insight {drawn_with} above.' in text


def test_pages_are_letter_size_with_numbered_footers(shop_run, tmp_path):
    result, path = build(shop_run, tmp_path)
    reader = PdfReader(str(path))
    box = reader.pages[0].mediabox
    assert (round(float(box.width)), round(float(box.height))) == (612, 792)
    assert f"Page 1 of {result.pages}" in reader.pages[0].extract_text()
    assert result.pages == len(reader.pages)


def test_tools_own_lines_are_shown_when_the_ai_insights_failed(shop_run, tmp_path):
    run = shop_run.model_copy(update={"insights": InsightResult(
        source="fallback", fallback_reason="declined",
        fallback_findings=[FallbackFinding(category="data_quality", text="loyalty_points: 280 missing (93.3%)", fact_id="M3")],
    )})
    result, path = build(run, tmp_path)
    text = text_of(path)
    assert result.ok and "Findings" in text and "- loyalty_points: 280 missing (93.3%)" in text
    assert "Key findings" not in text


def test_note_is_shown_when_the_review_asks_for_it(shop_run, tmp_path):
    from backend.models import CriticResult
    run = shop_run.model_copy(update={"critic": CriticResult(status="done", show_note=True)})
    _, path = build(run, tmp_path)
    assert "Some of these findings may need a closer look." in text_of(path)


def test_not_ready_and_no_target_lines(shop_run, tmp_path):
    run = shop_run.model_copy(update={"suggestions": HypothesisResult(
        section="groups", choose_target_hint=True,
        readiness=Readiness(level="not_ready", reasons=["Only 12 rows have a value in target."]),
    )})
    text = text_of(build(run, tmp_path)[1])
    assert "Ways to find groups" in text and "Not ready for a model" in text
    assert "Choose a column to predict and re-run to get model suggestions." in text


# ---------------------------------------------------------------------------
# Failures never lose the report
# ---------------------------------------------------------------------------

def test_a_chart_that_fails_to_export_leaves_a_note_in_its_place(shop_run, tmp_path, monkeypatch):
    def export(items):
        first = items[0][0]
        return {key: stand_in_chart_pdf() for key, _, _, _ in items[1:]}, {first: "ChromeError: gone"}

    monkeypatch.setattr(report_builder, "export_charts", export)
    result, path = build(shop_run, tmp_path)
    assert result.ok and len(result.charts_failed) == 1
    assert CHART_MISSING in text_of(path)


def test_an_unexpected_error_is_reported_not_raised(shop_run, tmp_path, monkeypatch):
    def broken(*args, **kwargs):
        raise KeyError("a bug")

    monkeypatch.setattr(report_builder, "_title", broken)
    result, path = build(shop_run, tmp_path)
    assert not result.ok and result.error.startswith("KeyError") and not path.exists()


def test_odd_text_never_breaks_the_pdf(shop_run, tmp_path):
    run = shop_run.model_copy(deep=True)
    run.insights.insights[0].headline = "Tokyo 東京 orders\x07 with naïve café − 5 and " + "a" * 400
    result, path = build(run, tmp_path, name="weird \U0001F600 name.csv")
    assert result.ok
    assert "naïve café" in text_of(path)


def test_checked_line_matches_the_website(shop_run, tmp_path):
    assert "every finding was checked against the data" in CHECKED_LINE
    assert ("Checked: " + CHECKED_LINE)[:60] in text_of(build(shop_run, tmp_path)[1]).replace("\n", " ")


# ---------------------------------------------------------------------------
# Plotly's own export (a headless Chrome)
# ---------------------------------------------------------------------------

def test_webgl_scatter_is_switched_to_the_vector_kind_only():
    figure = for_print({"data": [{"type": "scattergl", "x": [1, 2], "y": [3, 4], "marker": {"color": "red"}},
                                 {"type": "bar", "x": [1], "y": [2]}], "layout": {"title": {"text": "t"}}})
    assert [t.type for t in figure.data] == ["scatter", "bar"]
    assert figure.data[0].marker.color == "red" and figure.layout.title.text == "t"


@pytest.mark.real_charts
def test_real_export_gives_one_vector_page_per_chart_at_its_size():
    bar = {"data": [{"type": "bar", "x": ["a", "b"], "y": [1, -2]}], "layout": {"title": {"text": "A bar"}}}
    exported, failed = export_charts([("wide", bar, 900, 500), ("half", bar, 450, 324)])
    assert failed == {}
    sizes = {key: tuple(round(float(v)) for v in PdfReader(io.BytesIO(pdf)).pages[0].mediabox[2:]) for key, pdf in exported.items()}
    assert sizes["wide"][0] > sizes["half"][0]  # each laid out at its own size
    assert "A bar" in PdfReader(io.BytesIO(exported["wide"])).pages[0].extract_text()  # text stays text (vector)


@pytest.mark.real_charts
def test_real_pdf_with_every_shop_chart(shop_run, tmp_path):
    result, path = build(shop_run, tmp_path)
    assert result.ok and result.charts_failed == [] and result.charts_placed == charts_on(path)


def test_chart_drawings_are_stored_compressed(shop_run, tmp_path):
    # Uncompressed, a scatter chart's points added several MB each (a 39-chart report was 32 MB, not 1 MB)
    _, path = build(shop_run, tmp_path)
    reader = PdfReader(str(path))
    for page in reader.pages:
        assert page["/Contents"].get_object().get("/Filter") == "/FlateDecode"
        for xobject in (page["/Resources"].get("/XObject") or {}).values():
            assert xobject.get_object().get("/Filter") == "/FlateDecode"
