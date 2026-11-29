"""Smoke test for backend/agents/hypothesis.py on tests/sample_data/shop_orders.csv (target: returned).

Offline by default: the real tools run and the answers are scripted. With --live, one real (paid) suggestion call
is made instead, about $0.05, and both sections are printed. Run from the project root:
    python -m scripts.smoke.smoke_hypothesis
    python -m scripts.smoke.smoke_hypothesis --live
"""
import argparse
import logging

from backend.agents.hypothesis import build_suggestion_context, generate_suggestions
from backend.agents.model_choices import available_models
from backend.agents.model_readiness import assess_readiness
from backend.agents.orchestrator import run_analysis
from backend.utils.file_handler import load_file
from scripts.smoke.common import SmokeRunner
from tests.llm_fakes import ScriptedClient, answer, make_response


def shop_run(target="returned"):
    with open("tests/sample_data/shop_orders.csv", "rb") as handle:
        loaded = load_file(handle.read(), "shop_orders.csv")
    planner = [answer(rationale="Returns matter most.")] if target else [make_response("", stop_reason="refusal")]
    return run_analysis(loaded, target_column=target, client=ScriptedClient(planner)), loaded.df


def offline_checks() -> None:
    runner = SmokeRunner("hypothesis (offline, scripted answers)")
    run, df = shop_run()
    readiness, facts = assess_readiness(run, df)

    runner.section("Readiness, measured by Python")
    runner.check("level", ("ready", False), (readiness.level, readiness.blocked_by_python))
    runner.check("column that copies the target", ["refund_issued"], facts.payload["leaking_columns"])
    runner.check("class sizes", {"no": 216, "yes": 84}, facts.payload["class_rows"])

    columns = [str(c) for c in df.columns]
    _, sheet = build_suggestion_context(run, columns, readiness, facts, "classifier", available_models("classifier"), 3, 3)
    yes = next(f for f, line in sheet.lines.items() if "returned = 'yes'" in line)
    first = answer(
        hypotheses=[{"statement": "Orders that take longer to arrive are returned more often.",
                     "how_to_check": "Compare the return share above and below the delivery_days median."}],
        models=[{"model": "LogisticRegression", "why": f"A clear baseline with class weights; only {{{yes}.1}} returns."},
                {"model": "XGBoostClassifier", "why": "Popular."}],
        readiness="cautions", cautions=[f"Only {{{yes}.1}} orders were returned: use stratified cross-validation."],
    )
    fix = answer(models=[{"number": 2, "model": "HistGradientBoostingClassifier", "why": "Handles overlapping columns."}])
    client = ScriptedClient([first, fix])
    result = generate_suggestions(run, df, 3, 3, client=client)

    runner.section("A model not in scikit-learn is sent back and fixed")
    runner.check("calls", 2, len(result.llm_calls))
    runner.check("models", ["LogisticRegression", "HistGradientBoostingClassifier"], [m.class_name for m in result.models])
    runner.check("number filled in by Python", "A clear baseline with class weights; only 84 returns.", result.models[0].why)
    runner.check("display name", "Hist gradient boosting", result.models[1].display_name)
    runner.check("caution", "Only 84 orders were returned: use stratified cross-validation.", result.readiness.cautions[0])

    runner.section("Python's basics when the AI declines")
    basics = generate_suggestions(run, df, 3, 3, client=ScriptedClient([make_response("", stop_reason="refusal")]))
    runner.check("first idea links to the target", "delivery_days and returned are linked: delivery_days is higher when returned is 'yes'.",
                 basics.hypotheses[0].statement)
    runner.check("baseline model", ["LogisticRegression"], [m.class_name for m in basics.models])

    runner.section("No target: ways to find groups")
    loose, loose_df = shop_run(target=None)
    groups = generate_suggestions(loose, loose_df, 3, 3, client=ScriptedClient([make_response("", stop_reason="refusal")]))
    runner.check("section and hint", ("groups", True), (groups.section, groups.choose_target_hint))
    runner.check("baseline", ["KMeans"], [m.class_name for m in groups.models])
    runner.finish()


def live_run() -> None:
    run, df = shop_run()
    result = generate_suggestions(run, df, 3, 3)
    for call in result.llm_calls:
        print(f"call: {call.agent} {call.model} in={call.input_tokens} out={call.output_tokens} {call.latency_ms} ms")
    print(f"sources: hypotheses {result.hypotheses_source}, models {result.models_source} {result.fallback_reason or ''}")
    print(f"stats: {result.stats.model_dump()}")
    print("\nWhat to test next")
    for h in result.hypotheses:
        print(f"  {h.number}. {h.statement}\n     Check: {h.how_to_check}")
    print(f"\nModels to try (readiness: {result.readiness.level})")
    for line in result.readiness.reasons + result.readiness.cautions:
        print(f"  ! {line}")
    for m in result.models:
        print(f"  {m.number}. {m.display_name} ({m.class_name}): {m.why}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="make one real (paid) suggestion call")
    args = parser.parse_args()
    if args.live:
        logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
        live_run()
    else:
        logging.disable(logging.CRITICAL)
        offline_checks()


if __name__ == "__main__":
    main()
