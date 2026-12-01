"""Pydantic models for the hypothesis agent: "What to test next" and "Models to try" (or "Ways to find groups")."""
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from .llm_response import LLMResponse

ReadinessLevel = Literal["ready", "cautions", "not_ready"]
ModelSection = Literal["models", "groups"]  # predicting a target, or finding groups when there is none
SuggestionSource = Literal["llm", "fallback"]


class HypothesisAnswer(BaseModel):
    """The LLM's whole answer. Each hypothesis and model is checked on its own, so one bad item never costs the rest."""

    hypotheses: List[Dict[str, Any]] = Field(default_factory=list)
    models: List[Dict[str, Any]] = Field(default_factory=list)
    readiness: Optional[ReadinessLevel] = None  # the LLM's judgement, when Python didn't block models
    cautions: List[str] = Field(default_factory=list)
    not_ready_reason: str = ""


class HypothesisDraft(BaseModel):
    """One hypothesis as the LLM wrote it, with tags instead of numbers."""

    model_config = ConfigDict(str_strip_whitespace=True)

    statement: str = Field(min_length=1)  # plain words for anyone
    how_to_check: str = Field(min_length=1)  # the test an analyst would run


class ModelDraft(BaseModel):
    """One model suggestion as the LLM wrote it: a scikit-learn class name and why it suits this file."""

    model_config = ConfigDict(str_strip_whitespace=True)

    model: str = Field(min_length=1)
    why: str = Field(min_length=1)


class Hypothesis(BaseModel):
    number: int = Field(ge=1)
    statement: str
    how_to_check: str
    tagged_statement: str = ""
    tagged_how_to_check: str = ""
    fact_ids: List[str] = Field(default_factory=list)  # may be empty: an idea worth testing needn't quote a number


class ModelSuggestion(BaseModel):
    number: int = Field(ge=1)
    class_name: str  # as scikit-learn names it, e.g. RandomForestClassifier
    display_name: str  # e.g. "Random forest"
    why: str
    tagged_why: str = ""
    fact_ids: List[str] = Field(default_factory=list)


class Readiness(BaseModel):
    """Whether this file can support a model, and why. Python's measurements, then the LLM's judgement if allowed."""

    level: ReadinessLevel = "ready"
    blocked_by_python: bool = False  # a case no model can learn from (no judgement asked)
    reasons: List[str] = Field(default_factory=list)  # plain sentences for the reader, numbers filled in
    cautions: List[str] = Field(default_factory=list)


class HypothesisStats(BaseModel):
    hypotheses_written: int = 0
    models_written: int = 0
    first_try_valid: int = 0
    fixed_on_retry: int = 0
    dropped: int = 0
    unknown_models: int = 0  # names not in scikit-learn's list for this problem type
    over_limit: int = 0


class HypothesisResult(BaseModel):
    """Both report sections, how ready the file is for a model, and how the step went."""

    hypotheses_source: SuggestionSource = "llm"
    models_source: SuggestionSource = "llm"
    fallback_reason: Optional[str] = None  # set when either section came from Python's basics
    section: ModelSection = "models"
    hypotheses: List[Hypothesis] = Field(default_factory=list)
    models: List[ModelSuggestion] = Field(default_factory=list)
    readiness: Readiness = Field(default_factory=Readiness)
    choose_target_hint: bool = False  # "Choose a column to predict and re-run to get model suggestions"
    # How many the person asked for: upper limits, so the page can say "2 of the up to 5 you asked for".
    # None on reports saved before these were recorded
    hypotheses_asked: Optional[int] = Field(default=None, ge=1)
    models_asked: Optional[int] = Field(default=None, ge=1)
    llm_calls: List[LLMResponse] = Field(default_factory=list)
    stats: HypothesisStats = Field(default_factory=HypothesisStats)
