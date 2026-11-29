"""Tests for backend/models/critic.py and backend/agents/critic_checks.py — one review, one insight."""
from backend.agents.critic_checks import NO_REWRITE, decide, needs_note, read_reviews, remove_repeats, renumber
from backend.agents.insight_checks import check_draft, to_insight
from backend.agents.insight_context import build_fact_sheet
from backend.models import CriticAnswer, CriticReview, ToolResult

COLUMNS = ["delivery_days", "rating", "region", "order_value", "loyalty_points"]
CHART_IDS = {"rel_4", "rel_7"}
SHEET = build_fact_sheet([
    ToolResult(tool_name="correlation_analyzer", success=True, payload={}, summary="\n".join([
        "Relationships: measured 14 of 18 columns",
        "- delivery_days & rating: Pearson -0.72, Spearman -0.72; as one rises, the other falls",
        "- region & order_value: 0.85 (eta); average order_value highest for 'north' (116.8), lowest for 'south' (37.22)",
    ])),
    ToolResult(tool_name="missing_value_analyzer", success=True, payload={}, summary="- loyalty_points: 280 missing (93.3%)"),
], COLUMNS, 40000)


def insight(number=1, **overrides):
    """A checked insight, as the insight writer would hand it over."""
    draft = {
        "category": "relationships",
        "headline": "Orders that take longer to arrive get higher ratings.",  # misreads the fact (-0.72)
        "detail": "delivery_days & rating: Pearson {C2.1}, Spearman {C2.2}.",
        "charts": ["rel_7"],
    }
    draft.update(overrides)
    return to_insight(check_draft(draft, SHEET, COLUMNS, CHART_IDS), number=number, key_findings=3)


def review(**fields):
    return CriticReview(**{"number": 1, **fields})


def run(item, rev, round_number=1):
    return decide(item, rev, round_number, SHEET, COLUMNS, CHART_IDS)


# ---------------------------------------------------------------------------
# Tagged texts kept for the critic
# ---------------------------------------------------------------------------

def test_insights_keep_their_tagged_texts():
    item = insight()
    assert item.detail == "delivery_days & rating: Pearson -0.72, Spearman -0.72."
    assert item.tagged_detail == "delivery_days & rating: Pearson {C2.1}, Spearman {C2.2}."
    assert item.tagged_headline == item.headline  # no tags in this headline


# ---------------------------------------------------------------------------
# Reading the reviews
# ---------------------------------------------------------------------------

def test_reviews_are_read_one_by_one():
    answer = CriticAnswer(reviews=[
        {"number": 1, "problem": "unclear", "headline": "Clearer."},
        {"number": 2, "problem": "boring"},  # not a problem kind
        {"number": 9, "problem": "filler"},  # not a shown insight
        {"number": 1, "problem": "filler"},  # a second review of insight 1
        {"problem": "filler"},  # no number
    ])
    reviews, unusable = read_reviews(answer, shown={1, 2, 3})
    assert list(reviews) == [1] and reviews[1].problem == "unclear"
    assert unusable == 4


def test_an_empty_answer_means_every_insight_is_fine():
    assert read_reviews(CriticAnswer(), shown={1, 2}) == ({}, 0)


# ---------------------------------------------------------------------------
# Deciding
# ---------------------------------------------------------------------------

def test_no_review_or_no_problem_keeps_the_insight():
    item = insight()
    assert run(item, None).insight is item and run(item, None).change is None
    assert run(item, review(problem=None, reason="fine")).insight is item


def test_a_misread_fact_with_a_good_rewrite_is_reworded_with_real_numbers():
    item = insight(number=1)
    decision = run(item, review(problem="misreads_fact", reason="Pearson is negative",
                                headline="Orders that take longer to arrive get lower ratings."))
    new = decision.insight
    assert new.headline == "Orders that take longer to arrive get lower ratings."
    assert new.detail == item.detail  # the detail wasn't rewritten, so its tagged text was used again
    assert (new.number, new.key_finding, new.charts) == (1, True, ["rel_7"])
    change = decision.change
    assert (change.outcome, change.round, change.problem) == ("reworded", 1, "misreads_fact")
    assert change.before_headline.endswith("higher ratings.") and change.after_headline.endswith("lower ratings.")


def test_a_rewrite_may_use_other_facts():
    decision = run(insight(), review(problem="unclear", headline="Ratings fall as delivery slows.",
                                     detail="delivery_days & rating: Spearman {C2.2}; loyalty_points missing {M1.2}."))
    assert decision.insight.detail == "delivery_days & rating: Spearman -0.72; loyalty_points missing 93.3%."
    assert decision.insight.fact_ids == ["C2", "M1"]


def test_filler_is_removed_without_a_rewrite():
    decision = run(insight(), review(problem="filler", reason="adds nothing"))
    assert decision.insight is None and decision.change.outcome == "removed"


def test_a_rewrite_with_its_own_numbers_is_refused():
    decision = run(insight(), review(problem="misreads_fact", headline="Ratings fall by 0.72 per day."))
    assert decision.insight is None  # still wrong, so it goes
    assert decision.change.outcome == "removed" and decision.rewrite_refused
    assert any("number" in e for e in decision.change.rewrite_errors)


def test_a_cause_claim_without_a_rewrite_is_removed():
    decision = run(insight(), review(problem="claims_cause", reason="says slow delivery causes bad ratings"))
    assert decision.insight is None
    assert decision.change.rewrite_errors == [NO_REWRITE] and not decision.rewrite_refused


def test_an_unclear_insight_whose_rewrite_fails_is_kept_as_it_was():
    item = insight()
    decision = run(item, review(problem="unclear", headline="Pearson says ratings fall."))  # method name in headline
    assert decision.insight is item and decision.still_unclear and decision.rewrite_refused
    assert decision.change.outcome == "kept_unclear"


def test_a_rewrite_cannot_add_a_link():
    decision = run(insight(), review(problem="unclear", headline="Ratings fall; see cheap-reviews.example for more."))
    assert decision.change.outcome == "kept_unclear"


def test_round_two_is_recorded_as_round_two():
    decision = run(insight(), review(problem="unclear", headline="Slower deliveries go with lower ratings."), round_number=2)
    assert decision.change.round == 2


# ---------------------------------------------------------------------------
# The note and renumbering
# ---------------------------------------------------------------------------

def test_the_note_needs_several_unclear_insights_making_up_most_of_the_report():
    assert not needs_note(still_unclear=1, shown=1)  # one finding never judges a report
    assert not needs_note(still_unclear=0, shown=0)
    assert needs_note(still_unclear=2, shown=3)
    assert not needs_note(still_unclear=2, shown=4)  # exactly half is not more than half
    assert needs_note(still_unclear=5, shown=8)


def test_repeated_headlines_keep_the_first_insight():
    kept, removed = remove_repeats([
        insight(number=1, headline="Slower deliveries go with lower ratings."),
        insight(number=2, headline="North orders spend more."),
        insight(number=3, headline="slower deliveries  go with lower ratings"),  # case, spaces, no full stop
    ], round_number=2)
    assert [i.number for i in kept] == [1, 2]
    (change,) = removed
    assert (change.number, change.outcome, change.problem, change.reason, change.round) == (
        3, "removed", "filler", "repeats insight 1", 2)


def test_different_headlines_are_all_kept():
    kept, removed = remove_repeats([insight(number=1), insight(number=2, headline="North orders spend more.")], 1)
    assert len(kept) == 2 and removed == []


def test_kept_insights_are_renumbered_and_key_findings_marked_again():
    kept = [insight(number=2), insight(number=4), insight(number=5), insight(number=7)]
    renumbered = renumber(kept, key_findings=3)
    assert [i.number for i in renumbered] == [1, 2, 3, 4]
    assert [i.key_finding for i in renumbered] == [True, True, True, False]
