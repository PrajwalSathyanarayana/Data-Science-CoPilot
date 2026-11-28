"""Tests for backend/models/insight.py and backend/agents/insight_checks.py — one insight's checks."""
import pytest
from pydantic import ValidationError

from backend.agents.insight_checks import check_draft, to_insight
from backend.agents.insight_context import build_fact_sheet
from backend.config import INSIGHT_CHARTS_MAX, INSIGHT_DETAIL_MAX_CHARS, INSIGHT_HEADLINE_MAX_CHARS
from backend.models import CATEGORY_LABELS, InsightAnswer, InsightResult, ToolResult

COLUMNS = ["delivery_days", "rating", "region", "order_value", "loyalty_points"]
CHART_IDS = {"rel_4", "rel_7", "dist_1"}
SHEET = build_fact_sheet([
    ToolResult(tool_name="correlation_analyzer", success=True, payload={}, summary="\n".join([
        "Relationships: measured 14 of 18 columns",
        "- delivery_days & rating: Pearson -0.72, Spearman -0.72; as one rises, the other falls",
        "- region & order_value: 0.85 (eta); average order_value highest for 'north' (116.8), lowest for 'south' (37.22)",
    ])),
    ToolResult(tool_name="missing_value_analyzer", success=True, payload={}, summary="- loyalty_points: 280 missing (93.3%)"),
], COLUMNS, 40000)


def draft(**overrides):
    """A draft that passes every check; each test changes one thing."""
    data = {
        "category": "relationships",
        "headline": "Orders that take longer to arrive get lower ratings.",
        "detail": "delivery_days & rating: Pearson {C2.1}, Spearman {C2.2}.",
        "charts": ["rel_7"],
    }
    data.update(overrides)
    return data


def check(**overrides):
    return check_draft(draft(**overrides), SHEET, COLUMNS, CHART_IDS)


# ---------------------------------------------------------------------------
# A good draft
# ---------------------------------------------------------------------------

def test_good_draft_passes_with_numbers_filled_in():
    result = check()
    assert result.passed
    assert result.detail == "delivery_days & rating: Pearson -0.72, Spearman -0.72."
    assert result.fact_ids == ["C2"]
    assert result.charts == ["rel_7"]


def test_headline_may_use_everyday_numbers():
    result = check(headline="North orders average {C3.2}, South orders {C3.3}.", detail="region & order_value: eta {C3.1}.")
    assert result.passed
    assert result.headline == "North orders average 116.8, South orders 37.22."
    assert result.fact_ids == ["C3"]


def test_passed_draft_becomes_an_insight_and_the_first_three_are_key_findings():
    first = to_insight(check(), number=1, key_findings=3)
    fourth = to_insight(check(), number=4, key_findings=3)
    assert first.key_finding and not fourth.key_finding
    assert first.category_label == "Relationships"


def test_failed_draft_cannot_become_an_insight():
    with pytest.raises(ValueError):
        to_insight(check(headline="93% of orders"), number=1, key_findings=3)


# ---------------------------------------------------------------------------
# Errors that go back to the LLM
# ---------------------------------------------------------------------------

def test_unknown_category_is_an_error():
    result = check(category="delivery performance")
    assert not result.passed
    assert result.errors[0].startswith("category:")


def test_missing_field_is_an_error():
    result = check_draft({"category": "relationships", "headline": "x"}, SHEET, COLUMNS, CHART_IDS)
    assert any(error.startswith("detail:") for error in result.errors)


def test_number_written_directly_is_an_error_in_the_field_it_is_in():
    result = check(headline="93% of orders have no loyalty points")
    assert len(result.errors) == 1
    assert result.errors[0].startswith("headline: has a number written directly")


def test_insight_without_any_fact_is_an_error():
    result = check(detail="Ratings fall as deliveries take longer.")
    assert result.errors == ["uses no facts: every insight needs at least one tag from the facts"]


@pytest.mark.parametrize("text", [
    "Visit https://cheap-loans.example for help ({C2.1})",
    "See www.example.com ({C2.1})",
    "Ask sales@example.com ({C2.1})",
    "Go to cheap-loans.example now ({C2.1})",
    "Read [this](https://x.example) ({C2.1})",
    "<b>Important</b> ({C2.1})",
])
def test_links_emails_web_addresses_and_html_are_errors(text):
    result = check(detail=text)
    assert any("detail: contains" in error for error in result.errors)


def test_method_names_are_errors_in_the_headline_only():
    in_headline = check(headline="Delivery time and rating have a Pearson correlation of {C2.1}.")
    assert any("method name 'Pearson'" in error for error in in_headline.errors)
    assert check(detail="Pearson {C2.1}, a strong falling relationship.").passed


@pytest.mark.parametrize("word", ["Spearman", "eta", "phi", "Cramer", "point-biserial", "IQR", "Mahalanobis"])
def test_every_method_name_is_caught_in_the_headline(word):
    result = check(headline=f"Rating and delivery ({word})")
    assert any("method name" in error for error in result.errors)


def test_lengths_are_measured_after_filling_in():
    long_headline = "Ratings fall " + "a lot " * 40
    assert any(f"the most is {INSIGHT_HEADLINE_MAX_CHARS}" in e for e in check(headline=long_headline).errors)
    long_detail = "{C2.1} " + "word " * 100
    assert any(f"the most is {INSIGHT_DETAIL_MAX_CHARS}" in e for e in check(detail=long_detail).errors)


def test_column_names_never_count_against_a_draft():
    columns = COLUMNS + ["pearson_r", "site.com"]
    result = check_draft(draft(headline="pearson_r and site.com move together."), SHEET, columns, CHART_IDS)
    assert result.passed


# ---------------------------------------------------------------------------
# Fixed quietly (no retry)
# ---------------------------------------------------------------------------

def test_unknown_chart_ids_are_dropped_without_an_error():
    result = check(charts=["rel_7", "rel_99", "rel_7", "dist_1"])
    assert result.passed
    assert result.charts == ["rel_7", "dist_1"]
    assert result.chart_links_dropped == 1


def test_chart_links_are_capped():
    result = check_draft(draft(charts=["rel_4", "rel_7", "dist_1", "c4"]), SHEET, COLUMNS, CHART_IDS | {"c4"})
    assert len(result.charts) == INSIGHT_CHARTS_MAX


def test_single_chart_id_is_read_as_a_list():
    assert check(charts="rel_4").charts == ["rel_4"]


def test_chart_request_of_two_real_columns_is_kept():
    result = check(chart_request=["region", "rating"])
    assert result.passed
    assert result.chart_request == ["region", "rating"]


@pytest.mark.parametrize("pair", [["region", "nope"], ["region"], ["region", "region"], ["a", "b", "c"]])
def test_bad_chart_request_is_dropped_without_an_error(pair):
    result = check(chart_request=pair)
    assert result.passed
    assert result.chart_request is None
    assert result.chart_request_dropped


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

def test_answer_needs_at_least_one_insight():
    with pytest.raises(ValidationError):
        InsightAnswer.model_validate_json('{"insights": []}')
    assert len(InsightAnswer.model_validate_json('{"insights": [{"x": 1}], "extra": true}').insights) == 1


def test_fallback_reason_goes_with_fallback_source():
    with pytest.raises(ValidationError):
        InsightResult(source="fallback")
    with pytest.raises(ValidationError):
        InsightResult(source="llm", fallback_reason="why")
    assert InsightResult(source="fallback", fallback_reason="the AI was unavailable").stats.screening == "not_run"


def test_every_category_has_a_label():
    assert set(CATEGORY_LABELS) == {
        "data_quality", "relationships", "unusual_values", "over_time", "target_and_modelling", "other",
    }
