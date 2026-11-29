"""Checks for one insight the LLM wrote: shape, numbers, links, method names in the headline, length, charts.

Each draft is checked on its own and gets its own list of errors, so the generator can ask the LLM to fix
only the insights that failed, and keep the rest.
"""
import re
from dataclasses import dataclass, field
from typing import Any, List, Optional, Sequence, Set

from pydantic import ValidationError

from ..config import INSIGHT_CHARTS_MAX, INSIGHT_DETAIL_MAX_CHARS, INSIGHT_HEADLINE_MAX_CHARS
from ..models import Insight, InsightCategory, InsightDraft
from ..models.analysis_plan import cut_text
from ..utils.text_safety import BARE_URL, IMAGE, LINK
from .insight_context import FactSheet, fill_placeholders

# Our tools' own method names: fine in the technical detail, not in the plain headline
METHOD_NAMES = re.compile(
    r"\b(?:pearson|spearman|eta|phi|cram[eé]r|point[- ]?biserial|iqr|interquartile|mahalanobis)\b", re.IGNORECASE,
)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# Something.something with a word of 2+ letters at the end, like cheap-loans.example or site.com
WEB_NAME = re.compile(r"\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}\b", re.IGNORECASE)
HTML_TAG = re.compile(r"<\s*/?\s*[a-z][^>]*>", re.IGNORECASE)  # <b>, </a>; "less than" signs are left alone
ERROR_MAX_CHARS = 200  # one error line in the correction prompt


@dataclass
class DraftCheck:
    """The outcome of checking one draft. `errors` empty means it passed and the texts hold real numbers."""

    errors: List[str] = field(default_factory=list)
    category: Optional[InsightCategory] = None
    headline: str = ""
    detail: str = ""
    tagged_headline: str = ""  # as the LLM wrote it, with tags; the critic rewrites from these
    tagged_detail: str = ""
    fact_ids: List[str] = field(default_factory=list)
    charts: List[str] = field(default_factory=list)
    chart_request: Optional[List[str]] = None
    chart_links_dropped: int = 0
    chart_request_dropped: bool = False

    @property
    def passed(self) -> bool:
        return not self.errors


def _without_names(text: str, columns: Sequence[str]) -> str:
    """The text with real column names taken out, so a column called site.com or pearson_r isn't held against it."""
    for name in sorted({str(c) for c in columns}, key=len, reverse=True):
        if name:
            text = text.replace(name, " ")
    return text


def _shape_errors(exc: ValidationError) -> List[str]:
    """Short lines from a validation error, e.g. "category: Input should be 'data_quality', ..."."""
    lines = []
    for error in exc.errors():
        where = ".".join(str(part) for part in error["loc"])
        lines.append(cut_text(f"{where}: {error['msg']}" if where else str(error["msg"]), ERROR_MAX_CHARS))
    return lines


def _outside_address(text: str) -> Optional[str]:
    """What kind of outside address the text holds (link, email, web address, HTML), or None."""
    if IMAGE.search(text) or LINK.search(text) or HTML_TAG.search(text):
        return "a link or HTML"
    if EMAIL.search(text):
        return "an email address"
    if BARE_URL.search(text) or WEB_NAME.search(text):
        return "a web address"
    return None


def text_errors(
    field_name: str, filled: str, columns: Sequence[str], max_chars: int, plain_words: Optional[bool] = None,
) -> List[str]:
    """Checks on one filled text: outside addresses, method names (plain-words fields only) and length.

    `plain_words` defaults to True for a headline: text meant for any reader, so no method names.
    """
    errors: List[str] = []
    plain = _without_names(filled, columns)
    found = _outside_address(plain)
    if found is not None:
        errors.append(f"{field_name}: contains {found}; a data report never needs one")
    if plain_words if plain_words is not None else field_name == "headline":
        method = METHOD_NAMES.search(plain)
        if method is not None:
            errors.append(f"{field_name}: uses the method name '{method.group()}'; keep it for the detail and use plain words")
    if len(filled) > max_chars:
        errors.append(f"{field_name}: {len(filled)} characters, the most is {max_chars}")
    return errors


def check_draft(raw: Any, sheet: FactSheet, columns: Sequence[str], chart_ids: Set[str]) -> DraftCheck:
    """Check one insight the LLM wrote, and fill its tags with the real values if it passes.

    Errors (sent back to the LLM once): wrong shape, an unknown tag or a number written directly, no facts used,
    an outside address, a method name in the headline, too long. Not errors (fixed quietly, a retry isn't worth
    it): chart IDs that aren't in the chart list are dropped, and so is a chart request that isn't two real columns.
    """
    try:
        draft = InsightDraft.model_validate(raw)
    except ValidationError as exc:
        return DraftCheck(errors=_shape_errors(exc))

    check = DraftCheck(category=draft.category)
    headline = fill_placeholders(draft.headline, sheet, columns)
    detail = fill_placeholders(draft.detail, sheet, columns)
    check.errors += [f"headline: {e}" for e in headline.errors] + [f"detail: {e}" for e in detail.errors]
    check.fact_ids = list(dict.fromkeys(headline.fact_ids + detail.fact_ids))
    if not check.errors and not check.fact_ids:
        check.errors.append("uses no facts: every insight needs at least one tag from the facts")
    if not headline.errors:
        check.errors += text_errors("headline", headline.text, columns, INSIGHT_HEADLINE_MAX_CHARS)
    if not detail.errors:
        check.errors += text_errors("detail", detail.text, columns, INSIGHT_DETAIL_MAX_CHARS)
    check.headline, check.detail = headline.text, detail.text
    check.tagged_headline, check.tagged_detail = draft.headline, draft.detail

    # Charts: keep the real ones, in order, without repeats
    linked = list(dict.fromkeys(draft.charts))
    check.charts = [chart_id for chart_id in linked if chart_id in chart_ids][:INSIGHT_CHARTS_MAX]
    check.chart_links_dropped = len([chart_id for chart_id in linked if chart_id not in chart_ids])

    if draft.chart_request is not None:
        real = {str(c) for c in columns}
        pair = draft.chart_request
        if len(pair) == 2 and pair[0] != pair[1] and all(name in real for name in pair):
            check.chart_request = list(pair)
        else:
            check.chart_request_dropped = True
    return check


def to_insight(check: DraftCheck, number: int, key_findings: int) -> Insight:
    """The report's insight from a draft that passed. The first `key_findings` insights are the Key findings."""
    if not check.passed or check.category is None:
        raise ValueError("only a draft that passed its checks can become an insight")
    return Insight(
        number=number,
        category=check.category,
        headline=check.headline,
        detail=check.detail,
        tagged_headline=check.tagged_headline,
        tagged_detail=check.tagged_detail,
        fact_ids=check.fact_ids,
        charts=check.charts,
        chart_request=check.chart_request,
        key_finding=number <= key_findings,
    )
