"""Tests for eval/make_keys.py: each fixed rule on a small table built here, and the rules file itself."""

import numpy as np
import pandas as pd
import pytest

from eval import download as dl
from eval import make_keys as mk

RULES = {
    "missing_pct_over": 5.0,
    "correlation_abs_over": 0.9,
    "skew_abs_over": 2.0,
    "minority_share_under": 0.15,
    "id_min_rows": 20,
    "must_find_per_kind": 5,
    "skew_min_distinct": 10,
}


def table(rows=40) -> pd.DataFrame:
    rng = np.random.default_rng(0)
    x = rng.normal(size=rows)
    return pd.DataFrame({
        "row_id": range(rows),                                  # all unique whole numbers: an ID
        "x": x,
        "x_twice": 2 * x + 0.001 * rng.normal(size=rows),       # r close to 1 with x
        "spend": np.r_[np.ones(rows - 2), 500, 900] + np.arange(rows) * 0.01,  # long right tail
        "gappy": [np.nan] * 4 + list(range(rows - 4)),          # 10% missing
        "label": ["no"] * (rows - 4) + ["yes"] * 4,             # 10% minority
    })


# --- The rules file ---


def test_every_dataset_has_a_reading_rule_and_known_quirks_name_real_datasets():
    rules = mk.load_rules()
    slugs = {d["slug"] for d in dl.load_manifest()}
    assert set(rules["read"]) == slugs
    assert set(rules["known"]) <= slugs
    for quirks in rules["known"].values():
        for q in quirks:
            assert q["source"].startswith("https://"), q


def test_the_thresholds_are_the_written_ones():
    assert mk.load_rules()["rules"] == RULES


# --- Each rule ---


def test_missing_counts_and_shares():
    facts = mk.missing_facts(table())
    assert facts == [{"column": "gappy", "count": 4, "pct": 10.0}]


def test_an_all_unique_whole_number_column_is_an_id_but_measurements_are_not():
    assert mk.id_columns(table(), min_rows=20) == ["row_id"]
    assert mk.id_columns(table(rows=10), min_rows=20) == []


def test_strong_correlations_are_found():
    df = table()
    facts = mk.correlation_facts(df, mk.numeric_columns(df, skip=["row_id"]), over=0.9)
    assert [f["columns"] for f in facts] == [["x", "x_twice"]]
    assert facts[0]["r"] > 0.99


def test_long_tails_are_found_but_codes_with_few_values_are_skipped():
    df = table()
    df["flag"] = [0] * 38 + [1] * 2  # skewed, but only 2 values
    facts = mk.skew_facts(df, ["x", "spend", "flag"], over=2.0, min_distinct=10)
    assert [f["column"] for f in facts] == ["spend"]


def test_classification_target_shares():
    facts = mk.target_facts(table(), "label", "classification")
    assert facts["classes"] == {"no": 0.9, "yes": 0.1}
    assert facts["minority_share"] == 0.1


def test_a_missing_target_column_is_an_error():
    with pytest.raises(mk.KeyError_):
        mk.target_facts(table(), "nope", "regression")


# --- Documented quirks are checked, not trusted ---


def test_a_documented_placeholder_must_really_be_there():
    df = table()
    assert mk.check_known(df, {"kind": "placeholder_missing", "columns": ["gappy"]}) == "gappy: 4"
    with pytest.raises(mk.KeyError_, match="no missing values"):
        mk.check_known(df, {"kind": "placeholder_missing", "columns": ["x"]})


def test_unknown_counts_as_a_placeholder():
    df = pd.DataFrame({"job": ["admin", "unknown", "unknown"]})
    assert mk.check_known(df, {"kind": "placeholder_missing", "columns": ["job"]}) == "job: 2"


def test_a_sum_leak_must_hold_on_every_row():
    df = pd.DataFrame({"a": [1, 2], "b": [3, 4], "total": [4, 6]})
    quirk = {"kind": "leak", "columns": ["a", "b", "total"], "statement": "total is a + b, so both give it away"}
    assert mk.check_known(df, quirk) == "a + b = total on all 2 rows"
    df.loc[1, "total"] = 7
    with pytest.raises(mk.KeyError_, match="only 1 of 2"):
        mk.check_known(df, quirk)


def test_cancellations_are_counted():
    df = pd.DataFrame({"InvoiceNo": ["536365", "C536379", "c536380"], "Quantity": [6, -1, -2]})
    quirk = {"kind": "cancellations", "columns": ["InvoiceNo", "Quantity"]}
    assert mk.check_known(df, quirk) == "2 cancelled lines, 2 with negative quantity"


# --- Reading and the must-find list ---


def test_only_documented_markers_mean_missing(tmp_path):
    path = tmp_path / "air.csv"
    path.write_text("CO;NA_text\n1,5;NA\n-200;None\n;x\n", encoding="utf-8")
    df = mk.read_dataset(path, {"sep": ";", "decimal": ",", "na": [-200]})
    assert df["CO"].tolist()[0] == 1.5
    assert df["CO"].isna().sum() == 2          # -200 and the empty cell
    assert df["NA_text"].isna().sum() == 0     # "NA" and "None" are kept: not documented as missing here


def test_must_find_takes_each_rule_and_the_documented_quirks():
    df = table()
    key = {
        "missing": mk.missing_facts(df),
        "correlations": mk.correlation_facts(df, ["x", "x_twice", "spend"], 0.9),
        "skewed": mk.skew_facts(df, ["x", "spend"], 2.0, 10),
        "target": mk.target_facts(df, "label", "classification"),
        "id_columns": ["row_id"],
    }
    quirk = {"kind": "placeholder_missing", "columns": ["gappy"], "statement": "? marks missing", "source": "https://x"}
    items = mk.must_find(key, [quirk], df, RULES)
    assert [i["kind"] for i in items] == ["missing", "correlation", "skew", "imbalance", "id", "placeholder_missing"]
    assert len({i["id"] for i in items}) == len(items)
