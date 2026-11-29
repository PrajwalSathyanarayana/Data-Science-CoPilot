"""Smoke test for backend/agents/critic.py on tests/sample_data/shop_orders.csv.

Six insights are given to the critic: two good ones and four with a planted wording problem (a misread link, a
cause claim, a confusing "normal range -4 to 12", and filler). Offline by default: the critic's answers are
scripted. With --live, the real critic (Haiku) reviews them instead, about $0.002, and what it caught is
printed. Run from the project root:
    python -m scripts.smoke.smoke_critic
    python -m scripts.smoke.smoke_critic --live
"""
import argparse
import logging

from backend.agents.critic import critique_insights
from backend.agents.insight_checks import check_draft, to_insight
from backend.agents.insight_generator import build_insight_context
from backend.config import INSIGHT_KEY_FINDINGS
from scripts.smoke.common import SmokeRunner
from scripts.smoke.smoke_insight_generator import offline_shop_run
from tests.llm_fakes import ScriptedClient, answer

PLANTED = {1: "misreads_fact", 3: "claims_cause", 4: "unclear", 5: "filler"}


def shop_insights():
    """The shop file's offline run and six checked insights (numbers filled in by Python)."""
    run, df = offline_shop_run()
    columns = [str(c) for c in df.columns]
    _, sheet = build_insight_context(run, columns)

    def fact(words: str) -> str:
        return next(fact_id for fact_id, line in sheet.lines.items() if words in line)

    delivery, region, basket = fact("delivery_days & rating"), fact("region & order_value:"), fact("basket_items: 1 high")
    segment, loyalty = fact("customer_segment & payment"), fact("loyalty_points: 280")
    drafts = [
        ("relationships", "Slower deliveries go with better ratings.", f"delivery_days & rating: Pearson {{{delivery}.1}}."),
        ("relationships", f"North orders average {{{region}.2}}, South orders {{{region}.3}}.",
         f"region & order_value: eta {{{region}.1}}."),
        ("relationships", "Slow deliveries cause customers to give low ratings.",
         f"delivery_days & rating: Spearman {{{delivery}.2}}."),
        ("unusual_values", "One basket is far bigger than all the others.",
         f"basket_items: normal range {{{basket}.3}} to {{{basket}.4}}, highest {{{basket}.6}}."),
        ("relationships", "Customer segment and payment method are related.",
         f"customer_segment & payment_method: Cramer's V {{{segment}.1}}."),
        ("data_quality", f"Loyalty points are missing for {{{loyalty}.2}} of orders.",
         f"loyalty_points: {{{loyalty}.1}} missing values."),
    ]
    insights = [
        to_insight(check_draft({"category": c, "headline": h, "detail": d, "charts": []}, sheet, columns, set()), n, INSIGHT_KEY_FINDINGS)
        for n, (c, h, d) in enumerate(drafts, start=1)
    ]
    return run, df, insights, fact


def offline_checks() -> None:
    runner = SmokeRunner("critic (offline, scripted reviews)")
    run, df, insights, fact = shop_insights()
    delivery, basket = fact("delivery_days & rating"), fact("basket_items: 1 high")
    round_one = answer(reviews=[
        {"number": 1, "problem": "misreads_fact", "reason": "the link is negative",
         "headline": "Slower deliveries go with lower ratings."},
        # As in the first live run: the cause claim is reworded into the same sentence as insight 1
        {"number": 3, "problem": "claims_cause", "reason": "the facts show a link, not a cause",
         "headline": "Slower deliveries go with lower ratings.",
         "detail": f"delivery_days & rating: Spearman {{{delivery}.2}}; a link, not proof of cause."},
        {"number": 4, "problem": "unclear", "reason": "a negative range for a count",
         "detail": f"basket_items: most baskets hold up to {{{basket}.4}} items; one holds {{{basket}.6}}."},
        {"number": 5, "problem": "filler", "reason": "nothing to act on"},
    ])
    client = ScriptedClient([round_one, answer(reviews=[])])
    result = critique_insights(run, df, insights, client=client)

    runner.section("Round 1 fixes three, removes the filler; round 2 re-reads the three; the repeat goes")
    runner.check("calls", 2, len(result.llm_calls))
    runner.check("round 2 reads only the reworded ones", (True, False),
                 ("Insight 4 (" in client.user_message(1), "Insight 2 (" in client.user_message(1)))
    runner.check("headlines after review", [
        "Slower deliveries go with lower ratings.",
        "North orders average 116.8, South orders 37.22.",
        "One basket is far bigger than all the others.",
        "Loyalty points are missing for 93.3% of orders.",
    ], [i.headline for i in result.insights])
    runner.check("count detail no longer shows -4", "basket_items: most baskets hold up to 12 items; one holds 200.",
                 result.insights[2].detail)
    runner.check("stats: reworded / removed / repeats / still unclear", (2, 2, 1, 0),
                 (result.stats.reworded, result.stats.removed, result.stats.repeats_removed, result.stats.kept_unclear))
    runner.check("no note", False, result.show_note)
    runner.finish()


def live_run() -> None:
    """The real critic on the six insights. Prints what it changed and whether it caught the planted problems."""
    run, df, insights, _ = shop_insights()
    print("Insights given to the critic (planted problems marked):")
    for i in insights:
        print(f"  {i.number}. {i.headline}   [{PLANTED.get(i.number, 'good')}]")
        print(f"     {i.detail}")
    result = critique_insights(run, df, insights)
    print(f"\nstatus: {result.status}   note: {result.show_note}")
    for call in result.llm_calls:
        print(f"call: {call.agent} {call.model} in={call.input_tokens} out={call.output_tokens} {call.latency_ms} ms")
    print(f"stats: {result.stats.model_dump()}")
    print("\nChanges:")
    for c in result.changes:
        print(f"  round {c.round}, insight {c.number}: {c.problem} -> {c.outcome} ({c.reason})")
        if c.after_headline is not None:
            print(f"     before: {c.before_headline} | {c.before_detail}")
            print(f"     after:  {c.after_headline} | {c.after_detail}")
        if c.rewrite_errors:
            print(f"     rewrite refused: {c.rewrite_errors}")
    caught = {c.number for c in result.changes if c.round == 1}
    print("\nPlanted problems caught in round 1:")
    for number, problem in PLANTED.items():
        print(f"  {'PASS' if number in caught else 'MISS'} insight {number} ({problem})")
    print(f"  good insights left alone: {'PASS' if not caught & {2, 6} else 'FLAGGED ' + str(sorted(caught & {2, 6}))}")
    print("\nFinal insights:")
    for i in result.insights:
        print(f"  {i.number}. {i.headline}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="make the real (paid) critic calls")
    args = parser.parse_args()
    if args.live:
        logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
        # The planner is scripted to decline in this script (so only the agent under test is paid for); its
        # fallback warning is expected and would only look like a real refusal
        logging.getLogger("backend.agents.planner").setLevel(logging.ERROR)
        live_run()
    else:
        logging.disable(logging.CRITICAL)
        offline_checks()


if __name__ == "__main__":
    main()
