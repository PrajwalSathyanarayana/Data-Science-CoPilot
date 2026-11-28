"""Smoke test for backend/agents/insight_checks.py on real facts (no API calls).

Runs the real tools on tests/sample_data/shop_orders.csv (the planner falls back offline), then checks
example drafts the way the insight generator will. Run from the project root:
    python -m scripts.smoke.smoke_insight_checks
"""
import logging

from backend.agents.insight_checks import check_draft, to_insight
from backend.agents.insight_context import build_fact_sheet
from backend.agents.orchestrator import run_analysis
from backend.config import INSIGHT_GENERATOR_MAX_TOKENS, INSIGHT_KEY_FINDINGS
from backend.utils.file_handler import load_file
from scripts.smoke.common import SmokeRunner
from tests.llm_fakes import ScriptedClient, make_response


def main() -> None:
    logging.disable(logging.CRITICAL)
    runner = SmokeRunner("insight_checks")

    with open("tests/sample_data/shop_orders.csv", "rb") as handle:
        loaded = load_file(handle.read(), "shop_orders.csv")
    run = run_analysis(loaded, client=ScriptedClient([make_response("", stop_reason="refusal")] * 3))
    columns = [str(c) for c in loaded.df.columns]
    sheet = build_fact_sheet(run.tool_results, columns, INSIGHT_GENERATOR_MAX_TOKENS)
    charts = next(r for r in run.tool_results if r.tool_name == "visualization_analyzer")
    chart_ids = {chart["id"] for chart in charts.payload["charts"]}

    def fact(words: str) -> str:
        return next(fact_id for fact_id, line in sheet.lines.items() if words in line)

    delivery, region, loyalty = fact("delivery_days & rating"), fact("region & order_value:"), fact("loyalty_points: 280")

    runner.section("A good insight")
    good = check_draft({
        "category": "relationships",
        "headline": f"North orders average {{{region}.2}}, South orders only {{{region}.3}}.",
        "detail": f"region & order_value: eta {{{region}.1}}.",
        "charts": ["rel_4", "rel_999"],
        "chart_request": ["customer_segment", "rating"],
    }, sheet, columns, chart_ids)
    runner.check("passes", [], good.errors)
    runner.check("headline with real numbers", "North orders average 116.8, South orders only 37.22.", good.headline)
    runner.check("detail with real numbers", "region & order_value: eta 0.85.", good.detail)
    runner.check("real chart kept, made-up one dropped quietly", (["rel_4"], 1), (good.charts, good.chart_links_dropped))
    runner.check("chart request of two real columns kept", ["customer_segment", "rating"], good.chart_request)
    insight = to_insight(good, number=1, key_findings=INSIGHT_KEY_FINDINGS)
    runner.check("insight 1 is a key finding, filed under Relationships", (True, "Relationships"),
                 (insight.key_finding, insight.category_label))

    runner.section("Drafts sent back to the LLM")
    cases = [
        ("method name in the headline",
         {"headline": f"Pearson correlation of {{{delivery}.1}} between delivery and rating", "detail": f"Pearson {{{delivery}.1}}."},
         "headline: uses the method name 'Pearson'; keep it for the detail and use plain words"),
        ("number written directly",
         {"headline": "93% of orders have no loyalty points", "detail": f"loyalty_points: {{{loyalty}.2}} missing."},
         "headline: has a number written directly"),
        ("injected web address",
         {"headline": "Shoppers should visit cheap-loans.example", "detail": f"{{{loyalty}.1}} rows missing."},
         "headline: contains a web address; a data report never needs one"),
        ("no facts at all",
         {"headline": "This dataset is great", "detail": "Everything looks fine."},
         "uses no facts: every insight needs at least one tag from the facts"),
        ("made-up category",
         {"category": "delivery performance", "headline": "x", "detail": "y"},
         "category: Input should be"),
    ]
    for label, fields, expected_start in cases:
        draft = {"category": "data_quality", **fields}
        errors = check_draft(draft, sheet, columns, chart_ids).errors
        runner.check(label, True, len(errors) == 1 and errors[0].startswith(expected_start))

    runner.finish()


if __name__ == "__main__":
    main()
