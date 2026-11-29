"""Utility — reader-friendly names for columns, for chart titles and axes.

The planner can give each column a short label ("Order value (CAD)" for order_value_cad), checked like any LLM
text. Any column without one gets a tidied version of its name: underscores, dashes and dots become spaces,
camelCase is split, and the first letter is capitalised ("support_calls" -> "Support calls"). Nothing about any
particular dataset is written here.
"""
import re
from typing import Any, Mapping, Optional

from ..config import COLUMN_LABEL_MAX_CHARS

CAMEL_BREAK = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
UNSAFE = re.compile(r"[<>{}\[\]]|https?:|www\.|@", re.IGNORECASE)


def readable_name(name: Any) -> str:
    """A column name as words: "order_value_cad" -> "Order value cad", "basketItems" -> "Basket items".

    Words written in capitals (ID, USD, QA) stay as they are.
    """
    text = CAMEL_BREAK.sub(" ", re.sub(r"[_\-.]+", " ", str(name)))
    words = text.split()
    if not words:
        return str(name)
    words = [w if (len(w) > 1 and w.isupper()) else w.lower() for w in words]
    first = words[0]
    words[0] = first if first.isupper() else first[:1].upper() + first[1:]
    return " ".join(words)


def clean_label(label: Any) -> Optional[str]:
    """A label the planner wrote, if it is fit to show: short, plain text, no links or markup. Otherwise None."""
    if not isinstance(label, str):
        return None
    text = re.sub(r"\s+", " ", label).strip()
    if not text or len(text) > COLUMN_LABEL_MAX_CHARS or UNSAFE.search(text):
        return None
    return text


def column_label(name: Any, labels: Optional[Mapping[str, str]] = None) -> str:
    """The planner's label for the column if it has one, otherwise its tidied name."""
    return (labels or {}).get(str(name)) or readable_name(name)
