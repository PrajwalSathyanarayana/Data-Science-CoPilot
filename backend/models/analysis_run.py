"""Pydantic model — AnalysisRun: everything the orchestrator produced for one upload, before the report is built."""
from typing import Dict, List, Optional

from pydantic import BaseModel, Field, model_validator

from .analysis_plan import AnalysisPlan
from .critic import CriticResult
from .hypothesis import HypothesisResult
from .insight import InsightResult
from .llm_response import LLMResponse
from .tool_result import ToolResult


class PdfStatus(BaseModel):
    """How making report.pdf went. A failed PDF never fails the report: it just isn't offered for download."""

    ok: bool
    pages: int = 0
    charts_placed: int = 0
    charts_failed: List[str] = Field(default_factory=list)  # charts shown as "see the online report" instead
    error: Optional[str] = None


class AnalysisRun(BaseModel):
    """The plan, every tool result (failed ones included) and how the run went.

    The ranked flags live in `plan.flags`. The agents add their output after the tools (insights now;
    critic and hypotheses later); the final report is built from this.
    """

    plan: AnalysisPlan
    # Most important first (TOOL_PRIORITY); a failed or timed-out tool is kept with its error
    tool_results: List[ToolResult] = Field(default_factory=list)
    llm_calls: List[LLMResponse] = Field(default_factory=list)
    loading_notes: List[str] = Field(default_factory=list)  # what the loader and the planner's unit names changed
    unit_notes: List[str] = Field(default_factory=list)  # unit names that passed the checks but couldn't be applied
    # Set when a safety limit (steps or memory) stopped the run before every tool ran
    finished_early: bool = False
    finish_reason: Optional[str] = None
    # Wall time per step in milliseconds, plus one entry per tool (for the speed metrics)
    step_timings_ms: Dict[str, int] = Field(default_factory=dict)
    # The insight step's result: checked insights, or the tools' own lines if the AI step failed. None = not run
    insights: Optional[InsightResult] = None
    # How the review of those insights went (the reviewed insights replace insights.insights). None = not run
    critic: Optional[CriticResult] = None
    # "What to test next" and "Models to try" (or "Ways to find groups"). None = not run
    suggestions: Optional[HypothesisResult] = None
    pdf: Optional[PdfStatus] = None  # None = not made yet

    @model_validator(mode="after")
    def _reason_matches_flag(self) -> "AnalysisRun":
        if self.finished_early != (self.finish_reason is not None):
            raise ValueError("finish_reason must be set exactly when finished_early is True")
        return self

    @property
    def all_llm_calls(self) -> List[LLMResponse]:
        """Every Claude call for this upload: the planner's, then the agents' (for the cost and token totals)."""
        return [
            *self.llm_calls,
            *(self.insights.llm_calls if self.insights is not None else []),
            *(self.critic.llm_calls if self.critic is not None else []),
            *(self.suggestions.llm_calls if self.suggestions is not None else []),
        ]
