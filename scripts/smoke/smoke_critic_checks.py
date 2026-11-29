"""Smoke test for backend/agents/critic_checks.py on tests/sample_data/shop_orders.csv. Offline: no API calls.

The insights and reviews are scripted to match wording problems seen in the first full live run. Run from the
project root:
    python -m scripts.smoke.smoke_critic_checks
"""
import logging

from backend.agents.critic_checks import decide, needs_note, renumber
from backend.agents.insight_checks import check_draft, to_insight
from backend.agents.insight_generator import build_insight_context
from backend.config import INSIGHT_KEY_FINDINGS
from backend.models import CriticReview
from scripts.smoke.common import SmokeRunner
from scripts.smoke.smoke_insight_generator import offline_shop_run


def main() -> None:
    logging.disable(logging.CRITICAL)
    runner = SmokeRunner("critic_checks (offline, scripted reviews)")
    run, df = offline_shop_run()
    columns = [str(c) for c in df.columns]
    _, sheet = build_insight_context(run, columns)
    charts = {c["id"] for r in run.tool_results if r.tool_name == "visualization_analyzer" for c in r.payload["charts"]}

    def fact(words: str) -> str:
        return next(fact_id for fact_id, line in sheet.lines.items() if words in line)

    delivery, basket, segment = fact("delivery_days & rating"), fact("basket_items: 1 high"), fact("customer_segment & payment")

    def insight(number: int, category: str, headline: str, detail: str):
        draft = {"category": category, "headline": headline, "detail": detail, "charts": []}
        return to_insight(check_draft(draft, sheet, columns, charts), number, INSIGHT_KEY_FINDINGS)

    def apply(item, **review):
        return decide(item, CriticReview(number=item.number, **review), 1, sheet, columns, charts)

    runner.section("A misread fact, reworded with the same tags")
    misread = insight(1, "relationships", "Slower deliveries go with better ratings.",
                      f"delivery_days & rating: Pearson {{{delivery}.1}}.")
    fixed = apply(misread, problem="misreads_fact", reason="the link is negative",
                  headline="Slower deliveries go with lower ratings.")
    runner.check("outcome", "reworded", fixed.change.outcome)
    runner.check("new headline", "Slower deliveries go with lower ratings.", fixed.insight.headline)
    runner.check("number still filled in by Python", "delivery_days & rating: Pearson -0.72.", fixed.insight.detail)

    runner.section("A confusing range (\"normal range -4 to 12\" for a count), reworded")
    unclear = insight(2, "unusual_values", "One basket is far bigger than the rest.",
                      f"basket_items: normal range {{{basket}.3}} to {{{basket}.4}}, highest {{{basket}.6}}.")
    reworded = apply(unclear, problem="unclear", reason="a negative range for a count confuses readers",
                     detail=f"basket_items: most baskets hold up to {{{basket}.4}} items; one holds {{{basket}.6}}.")
    runner.check("new detail", "basket_items: most baskets hold up to 12 items; one holds 200.", reworded.insight.detail)

    runner.section("Problems that can't be fixed")
    filler = insight(3, "relationships", "Customer segment and payment method are linked.",
                     f"customer_segment & payment_method: Cramer's V {{{segment}.1}}.")
    runner.check("filler removed", (None, "removed"), (
        apply(filler, problem="filler").insight, apply(filler, problem="filler").change.outcome))
    cause = apply(misread, problem="claims_cause", reason="says slow delivery causes bad ratings")
    runner.check("cause claim with no rewrite removed", (None, ["no rewrite was given"]), (cause.insight, cause.change.rewrite_errors))
    digits = apply(unclear, problem="unclear", detail="basket_items: one basket holds 200 items.")
    runner.check("unclear, rewrite with its own digits refused: kept as it was",
                 ("kept_unclear", True, unclear.detail), (digits.change.outcome, digits.rewrite_refused, digits.insight.detail))

    runner.section("The note and renumbering")
    runner.check("1 unclear insight of 1 never gets the note", False, needs_note(1, 1))
    runner.check("5 unclear of 8 gets the note", True, needs_note(5, 8))
    kept = renumber([fixed.insight, reworded.insight], INSIGHT_KEY_FINDINGS)
    runner.check("kept insights numbered 1, 2", [1, 2], [i.number for i in kept])
    runner.finish()


if __name__ == "__main__":
    main()
