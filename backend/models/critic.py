"""Pydantic models for the critic: what the review LLM returns, and what each review changed."""
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from .insight import Insight
from .llm_response import LLMResponse

# What can be wrong with an insight's wording. The numbers themselves are never the problem: Python wrote them
CriticProblem = Literal["misreads_fact", "claims_cause", "unclear", "filler"]
# What happened to a flagged insight in the end
CriticOutcome = Literal["reworded", "removed", "kept_unclear"]
CriticStatus = Literal["done", "skipped", "not_run"]


class CriticAnswer(BaseModel):
    """The critic's whole answer: one review per insight it has something to say about.

    An insight left out is fine. Each review is checked on its own (see CriticReview), so one malformed
    review never throws away the others.
    """

    reviews: List[Dict[str, Any]] = Field(default_factory=list)


class CriticReview(BaseModel):
    """One review. No problem means the insight is fine as it is.

    A rewrite uses tags like {C6.1} instead of numbers, exactly like the insight writer, and goes through the same
    checks. A missing headline or detail in the rewrite means that part stays as it was.
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    number: int = Field(ge=1)
    problem: Optional[CriticProblem] = None
    reason: str = ""
    headline: Optional[str] = None
    detail: Optional[str] = None


class CriticChange(BaseModel):
    """What one review round did to one insight. Saved for the metrics and for checking the critic; never shown."""

    number: int  # the insight's number when the critic saw it
    round: int = Field(ge=1)
    problem: CriticProblem
    reason: str = ""
    outcome: CriticOutcome
    before_headline: str
    before_detail: str
    after_headline: Optional[str] = None  # None when the insight was removed or kept as it was
    after_detail: Optional[str] = None
    rewrite_errors: List[str] = Field(default_factory=list)  # why a rewrite was refused, when it was


class CriticStats(BaseModel):
    """How the review went, for the metrics log."""

    reviewed: int = 0  # insights the critic read in round 1
    flagged_round_1: int = 0
    flagged_round_2: int = 0
    reworded: int = 0
    removed: int = 0
    kept_unclear: int = 0
    repeats_removed: int = 0  # kept insights whose headline ended up the same as an earlier one's (counted in removed)
    screened_out: int = 0  # reworded insights the screener then removed
    rewrites_refused: int = 0  # rewrites that failed the same checks as the insight writer's drafts
    reviews_unusable: int = 0  # reviews that weren't the right shape or named no shown insight


class CriticResult(BaseModel):
    """The insights after review (renumbered), what changed, and whether the report needs the note."""

    status: CriticStatus = "not_run"
    # The reviewed insights. Not saved with the result: the run's insight list is replaced by them, so storing
    # them here too would keep two copies in analysis.json
    insights: List[Insight] = Field(default_factory=list, exclude=True)
    from_numbers: List[int] = Field(default_factory=list)  # for each reviewed insight, its number before the review
    show_note: bool = False  # "Some of these findings may need a closer look"
    changes: List[CriticChange] = Field(default_factory=list)
    llm_calls: List[LLMResponse] = Field(default_factory=list)
    stats: CriticStats = Field(default_factory=CriticStats)
