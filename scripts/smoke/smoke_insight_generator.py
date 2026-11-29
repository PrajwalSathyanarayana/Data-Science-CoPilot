"""Smoke test for backend/agents/insight_generator.py on tests/sample_data/shop_orders.csv.

Offline by default: the real tools run, and Claude's answers are scripted. With --live, real (paid) calls
are made instead (one insight call and one screening call, about $0.10) and the insights are printed. Run from
the project root:
    python -m scripts.smoke.smoke_insight_generator
    python -m scripts.smoke.smoke_insight_generator --live
"""
import argparse
import logging

from backend.agents.insight_generator import build_insight_context, generate_insights
from backend.agents.orchestrator import run_analysis
from backend.models import CATEGORY_LABELS
from backend.utils.file_handler import load_file
from scripts.smoke.common import SmokeRunner
from tests.llm_fakes import ScriptedClient, answer, make_response


def offline_shop_run():
    with open("tests/sample_data/shop_orders.csv", "rb") as handle:
        loaded = load_file(handle.read(), "shop_orders.csv")
    # The planner is declined, so the run uses the Python fallback plan; the tools are real
    run = run_analysis(loaded, client=ScriptedClient([make_response("", stop_reason="refusal")] * 3))
    return run, loaded.df


def offline_checks() -> None:
    runner = SmokeRunner("insight_generator (offline, scripted answers)")
    run, df = offline_shop_run()
    columns = [str(c) for c in df.columns]
    message, sheet = build_insight_context(run, columns)

    def fact(words: str) -> str:
        return next(fact_id for fact_id, line in sheet.lines.items() if words in line)

    delivery, region, loyalty = fact("delivery_days & rating"), fact("region & order_value:"), fact("loyalty_points: 280")

    runner.section("The prompt")
    runner.check("wrapped in one data block", (1, 1), (message.count("<insight_context>"), message.count("</insight_context>")))
    runner.check("facts from 4 tools + 3 flags", 56, len(sheet.lines))

    runner.section("A first answer with one bad insight, then its fix")
    first = [
        {"category": "relationships", "headline": "Orders that take longer to arrive get lower ratings.",
         "detail": f"delivery_days & rating: Pearson {{{delivery}.1}}.", "charts": ["rel_7"]},
        {"category": "data_quality", "headline": "93% of orders have no loyalty points", "detail": "Mostly empty."},
        {"category": "relationships", "headline": f"North orders average {{{region}.2}}, South orders {{{region}.3}}.",
         "detail": f"region & order_value: eta {{{region}.1}}.", "chart_request": ["customer_segment", "rating"]},
    ]
    fix = {"number": 2, "category": "data_quality", "headline": f"Loyalty points are missing for {{{loyalty}.2}} of orders.",
           "detail": f"loyalty_points: {{{loyalty}.1}} missing values."}
    client = ScriptedClient([answer(insights=first), answer(insights=[fix]), answer(flagged=[])])
    result = generate_insights(run, df, client=client)
    runner.check("source", "llm", result.source)
    runner.check("calls (first answer, one fix, screening)", ["insight_generator", "insight_generator", "screener"],
                 [c.agent for c in result.llm_calls])
    runner.check("retry sends back only insight 2", (True, False), ("Insight 2:" in client.user_message(1), "Insight 1:" in client.user_message(1)))
    runner.check("headlines with real numbers", [
        "Orders that take longer to arrive get lower ratings.",
        "Loyalty points are missing for 93.3% of orders.",
        "North orders average 116.8, South orders 37.22.",
    ], [i.headline for i in result.insights])
    runner.check("detail keeps the minus sign", "delivery_days & rating: Pearson -0.72.", result.insights[0].detail)
    runner.check("stats: first try / fixed / dropped", (2, 1, 0),
                 (result.stats.first_try_valid, result.stats.fixed_on_retry, result.stats.dropped))
    runner.check("requested chart built and linked", (["req_1"], ["req_1"]),
                 ([c["id"] for c in result.new_charts], result.insights[2].charts))

    runner.section("Screening removes a flagged insight")
    screened = generate_insights(run, df, client=ScriptedClient([
        answer(insights=[first[0], {k: v for k, v in fix.items() if k != "number"}, first[2]]),
        answer(flagged=[{"number": 2, "reason": "advert"}]),
    ]))
    runner.check("kept and renumbered", [1, 2], [i.number for i in screened.insights])
    runner.check("stats: screening / screened out", ("done", 1), (screened.stats.screening, screened.stats.screened_out))
    unscreened = generate_insights(run, df, client=ScriptedClient([answer(insights=first[:1]), make_response("", stop_reason="refusal")]))
    runner.check("screener declines: insights kept", ("llm", 1, "skipped"),
                 (unscreened.source, len(unscreened.insights), unscreened.stats.screening))

    runner.section("Fallback when Claude declines")
    fallback = generate_insights(run, df, client=ScriptedClient([make_response("", stop_reason="refusal")]))
    runner.check("source and reason", ("fallback", "the AI insight writer declined the request"), (fallback.source, fallback.fallback_reason))
    categories = {f.category for f in fallback.fallback_findings}
    runner.check("findings in 4 categories", {"data_quality", "relationships", "unusual_values", "over_time"}, categories)
    runner.check("first finding", "loyalty_points: 280 missing (93.3%)",
                 next(f.text for f in fallback.fallback_findings if f.text.startswith("loyalty_points")))
    runner.finish()


def live_run() -> None:
    """One real insight call on shop_orders.csv. Prints what came back and what it cost in tokens."""
    run, df = offline_shop_run()
    result = generate_insights(run, df)
    print(f"\nsource: {result.source} {result.fallback_reason or ''}")
    for call in result.llm_calls:
        print(f"call: {call.agent} {call.model} in={call.input_tokens} out={call.output_tokens} {call.latency_ms} ms")
    print(f"stats: {result.stats.model_dump()}")
    for insight in result.insights:
        key = " [KEY]" if insight.key_finding else ""
        print(f"\n{insight.number}. [{CATEGORY_LABELS[insight.category]}]{key} {insight.headline}")
        print(f"   Details: {insight.detail}")
        print(f"   Facts: {', '.join(insight.fact_ids)}  Charts: {', '.join(insight.charts) or '-'}")
    for finding in result.fallback_findings:
        print(f"- [{CATEGORY_LABELS[finding.category]}] {finding.text}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="make one real (paid) insight call")
    args = parser.parse_args()
    if args.live:
        logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
        # The planner is scripted to decline in this script (so only the agent under test is paid for); its
        # fallback warning is expected and would only look like a real refusal
        logging.getLogger("backend.agents.planner").setLevel(logging.ERROR)
        live_run()
    else:
        logging.disable(logging.CRITICAL)
        offline_checks()


if __name__ == "__main__":
    main()
