"""Tests for eval/faults.py: each planting function on a small table built here, and the list of 10."""

import zipfile

import numpy as np
import pandas as pd

from eval import download as dl
from eval import faults as F


def rng():
    return np.random.default_rng(1)


def test_ten_faults_on_ten_different_real_datasets():
    sources = {d["slug"] for d in dl.load_manifest()}
    assert len(F.FAULTS) == 10
    assert len({f.name for f in F.FAULTS}) == 10
    assert len({f.source for f in F.FAULTS}) == 10
    assert all(f.source in sources for f in F.FAULTS)


def test_two_faults_are_ones_strata_has_no_check_for():
    assert sorted(f.kind for f in F.FAULTS if not f.strata_checks_for_it) == ["constant_column", "duplicate_rows"]


def test_blanking_touches_only_its_column():
    df = pd.DataFrame({"alcohol": [str(v) for v in range(100)], "pH": ["3"] * 100})
    out, cols, n = F.blank_values(df.copy(), rng())
    assert (cols, n) == (["alcohol"], 8)
    assert (out["alcohol"] == "").sum() == 8
    assert out["pH"].equals(df["pH"])


def test_placeholders_alternate_between_two_spellings():
    df = pd.DataFrame({"chol": ["200"] * 50})
    out, _, n = F.placeholder_text(df, rng())
    assert n == 3
    assert sorted(out["chol"][out["chol"] != "200"]) == ["-", "N/A", "N/A"]


def test_mixed_units_keep_the_same_weight():
    df = pd.DataFrame({"curb-weight": ["2548"] * 10})
    out, _, n = F.mixed_units(df, rng())
    assert n == 2
    assert set(out["curb-weight"]) == {"2548 lb", "1156 kg"}  # 2548 lb is 1155.8 kg


def test_target_copy_is_the_target_in_other_words():
    df = pd.DataFrame({"x": ["1", "2"], "Revenue": ["TRUE", "FALSE"]})
    out, _, _ = F.target_copy(df, rng())
    assert out.columns.tolist() == ["x", "converted_flag", "Revenue"]
    assert out["converted_flag"].tolist() == ["1", "0"]


def test_rare_outcome_leaves_five_percent():
    df = pd.DataFrame({"diagnosis": ["B"] * 95 + ["M"] * 40})
    out, _, removed = F.rare_outcome(df, rng())
    assert (out["diagnosis"] == "M").sum() == 5
    assert removed == 35


def test_dates_are_rewritten_day_first():
    df = pd.DataFrame({"dteday": ["2011-01-13", "2011-12-31"]})
    out, _, _ = F.day_first_dates(df, rng())
    assert out["dteday"].tolist() == ["13/01/2011", "31/12/2011"]


def test_duplicates_are_exact_copies_of_real_rows():
    df = pd.DataFrame({"a": [str(i) for i in range(50)]})
    out, _, n = F.duplicate_rows(df, rng())
    assert n == 5 and len(out) == 55
    assert out["a"].nunique() == 50


def test_constant_column_has_one_value():
    out, _, _ = F.constant_column(pd.DataFrame({"species": ["Adelie", "Gentoo"]}), rng())
    assert out["study_site"].nunique() == 1


def test_excel_copies_come_out_identical_each_time(tmp_path):
    df = pd.DataFrame({"price": [1.5, 2.5]})
    first, second = tmp_path / "a.xlsx", tmp_path / "b.xlsx"
    F.write_like(df, first, {"excel": True})
    F.write_like(df, second, {"excel": True})
    assert first.read_bytes() == second.read_bytes()
    with zipfile.ZipFile(first) as archive:
        assert all(info.date_time == F.FIXED_TIME for info in archive.infolist())
    assert pd.read_excel(first)["price"].tolist() == [1.5, 2.5]
