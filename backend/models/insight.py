"""Pydantic models for the insight generator: what the LLM writes (drafts) and what the report gets (insights)."""
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .llm_response import LLMResponse

# Kinds of finding our tools can make, plus a catch-all. They describe findings, never a particular dataset
InsightCategory = Literal[
    "data_quality", "relationships", "unusual_values", "over_time", "target_and_modelling", "other",
]
CATEGORY_LABELS: Dict[str, str] = {
    "data_quality": "Data quality",
    "relationships": "Relationships",
    "unusual_values": "Unusual values",
    "over_time": "Over time",
    "target_and_modelling": "Target and modelling",
    "other": "Other findings",
}
InsightSource = Literal["llm", "fallback"]
ScreeningStatus = Literal["done", "skipped", "not_run"]


class InsightAnswer(BaseModel):
    """The insight LLM's whole answer: a list of drafts, most important first.

    Each draft is checked on its own (see InsightDraft), so one bad insight can be fixed or dropped
    without losing the others. Extra keys are ignored, as for the planner.
    """

    insights: List[Dict[str, Any]] = Field(min_length=1)


class InsightDraft(BaseModel):
    """One insight as the LLM wrote it: tags ({C6.1}) instead of numbers, not yet checked against the facts."""

    model_config = ConfigDict(str_strip_whitespace=True)

    category: InsightCategory
    headline: str = Field(min_length=1)  # plain words for anyone
    detail: str = Field(min_length=1)  # the technical version, with the method names
    charts: List[str] = Field(default_factory=list)  # IDs from the chart list
    chart_request: Optional[List[str]] = None  # a new chart of two columns

    @field_validator("charts", mode="before")
    @classmethod
    def _charts_as_list(cls, value: Any) -> Any:
        # A single ID instead of a list is a harmless slip, not worth a retry
        return [value] if isinstance(value, str) else value


class Insight(BaseModel):
    """One checked insight, numbers filled in by Python. This is what the report shows."""

    number: int = Field(ge=1)  # 1 = most important
    category: InsightCategory
    headline: str
    detail: str
    # The same texts with tags instead of numbers ({C6.1}), so a reviewer can reword them without retyping a number
    tagged_headline: str = ""
    tagged_detail: str = ""
    fact_ids: List[str] = Field(min_length=1)  # the facts its numbers came from, for tracing
    charts: List[str] = Field(default_factory=list)
    chart_request: Optional[List[str]] = None
    key_finding: bool = False  # one of the first INSIGHT_KEY_FINDINGS

    @property
    def category_label(self) -> str:
        return CATEGORY_LABELS[self.category]


class FallbackFinding(BaseModel):
    """A tool's own finding line, shown when the AI-written insights are unavailable."""

    category: InsightCategory
    text: str
    fact_id: str


class ScreenFlag(BaseModel):
    """One insight the screener wants removed, and why (the reason goes to the logs, never the report)."""

    number: int = Field(ge=1)
    reason: str = ""


class ScreenerAnswer(BaseModel):
    """The screener's whole answer: the insights to remove. An empty list means every insight is fine."""

    flagged: List[ScreenFlag]


class InsightStats(BaseModel):
    """How the insight step went, for the metrics log."""

    drafts: int = 0  # insights the LLM wrote
    first_try_valid: int = 0  # passed every check on the first answer
    fixed_on_retry: int = 0
    dropped: int = 0  # still failing after the retry
    screened_out: int = 0  # flagged by the screening call
    screening: ScreeningStatus = "not_run"
    over_limit: int = 0  # past INSIGHT_MAX, cut
    other_category: int = 0  # how often "Other findings" was used (evidence for a new category)
    chart_links_dropped: int = 0  # chart IDs that weren't in the chart list
    chart_requests_built: int = 0
    chart_requests_dropped: int = 0


class InsightResult(BaseModel):
    """Everything the insight step produced: the insights, or the fallback findings, and how it went."""

    source: InsightSource
    fallback_reason: Optional[str] = None
    insights: List[Insight] = Field(default_factory=list)
    fallback_findings: List[FallbackFinding] = Field(default_factory=list)
    new_charts: List[Dict[str, Any]] = Field(default_factory=list)  # charts built for chart requests
    llm_calls: List[LLMResponse] = Field(default_factory=list)
    stats: InsightStats = Field(default_factory=InsightStats)

    @model_validator(mode="after")
    def _reason_matches_source(self) -> "InsightResult":
        if (self.source == "fallback") != (self.fallback_reason is not None):
            raise ValueError("fallback_reason must be set exactly when source is 'fallback'")
        return self
