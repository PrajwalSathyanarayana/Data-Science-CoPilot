"""Make the 10 fault copies: real benchmark files with one known problem planted in each.

Run from the project root, after `python -m eval.download`:
    python -m eval.faults            build the copies (eval/data/fault-*.csv|xlsx) and their keys
    python -m eval.faults --check    check the copies still match their keys

Each copy is read as plain text, so everything else stays as published (markers, separators, names); only the
planted problem changes. Fixed random seeds make every copy identical on each rebuild, and its sha256 is stored in
its key (eval/answer_keys/faults/<name>.json, kept local). Strata's detection is scored on these: recall is how many
planted problems it reports, precision how many of its reports are real.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

from eval import download as dl
from eval import make_keys as mk

FAULT_KEYS_DIR = mk.KEYS_DIR / "faults"


@dataclass(frozen=True)
class Fault:
    name: str
    source: str  # the benchmark dataset's slug
    kind: str
    statement: str  # what a good report should say, in plain words
    plant: Callable[[pd.DataFrame, np.random.Generator], tuple[pd.DataFrame, list[str], int]]
    strata_checks_for_it: bool  # False: a problem a good analyst catches, though Strata has no check for it


# --- The planting functions: each returns (changed table, columns involved, rows affected) ---


def pick(rng: np.random.Generator, n_rows: int, share: float) -> np.ndarray:
    return np.sort(rng.choice(n_rows, size=max(1, round(n_rows * share)), replace=False))


def blank_values(df, rng):
    rows = pick(rng, len(df), 0.08)
    df.iloc[rows, df.columns.get_loc("alcohol")] = ""
    return df, ["alcohol"], len(rows)


def placeholder_text(df, rng):
    rows = pick(rng, len(df), 0.06)
    col = df.columns.get_loc("chol")
    for i, row in enumerate(rows):
        df.iat[row, col] = "N/A" if i % 2 == 0 else "-"
    return df, ["chol"], len(rows)


def typo_outliers(df, rng):
    col = "Y house price of unit area"
    rows = pick(rng, len(df), 5 / len(df))
    df.loc[df.index[rows], col] = df.loc[df.index[rows], col].astype(float) * 100
    return df, [col], len(rows)


def mixed_units(df, rng):
    col = "curb-weight"
    in_kg = set(pick(rng, len(df), 0.2).tolist())
    pounds = df[col].astype(float)
    df[col] = [f"{round(lb * 0.45359237)} kg" if i in in_kg else f"{int(lb)} lb" for i, lb in enumerate(pounds)]
    return df, [col], len(in_kg)


def target_copy(df, rng):
    position = df.columns.get_loc("Revenue")
    df.insert(position, "converted_flag", df["Revenue"].str.upper().map({"TRUE": "1", "FALSE": "0"}))
    return df, ["converted_flag", "Revenue"], len(df)


def unit_copy(df, rng):
    position = df.columns.get_loc("Seconds of Use") + 1
    minutes = (df["Seconds of Use"].astype(float) / 60).round(2)
    df.insert(position, "Minutes of Use", minutes.map(lambda v: f"{v:g}"))
    return df, ["Minutes of Use", "Seconds of Use"], len(df)


def rare_outcome(df, rng):
    benign = df.index[df["diagnosis"] == "B"]
    malignant = df.index[df["diagnosis"] == "M"]
    keep = round(0.05 * len(benign) / 0.95)
    kept = rng.choice(malignant, size=keep, replace=False)
    df = df.loc[sorted(set(benign) | set(kept))].reset_index(drop=True)
    return df, ["diagnosis"], len(malignant) - keep


def day_first_dates(df, rng):
    dates = pd.to_datetime(df["dteday"], format="%Y-%m-%d")
    df["dteday"] = dates.dt.strftime("%d/%m/%Y")
    return df, ["dteday"], len(df)


def duplicate_rows(df, rng):
    rows = pick(rng, len(df), 0.10)
    copies = df.iloc[rows]
    df = pd.concat([df, copies]).sample(frac=1, random_state=int(rng.integers(1 << 31))).reset_index(drop=True)
    return df, [], len(rows)


def constant_column(df, rng):
    df.insert(1, "study_site", "Palmer Station")
    return df, ["study_site"], len(df)


FAULTS = [
    Fault("fault-01-wine-missing", "wine-quality", "missing",
          "alcohol has missing values (about 8% of rows)", blank_values, True),
    Fault("fault-02-heart-placeholders", "heart-disease", "placeholder_missing",
          "chol uses 'N/A' and '-' for missing values", placeholder_text, True),
    Fault("fault-03-realestate-outliers", "real-estate", "outlier",
          "a few house prices are about 100 times too large (likely typing slips)", typo_outliers, True),
    Fault("fault-04-automobile-units", "automobile", "mixed_units",
          "curb-weight mixes pounds and kilograms", mixed_units, True),
    Fault("fault-05-shoppers-leak", "online-shoppers", "leak",
          "converted_flag is a copy of the target Revenue, so it gives the answer away", target_copy, True),
    Fault("fault-06-churn-copy", "iranian-churn", "near_duplicate",
          "Minutes of Use is Seconds of Use divided by 60: the same information twice", unit_copy, True),
    Fault("fault-07-cancer-rare", "breast-cancer", "imbalance",
          "malignant cases are only 5% of rows: a rare outcome", rare_outcome, True),
    Fault("fault-08-bike-dates", "bike-sharing", "date_order",
          "dteday is written day first (dd/mm/yyyy)", day_first_dates, True),
    Fault("fault-09-student-duplicates", "student-performance", "duplicate_rows",
          "about 10% of rows appear twice", duplicate_rows, False),
    Fault("fault-10-penguins-constant", "penguins", "constant_column",
          "study_site has the same value on every row, so it tells nothing", constant_column, False),
]


# --- Reading as text and writing back in the same format ---


def read_as_text(path: Path, spec: dict) -> pd.DataFrame:
    if spec.get("excel"):
        return pd.read_excel(path, dtype=object)
    return pd.read_csv(path, sep=spec.get("sep", ","), dtype=str, keep_default_na=False,
                       skipinitialspace=spec.get("skipinitialspace", False))


FIXED_TIME = (2026, 1, 1, 0, 0, 0)


def pin_excel_times(path: Path) -> None:
    """Excel files store when they were written (in docProps/core.xml and on each zip entry); fix both so the
    same data always gives the same bytes, and so the same checksum."""
    with zipfile.ZipFile(path) as archive:
        entries = [(info.filename, archive.read(info)) for info in archive.infolist()]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries:
            if name == "docProps/core.xml":
                data = re.sub(rb"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", b"2026-01-01T00:00:00Z", data)
            archive.writestr(zipfile.ZipInfo(name, date_time=FIXED_TIME), data, zipfile.ZIP_DEFLATED)


def write_like(df: pd.DataFrame, path: Path, spec: dict) -> None:
    if spec.get("excel"):
        df.to_excel(path, index=False)
        pin_excel_times(path)
    else:
        df.to_csv(path, sep=spec.get("sep", ","), index=False, lineterminator="\n")


def fault_path(fault: Fault, source: dict, data_dir: Path = dl.DATA_DIR) -> Path:
    suffix = dl.saved_path(source, data_dir).suffix
    return data_dir / f"{fault.name}{suffix}"


def build(fault: Fault, sources: dict, rules: dict, data_dir: Path = dl.DATA_DIR) -> dict:
    """Plant the fault in a copy of its source file, save it, and return its key."""
    source = sources[fault.source]
    spec = rules["read"][fault.source]
    original = dl.prepare(source, offline=True, data_dir=data_dir)
    df = read_as_text(original, spec)
    rows_before = len(df)
    seed = 2026 + int(fault.name.split("-")[1])
    df, columns, affected = fault.plant(df, np.random.default_rng(seed))

    path = fault_path(fault, source, data_dir)
    write_like(df, path, spec)
    return {
        "name": fault.name,
        "source": fault.source,
        "file": path.name,
        "file_sha256": dl.sha256_of(path.read_bytes()),
        "seed": seed,
        "rows_before": rows_before,
        "rows": len(df),
        "planted": {
            "kind": fault.kind,
            "columns": columns,
            "rows_affected": affected,
            "statement": fault.statement,
            "strata_checks_for_it": fault.strata_checks_for_it,
        },
        "target": source.get("target"),
        "problem": source.get("problem"),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Make the fault copies of the benchmark datasets.")
    parser.add_argument("--check", action="store_true", help="check existing copies against their keys")
    args = parser.parse_args(argv)

    sources = {d["slug"]: d for d in dl.load_manifest()}
    rules = mk.load_rules()
    FAULT_KEYS_DIR.mkdir(parents=True, exist_ok=True)
    problems = 0
    for fault in FAULTS:
        key_path = FAULT_KEYS_DIR / f"{fault.name}.json"
        try:
            if args.check:
                key = json.loads(key_path.read_text(encoding="utf-8"))
                dl.check_sha256((dl.DATA_DIR / key["file"]).read_bytes(), key["file_sha256"], key["file"])
            else:
                key = build(fault, sources, rules)
                key_path.write_text(json.dumps(key, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            p = key["planted"]
            print(f"PASS  {fault.name:<30} {p['kind']:<20} {p['rows_affected']:>6} rows  {key['file']}")
        except (dl.DatasetError, OSError, KeyError, ValueError) as error:
            problems += 1
            print(f"FAIL  {fault.name:<30} {error}")
    print(f"\n{len(FAULTS) - problems} of {len(FAULTS)} fault copies ready")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
