"""Checks for the critic's reviews: reading each review on its own, re-checking a rewrite exactly like a new
insight, and deciding what happens to the insight (kept, reworded, or removed).

The critic only judges wording. A rewrite uses the same tags as the insight writer, so Python fills in and checks
every number again; a rewrite that fails is never shown. What happens to a problem the critic couldn't fix
depends on the kind: a sentence that misreads its fact or claims a cause is wrong, so it goes; one that is only
unclear is still true, so it stays.
"""
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Set, Tuple

from pydantic import ValidationError

from ..config import CRITIC_NOTE_MIN_SHARE, CRITIC_NOTE_MIN_UNCLEAR
from ..models import CriticAnswer, CriticChange, CriticReview, Insight
from ..models.analysis_plan import cut_text
from .insight_checks import DraftCheck, check_draft
from .insight_context import FactSheet

REASON_MAX_CHARS = 200  # kept for the logs and metrics only
REWRITE_ERRORS_KEPT = 3
# Problems that make the sentence wrong: if the rewrite can't fix them, the insight is removed
WRONG_PROBLEMS = {"misreads_fact", "claims_cause"}
NO_REWRITE = "no rewrite was given"


@dataclass
class Decision:
    """What one review does to one insight."""

    insight: Optional[Insight]  # None = removed
    change: Optional[CriticChange]  # None = the review found nothing wrong
    still_unclear: bool = False  # kept, though the critic found it unclear and couldn't reword it
    rewrite_refused: bool = False  # a rewrite was given and failed the checks


def read_reviews(answer: CriticAnswer, shown: Set[int]) -> Tuple[Dict[int, CriticReview], int]:
    """The usable reviews by insight number, and how many were unusable.

    A review is unusable when it isn't the right shape or names an insight that isn't shown. When the critic
    reviews the same insight twice, the first review counts.
    """
    reviews: Dict[int, CriticReview] = {}
    unusable = 0
    for raw in answer.reviews:
        try:
            review = CriticReview.model_validate(raw)
        except ValidationError:
            unusable += 1
            continue
        if review.number not in shown or review.number in reviews:
            unusable += 1
            continue
        reviews[review.number] = review
    return reviews, unusable


def check_rewrite(
    insight: Insight, review: CriticReview, sheet: FactSheet, columns: Sequence[str], chart_ids: Set[str],
) -> DraftCheck:
    """Check the critic's rewrite like a fresh draft. A part left out keeps the insight's own tagged text."""
    if not review.headline and not review.detail:
        return DraftCheck(errors=[NO_REWRITE])
    raw = {
        "category": insight.category,
        "headline": review.headline or insight.tagged_headline,
        "detail": review.detail or insight.tagged_detail,
        "charts": list(insight.charts),
    }
    return check_draft(raw, sheet, columns, chart_ids)


def _reworded(insight: Insight, check: DraftCheck) -> Insight:
    """The insight with the checked rewrite. Its number, category, charts and Key finding mark stay."""
    return insight.model_copy(update={
        "headline": check.headline,
        "detail": check.detail,
        "tagged_headline": check.tagged_headline,
        "tagged_detail": check.tagged_detail,
        "fact_ids": check.fact_ids,
    })


def decide(
    insight: Insight,
    review: Optional[CriticReview],
    round_number: int,
    sheet: FactSheet,
    columns: Sequence[str],
    chart_ids: Set[str],
) -> Decision:
    """Apply one review to one insight.

    - No review, or no problem: kept as it is.
    - Filler: removed (a rewrite can't make an empty finding useful).
    - Any other problem with a rewrite that passes the checks: reworded.
    - Misreads its fact or claims a cause, and the rewrite failed or was missing: removed, since it is wrong.
    - Unclear, and the rewrite failed or was missing: kept, since it is still true.
    """
    if review is None or review.problem is None:
        return Decision(insight=insight, change=None)

    before = {
        "number": insight.number,
        "round": round_number,
        "problem": review.problem,
        "reason": cut_text(review.reason, REASON_MAX_CHARS),
        "before_headline": insight.headline,
        "before_detail": insight.detail,
    }
    if review.problem == "filler":
        return Decision(insight=None, change=CriticChange(**before, outcome="removed"))

    check = check_rewrite(insight, review, sheet, columns, chart_ids)
    if check.passed:
        new = _reworded(insight, check)
        return Decision(
            insight=new,
            change=CriticChange(**before, outcome="reworded", after_headline=new.headline, after_detail=new.detail),
        )

    refused = check.errors != [NO_REWRITE]
    errors = check.errors[:REWRITE_ERRORS_KEPT]
    if review.problem in WRONG_PROBLEMS:
        return Decision(insight=None, change=CriticChange(**before, outcome="removed", rewrite_errors=errors),
                        rewrite_refused=refused)
    return Decision(insight=insight, change=CriticChange(**before, outcome="kept_unclear", rewrite_errors=errors),
                    still_unclear=True, rewrite_refused=refused)


def _same_words(headline: str) -> str:
    """A headline reduced for comparison: lower case, single spaces, no full stop or other mark at the end."""
    return re.sub(r"\s+", " ", headline).strip().rstrip(".!?;:").strip().lower()


def remove_repeats(insights: Sequence[Insight], round_number: int) -> Tuple[List[Insight], List[CriticChange]]:
    """Drop insights whose headline says the same as an earlier one, keeping the earlier (more important) one.

    Two insights about one finding can be reworded into the same sentence, so this runs after the review.
    """
    kept: List[Insight] = []
    first_with: Dict[str, int] = {}
    removed: List[CriticChange] = []
    for insight in insights:
        words = _same_words(insight.headline)
        if words in first_with:
            removed.append(CriticChange(
                number=insight.number, round=round_number, problem="filler", outcome="removed",
                reason=f"repeats insight {first_with[words]}",
                before_headline=insight.headline, before_detail=insight.detail,
            ))
            continue
        first_with[words] = insight.number
        kept.append(insight)
    return kept, removed


def needs_note(still_unclear: int, shown: int) -> bool:
    """Whether the report gets "Some of these findings may need a closer look".

    Only insights still unclear after both rounds count (fixed ones are no concern), and there must be at least a
    few of them, so a report with one or two findings is never judged on a single sentence.
    """
    return still_unclear >= CRITIC_NOTE_MIN_UNCLEAR and still_unclear > shown * CRITIC_NOTE_MIN_SHARE


def renumber(insights: Sequence[Insight], key_findings: int) -> List[Insight]:
    """Number the kept insights 1, 2, 3... in their order, and mark the first ones as Key findings again."""
    return [
        insight.model_copy(update={"number": n, "key_finding": n <= key_findings})
        for n, insight in enumerate(insights, start=1)
    ]
