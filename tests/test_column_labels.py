"""Tests for backend/utils/column_labels.py and the planner's column labels."""
from backend.models import PlannerAnswer
from backend.utils.column_labels import clean_label, column_label, readable_name


def test_names_become_words():
    assert readable_name("support_calls") == "Support calls"
    assert readable_name("basketItems") == "Basket items"
    assert readable_name("order-value.cad") == "Order value cad"
    assert readable_name("  delivery__days ") == "Delivery days"
    assert readable_name("customer_ID") == "Customer ID"  # words in capitals stay
    assert readable_name("USD_rate") == "USD rate"
    assert readable_name("___") == "___"  # nothing to tidy into: kept as written


def test_planner_labels_win_and_other_columns_get_tidied_names():
    labels = {"order_value_cad": "Order value (CAD)"}
    assert column_label("order_value_cad", labels) == "Order value (CAD)"
    assert column_label("support_calls", labels) == "Support calls"


def test_only_short_plain_labels_are_kept():
    assert clean_label("  Outdoor   temperature (\u00b0C) ") == "Outdoor temperature (\u00b0C)"
    assert clean_label("x" * 41) is None
    assert clean_label("See www.example.com") is None
    assert clean_label("<b>Bold</b>") is None
    assert clean_label("") is None and clean_label(5) is None


def test_planner_labels_are_checked_against_the_file_and_bad_ones_dropped():
    context = {"name_lookup": {"order_value_cad": "order_value_cad", "rating": "rating"}, "target_column": None,
               "target_checks": {}, "flag_count": 0, "mixed_units": {}}
    answer = PlannerAnswer.model_validate({
        "rationale": "Plan.",
        "column_labels": {"order_value_cad": "Order value (CAD)", "rating": "http://x.co", "made_up": "Made up"},
    }, context=context)
    assert answer.column_labels == {"order_value_cad": "Order value (CAD)"}  # a bad label is no reason to retry
