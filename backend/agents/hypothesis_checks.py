"""Checks for one hypothesis, one model suggestion or one caution the LLM wrote.

The same rules as for insights: tags only (Python fills in every number), no links or emails, no method names in
the plain sentence, length limits. A model must also be a real scikit-learn class for this kind of problem.
"""
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence

from pydantic import ValidationError

from ..config import (
    HYPOTHESIS_CHECK_MAX_CHARS,
    HYPOTHESIS_STATEMENT_MAX_CHARS,
    MODEL_CAUTION_MAX_CHARS,
    MODEL_WHY_MAX_CHARS,
)
from ..models import Hypothesis, HypothesisDraft, ModelDraft, ModelSuggestion
from ..models.analysis_plan import cut_text
from .insight_checks import text_errors
from .insight_context import FactSheet, fill_placeholders
from .model_choices import display_name

ERROR_MAX_CHARS = 200


@dataclass
class ItemCheck:
    """One item's outcome. No errors means it passed and `filled` holds the texts with real numbers."""

    errors: List[str] = field(default_factory=list)
    filled: Dict[str, str] = field(default_factory=dict)
    tagged: Dict[str, str] = field(default_factory=dict)
    fact_ids: List[str] = field(default_factory=list)
    class_name: Optional[str] = None
    unknown_model: bool = False

    @property
    def passed(self) -> bool:
        return not self.errors


def _shape_errors(exc: ValidationError) -> List[str]:
    lines = []
    for error in exc.errors():
        where = ".".join(str(part) for part in error["loc"])
        lines.append(cut_text(f"{where}: {error['msg']}" if where else str(error["msg"]), ERROR_MAX_CHARS))
    return lines


def _check_texts(
    check: ItemCheck, texts: Mapping[str, str], limits: Mapping[str, int], plain: Sequence[str],
    sheet: FactSheet, columns: Sequence[str],
) -> None:
    """Fill each text's tags and run the shared text checks; records errors, filled texts and the facts used."""
    for name, text in texts.items():
        filled = fill_placeholders(text, sheet, columns)
        check.tagged[name] = text
        check.filled[name] = filled.text
        check.errors += [f"{name}: {e}" for e in filled.errors]
        if not filled.errors:
            check.errors += text_errors(name, filled.text, columns, limits[name], plain_words=name in plain)
        check.fact_ids += [f for f in filled.fact_ids if f not in check.fact_ids]


def check_hypothesis(raw: Any, sheet: FactSheet, columns: Sequence[str]) -> ItemCheck:
    try:
        draft = HypothesisDraft.model_validate(raw)
    except ValidationError as exc:
        return ItemCheck(errors=_shape_errors(exc))
    check = ItemCheck()
    _check_texts(
        check,
        {"statement": draft.statement, "how_to_check": draft.how_to_check},
        {"statement": HYPOTHESIS_STATEMENT_MAX_CHARS, "how_to_check": HYPOTHESIS_CHECK_MAX_CHARS},
        plain=["statement"], sheet=sheet, columns=columns,
    )
    return check


def check_model(raw: Any, sheet: FactSheet, columns: Sequence[str], choices: Mapping[str, type]) -> ItemCheck:
    """A model must be on scikit-learn's list for this kind of problem; its reason follows the text rules."""
    try:
        draft = ModelDraft.model_validate(raw)
    except ValidationError as exc:
        return ItemCheck(errors=_shape_errors(exc))
    check = ItemCheck(class_name=draft.model)
    if draft.model not in choices:
        check.unknown_model = True
        check.errors.append(
            f"model: '{cut_text(draft.model, 60)}' is not a scikit-learn model for this kind of problem; "
            "use a class name from the model list"
        )
    _check_texts(check, {"why": draft.why}, {"why": MODEL_WHY_MAX_CHARS}, plain=[], sheet=sheet, columns=columns)
    return check


def check_caution(text: Any, sheet: FactSheet, columns: Sequence[str]) -> Optional[str]:
    """A caution with its numbers filled in, or None if it fails a check (cautions are dropped, not retried)."""
    if not isinstance(text, str) or not text.strip():
        return None
    check = ItemCheck()
    _check_texts(check, {"caution": text.strip()}, {"caution": MODEL_CAUTION_MAX_CHARS}, plain=[], sheet=sheet, columns=columns)
    return check.filled["caution"] if check.passed else None


def to_hypothesis(check: ItemCheck, number: int) -> Hypothesis:
    if not check.passed:
        raise ValueError("only a hypothesis that passed its checks can be shown")
    return Hypothesis(
        number=number, statement=check.filled["statement"], how_to_check=check.filled["how_to_check"],
        tagged_statement=check.tagged["statement"], tagged_how_to_check=check.tagged["how_to_check"],
        fact_ids=check.fact_ids,
    )


def to_model(check: ItemCheck, number: int) -> ModelSuggestion:
    if not check.passed or check.class_name is None:
        raise ValueError("only a model that passed its checks can be shown")
    return ModelSuggestion(
        number=number, class_name=check.class_name, display_name=display_name(check.class_name),
        why=check.filled["why"], tagged_why=check.tagged["why"], fact_ids=check.fact_ids,
    )
