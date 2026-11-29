"""Facts for the insight generator: tool summaries with every number tagged, and the check that fills tags back in.

The insight generator never writes a number itself. Each line of the tool summaries gets a fact ID ([C6]) and
each number in it a tag ({C6.1}=0.91). The LLM writes tags; Python checks them and puts the exact values back.
So a number in an insight can't be made up, rounded wrongly or have its sign flipped.
"""
import logging
import re
from typing import Dict, Iterable, List, NamedTuple, Optional, Sequence, Set, Tuple

from pydantic import BaseModel, Field

from ..config import PROMPT_CELL_MAX_CHARS
from ..models import ToolResult
from ..models.analysis_plan import cut_text
from ..utils.token_manager import fit_summaries_to_budget
from .planner_context import neutralise_tags

logger = logging.getLogger(__name__)

# One letter per tool whose summary holds facts. The chart list is sent separately, so it has no letter.
# "column_flags" is the "Spotted in your data" list from column detection, given to the sheet like a tool summary
FLAGS_SOURCE = "column_flags"
FACT_TOOL_LETTERS = {
    "dataset_inspector": "D",
    "missing_value_analyzer": "M",
    "outlier_analyzer": "O",
    "correlation_analyzer": "C",
    FLAGS_SOURCE: "F",
    "model_readiness": "R",  # what model_readiness measured, used by the hypothesis agent
}

# A number as the tools write it: -0.72, 5,150, 93.3%, 116.8. Digits that are part of a name (q1_sales, rel_4)
# are skipped because a letter, digit or underscore touches them
NUMBER = re.compile(r"(?<![\w.])-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?%?(?!\w)")
# A tag the LLM writes in place of a number, like {C6.1}
PLACEHOLDER = re.compile(r"\{([A-Z]\d+\.\d+)\}")
# A value from the upload, quoted by a tool: most common 'north'
QUOTED_VALUE = re.compile(r"'([^'\n]*)'")
DIGIT = re.compile(r"\d")
# Braces are used by the tags, so braces from the upload become look-alikes and can't pose as a tag
BRACE_LOOKALIKES = str.maketrans({"{": "❴", "}": "❵"})
# How much of the LLM's text around a stray number is quoted back in the error, so it can find and fix it
ERROR_SNIPPET_CHARS = 40


class FactSheet(BaseModel):
    """The tagged facts sent to the insight generator, and what each tag stands for."""

    text: str  # prompt-ready, within the budget
    values: Dict[str, str] = Field(default_factory=dict)  # tag -> exact value as the tool wrote it ("C6.1" -> "0.91")
    lines: Dict[str, str] = Field(default_factory=dict)  # fact ID -> the line without tags ("C6" -> "- basket_items & ...")
    tools: Dict[str, str] = Field(default_factory=dict)  # fact ID -> the tool that wrote it
    tokens_before: int = 0
    tokens_after: int = 0
    truncated_tools: List[str] = Field(default_factory=list)
    dropped_tools: List[str] = Field(default_factory=list)


class FilledText(NamedTuple):
    """An LLM text with its tags replaced by the real values, or the reasons it was refused."""

    text: str
    fact_ids: List[str]  # facts the text used, in the order they first appear
    errors: List[str]  # empty when the text passed


def _clean_line(line: str) -> str:
    """Make one summary line safe for the prompt: upload values cut short, tag and brace characters swapped."""
    line = QUOTED_VALUE.sub(lambda m: "'" + cut_text(m.group(1), PROMPT_CELL_MAX_CHARS) + "'", line)
    return neutralise_tags(line).translate(BRACE_LOOKALIKES)


def _names_with_digits(columns: Iterable[str]) -> List[str]:
    """Column names (as they appear in the prompt) that contain digits, longest first so 'q10' wins over 'q1'."""
    names = {_clean_line(str(c)) for c in columns} | {str(c) for c in columns}
    return sorted((n for n in names if DIGIT.search(n)), key=len, reverse=True)


def _name_spans(line: str, names: Sequence[str]) -> List[Tuple[int, int]]:
    """Where column names with digits sit in a line, so their digits aren't tagged as numbers."""
    spans: List[Tuple[int, int]] = []
    for name in names:
        start = line.find(name)
        while start != -1:
            end = start + len(name)
            if not any(s < end and start < e for s, e in spans):
                spans.append((start, end))
            start = line.find(name, end)
    return spans


def _tag_line(fact_id: str, line: str, names: Sequence[str]) -> Tuple[str, Dict[str, str]]:
    """Put a tag before every number in one line. Returns the tagged line and tag -> value."""
    spans = _name_spans(line, names)
    values: Dict[str, str] = {}

    def tag(match: "re.Match[str]") -> str:
        if any(s < match.end() and match.start() < e for s, e in spans):
            return match.group()
        key = f"{fact_id}.{len(values) + 1}"
        values[key] = match.group()
        return f"{{{key}}}={match.group()}"

    return NUMBER.sub(tag, line), values


def _tag_summary(result: ToolResult, letter: str, names: Sequence[str]) -> Tuple[str, Dict[str, str], Dict[str, str]]:
    """Number each line of one tool's summary and tag its numbers. Returns (tagged text, values, lines)."""
    tagged_lines: List[str] = []
    values: Dict[str, str] = {}
    lines: Dict[str, str] = {}
    number = 0
    for raw in result.summary.splitlines():
        if not raw.strip():
            continue
        number += 1
        fact_id = f"{letter}{number}"
        clean = _clean_line(raw)
        tagged, line_values = _tag_line(fact_id, clean, names)
        tagged_lines.append(f"[{fact_id}] {tagged}")
        values.update(line_values)
        lines[fact_id] = clean
    return "\n".join(tagged_lines), values, lines


def build_fact_sheet(tool_results: Sequence[ToolResult], columns: Sequence[str], max_tokens: int) -> FactSheet:
    """Tag every tool summary that holds facts, then fit them to the budget (most important tools first).

    Only tags still in the prompt after trimming are kept, so the LLM can't use a tag it never saw.
    A failed tool keeps its one-line note (no facts); tools without a letter (the chart list) are left out.
    """
    names = _names_with_digits(columns)
    tagged_results: List[ToolResult] = []
    values: Dict[str, str] = {}
    lines: Dict[str, str] = {}
    tools: Dict[str, str] = {}
    for result in tool_results:
        letter = FACT_TOOL_LETTERS.get(result.tool_name)
        if letter is None:
            continue
        if not result.success:
            tagged_results.append(result)
            continue
        text, tool_values, tool_lines = _tag_summary(result, letter, names)
        tagged_results.append(result.model_copy(update={"summary": text}))
        values.update(tool_values)
        lines.update(tool_lines)
        tools.update({fact_id: result.tool_name for fact_id in tool_lines})

    context = fit_summaries_to_budget(tagged_results, max_tokens)
    # Trimming drops whole lines from the bottom; forget the facts it dropped
    kept_ids: Set[str] = set(re.findall(r"^\[([A-Z]\d+)\] ", context.text, flags=re.MULTILINE))
    return FactSheet(
        text=context.text,
        values={tag: v for tag, v in values.items() if tag.split(".")[0] in kept_ids},
        lines={fact_id: line for fact_id, line in lines.items() if fact_id in kept_ids},
        tools={fact_id: tool for fact_id, tool in tools.items() if fact_id in kept_ids},
        tokens_before=context.tokens_before,
        tokens_after=context.tokens_after,
        truncated_tools=context.truncated_tools,
        dropped_tools=context.dropped_tools,
    )


def _stray_number(text: str) -> Optional[str]:
    """A short piece of text around the first digit, for the error message. None if there are no digits."""
    match = DIGIT.search(text)
    if match is None:
        return None
    start = max(0, match.start() - ERROR_SNIPPET_CHARS // 2)
    return text[start:start + ERROR_SNIPPET_CHARS].strip()


def fill_placeholders(text: str, sheet: FactSheet, columns: Sequence[str]) -> FilledText:
    """Check an LLM text and replace its tags with the real values.

    The text passes when every tag is one from the facts and it has no digits of its own (digits inside real
    column names are allowed). One rule covers every way of writing a number: 93%, 1.2k, 3x, +0.72.
    """
    errors: List[str] = []
    fact_ids: List[str] = []
    for tag in PLACEHOLDER.findall(text):
        if tag not in sheet.values:
            errors.append(f"{{{tag}}} is not a tag in the facts")
            continue
        fact_id = tag.split(".")[0]
        if fact_id not in fact_ids:
            fact_ids.append(fact_id)

    # Digits left once the tags and the real column names are taken out were written by the LLM
    rest = PLACEHOLDER.sub(" ", text)
    for name in _names_with_digits(columns):
        rest = rest.replace(name, " ")
    stray = _stray_number(rest)
    if stray is not None:
        errors.append(f"has a number written directly (near \"{stray}\"); use the tags from the facts instead")

    if errors:
        return FilledText(text=text, fact_ids=fact_ids, errors=errors)
    filled = PLACEHOLDER.sub(lambda m: sheet.values[m.group(1)], text)
    return FilledText(text=filled, fact_ids=fact_ids, errors=[])
