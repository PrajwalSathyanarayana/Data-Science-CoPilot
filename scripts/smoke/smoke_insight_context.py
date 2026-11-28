"""Smoke test for backend/agents/insight_context.py on a real sample file (no API calls).

Runs the real tools on tests/sample_data/shop_orders.csv (the planner falls back offline), tags the facts,
then fills tags back into example insight texts. Run from the project root:
    python -m scripts.smoke.smoke_insight_context
"""
import logging
from typing import Optional

from backend.agents.insight_context import FactSheet, build_fact_sheet, fill_placeholders
from backend.agents.orchestrator import run_analysis
from backend.config import INSIGHT_GENERATOR_MAX_TOKENS
from backend.utils.file_handler import load_file
from scripts.smoke.common import SmokeRunner
from tests.llm_fakes import ScriptedClient, make_response


def fact_with(sheet: FactSheet, words: str) -> Optional[str]:
    """The ID of the first fact whose line contains these words."""
    return next((fact_id for fact_id, line in sheet.lines.items() if words in line), None)


def main() -> None:
    logging.disable(logging.CRITICAL)
    runner = SmokeRunner("insight_context")

    with open("tests/sample_data/shop_orders.csv", "rb") as handle:
        loaded = load_file(handle.read(), "shop_orders.csv")
    # The planner is declined offline, so the run uses the Python fallback plan; the tools are real
    offline = ScriptedClient([make_response("", stop_reason="refusal")] * 3)
    run = run_analysis(loaded, client=offline)
    columns = [str(c) for c in loaded.df.columns]

    runner.section("Tagging the real tool summaries")
    sheet = build_fact_sheet(run.tool_results, columns, INSIGHT_GENERATOR_MAX_TOKENS)
    runner.check("facts (summary lines) tagged", 53, len(sheet.lines))
    runner.check("numbers tagged", 128, len(sheet.values))
    runner.check("nothing trimmed or dropped", ([], []), (sheet.truncated_tools, sheet.dropped_tools))
    runner.check("chart list left out", False, "rel_1" in sheet.text)
    runner.check("tools with facts", ["correlation_analyzer", "dataset_inspector", "missing_value_analyzer", "outlier_analyzer"],
                 sorted(set(sheet.tools.values())))

    delivery = fact_with(sheet, "delivery_days & rating")
    loyalty = fact_with(sheet, "loyalty_points: 280 missing")
    region = fact_with(sheet, "region & order_value:")
    runner.check("delivery_days & rating: first number keeps its minus sign", "-0.72", sheet.values.get(f"{delivery}.1"))
    runner.check("loyalty_points: share missing keeps its % sign", "93.3%", sheet.values.get(f"{loyalty}.2"))
    runner.check("region: North and South averages", ["116.8", "37.22"],
                 [sheet.values.get(f"{region}.2"), sheet.values.get(f"{region}.3")])

    runner.section("Filling tags back into insight text")
    good = fill_placeholders(
        f"Longer deliveries get lower ratings (Pearson {{{delivery}.1}}); "
        f"North orders average {{{region}.2}}, South {{{region}.3}}.",
        sheet, columns,
    )
    runner.check("good text passes", [], good.errors)
    runner.check("exact values filled in",
                 "Longer deliveries get lower ratings (Pearson -0.72); North orders average 116.8, South 37.22.", good.text)
    runner.check("facts used", [delivery, region], good.fact_ids)

    for label, text in [
        ("rounded number written directly", "93% of orders have no loyalty points"),
        ("worked-out number", "North orders are about 3x South's"),
        ("sign dropped", "Ratings fall as deliveries grow (0.72)"),
    ]:
        refused = fill_placeholders(text, sheet, columns)
        runner.check(f"refused: {label}", True, len(refused.errors) == 1 and "number written directly" in refused.errors[0])

    unknown = fill_placeholders("Ratings fall ({C999.1}).", sheet, columns)
    runner.check("refused: tag that is not in the facts", ["{C999.1} is not a tag in the facts"], unknown.errors)

    runner.finish()


if __name__ == "__main__":
    main()
