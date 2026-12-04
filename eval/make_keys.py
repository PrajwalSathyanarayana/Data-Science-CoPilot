"""Make the answer key for each benchmark dataset: what a good report on that file must get right.

Run from the project root, after `python -m eval.download`:
    python -m eval.make_keys                  every dataset
    python -m eval.make_keys adult iris       only these

Writes eval/answer_keys/<slug>.json (kept local like the data: anyone can remake them exactly; eval/README.md
explains them). They hold counts, column names and class shares, never rows.
Everything is computed by pandas with the fixed rules in eval/key_rules.yaml, reading each file the way its own
documentation describes. Strata's code is never used here, so its reading and thresholds are checked, not copied.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from eval import download as dl

EVAL_DIR = Path(__file__).resolve().parent
RULES_PATH = EVAL_DIR / "key_rules.yaml"
KEYS_DIR = EVAL_DIR / "answer_keys"
MAX_LISTED = 50  # longest list kept for any one kind of fact


class KeyError_(Exception):
    """A documented quirk did not hold on the file, or the file could not be read as documented."""


def load_rules(path: Path = RULES_PATH) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


# --- Reading a file the way its documentation says ---


def read_dataset(path: Path, spec: dict) -> pd.DataFrame:
    """Read with only the documented missing markers (an empty cell always counts as missing)."""
    na = [str(v) for v in spec.get("na", [])] + [""]
    if spec.get("excel"):
        df = pd.read_excel(path, na_values=na, keep_default_na=False)
    else:
        options = dict(
            sep=spec.get("sep", ","),
            decimal=spec.get("decimal", "."),
            na_values=na,
            keep_default_na=False,
            skipinitialspace=spec.get("skipinitialspace", False),
            quoting=csv.QUOTE_NONE if spec.get("quoting") == "none" else csv.QUOTE_MINIMAL,
            low_memory=False,
        )
        try:
            df = pd.read_csv(path, encoding="utf-8", **options)
        except UnicodeDecodeError:
            df = pd.read_csv(path, encoding="latin-1", **options)
    if spec.get("drop_empty"):
        df = df.dropna(axis=1, how="all").dropna(axis=0, how="all")
    return df


# --- The fixed rules, one small function each ---


def missing_facts(df: pd.DataFrame) -> list[dict]:
    counts = df.isna().sum()
    facts = [
        {"column": col, "count": int(n), "pct": round(100 * n / len(df), 2)}
        for col, n in counts.items() if n > 0
    ]
    return sorted(facts, key=lambda f: -f["pct"])[:MAX_LISTED]


def id_columns(df: pd.DataFrame, min_rows: int) -> list[str]:
    """All-unique whole-number or text columns with no gaps: row labels, not measurements."""
    if len(df) < min_rows:
        return []
    found = []
    for col in df.columns:
        s = df[col]
        if s.isna().any() or s.nunique() != len(df):
            continue
        if pd.api.types.is_integer_dtype(s) or pd.api.types.is_object_dtype(s) or pd.api.types.is_string_dtype(s):
            found.append(col)
    return found


def numeric_columns(df: pd.DataFrame, skip: list[str]) -> list[str]:
    return [
        c for c in df.columns
        if c not in skip and pd.api.types.is_numeric_dtype(df[c]) and not pd.api.types.is_bool_dtype(df[c])
    ]


def correlation_facts(df: pd.DataFrame, columns: list[str], over: float) -> list[dict]:
    if len(columns) < 2:
        return []
    matrix = df[columns].corr(method="pearson", min_periods=10)
    facts = []
    for i, a in enumerate(columns):
        for b in columns[i + 1:]:
            r = matrix.loc[a, b]
            if pd.notna(r) and abs(r) > over:
                facts.append({"columns": [a, b], "r": round(float(r), 4)})
    return sorted(facts, key=lambda f: -abs(f["r"]))[:MAX_LISTED]


def skew_facts(df: pd.DataFrame, columns: list[str], over: float, min_distinct: int) -> list[dict]:
    facts = []
    for col in columns:
        s = df[col].dropna()
        if s.nunique() < min_distinct:
            continue
        skew = s.skew()
        if pd.notna(skew) and abs(skew) > over:
            facts.append({"column": col, "skew": round(float(skew), 3)})
    return sorted(facts, key=lambda f: -abs(f["skew"]))[:MAX_LISTED]


def target_facts(df: pd.DataFrame, target: str | None, problem: str | None) -> dict | None:
    if not target:
        return None
    if target not in df.columns:
        raise KeyError_(f"target '{target}' is not a column")
    s = df[target].dropna()
    facts: dict = {"column": target, "problem": problem, "missing": int(df[target].isna().sum())}
    if problem == "classification":
        shares = s.astype(str).value_counts(normalize=True)
        facts["classes"] = {k: round(float(v), 4) for k, v in shares.items()}
        facts["minority_share"] = round(float(shares.min()), 4)
    else:
        facts.update(
            mean=round(float(s.mean()), 4),
            median=round(float(s.median()), 4),
            min=round(float(s.min()), 4),
            max=round(float(s.max()), 4),
            skew=round(float(s.skew()), 3),
        )
    return facts


# --- Documented quirks: each is checked on the file before it becomes a must-find ---


def check_known(df: pd.DataFrame, quirk: dict) -> str:
    """Return the measured evidence for a documented quirk; raise if the file does not show it."""
    missing_cols = [c for c in quirk["columns"] if c not in df.columns]
    if missing_cols:
        raise KeyError_(f"documented columns not in the file: {missing_cols}")
    kind, cols = quirk["kind"], quirk["columns"]

    if kind == "placeholder_missing":
        counts = {}
        for c in cols:
            n = int(df[c].isna().sum()) or int((df[c].astype(str).str.strip() == "unknown").sum())
            if n == 0:
                raise KeyError_(f"'{c}' shows no missing values, though its documentation says it has")
            counts[c] = n
        return ", ".join(f"{c}: {n}" for c, n in counts.items())

    if kind == "leak" and len(cols) == 3 and quirk["statement"].startswith(f"{cols[2]} is {cols[0]} + {cols[1]}"):
        exact = int((df[cols[0]] + df[cols[1]] == df[cols[2]]).sum())
        if exact != len(df):
            raise KeyError_(f"{cols[0]} + {cols[1]} = {cols[2]} on only {exact} of {len(df)} rows")
        return f"{cols[0]} + {cols[1]} = {cols[2]} on all {len(df)} rows"

    if kind == "leak":
        target = cols[-1]
        return ", ".join(f"r({c}, {target}) = {df[c].corr(df[target]):.3f}" for c in cols[:-1])

    if kind == "skewed_target":
        s = df[cols[0]]
        return f"skew {s.skew():.2f}; {100 * (s == 0).mean():.1f}% of rows are 0"

    if kind == "cancellations":
        cancelled = df[cols[0]].astype(str).str.upper().str.startswith("C")
        if not cancelled.any():
            raise KeyError_("no invoice codes start with C")
        negative = int((df.loc[cancelled, cols[1]] < 0).sum())
        return f"{int(cancelled.sum())} cancelled lines, {negative} with negative quantity"

    if kind == "not_predictive":
        return f"{len(cols)} label columns"

    raise KeyError_(f"unknown quirk kind '{kind}'")


# --- Putting a key together ---


def make_key(dataset: dict, rules: dict, data_dir: Path = dl.DATA_DIR) -> dict:
    slug = dataset["slug"]
    spec = rules["read"][slug]
    path = dl.saved_path(dataset, data_dir)
    key: dict = {
        "slug": slug,
        "name": dataset["name"],
        "file": path.name,
        "file_sha256": dataset["file_sha256"],
        "expect": dataset.get("expect", "analysed"),
        "rules": rules["rules"],
    }
    if spec.get("skip"):
        key["bytes"] = path.stat().st_size
        key["must_find"] = []
        return key

    r = rules["rules"]
    df = read_dataset(path, spec)
    codes = spec.get("codes", [])
    unknown = [c for c in codes if c not in df.columns]
    if unknown:
        raise KeyError_(f"code columns not in the file: {unknown}")
    ids = [c for c in id_columns(df, r["id_min_rows"]) if c not in codes]
    numeric = numeric_columns(df, skip=ids + codes)
    key.update(
        rows=len(df),
        columns=len(df.columns),
        column_names=[str(c) for c in df.columns],
        target=target_facts(df, dataset.get("target"), dataset.get("problem")),
        missing=missing_facts(df),
        code_columns=codes,
        id_columns=ids,
        correlations=correlation_facts(df, numeric, r["correlation_abs_over"]),
        skewed=skew_facts(df, numeric, r["skew_abs_over"], r["skew_min_distinct"]),
    )
    key["must_find"] = must_find(key, rules.get("known", {}).get(slug, []), df, r)
    return key


def must_find(key: dict, known: list[dict], df: pd.DataFrame, r: dict) -> list[dict]:
    """The facts a good report must mention: the largest few from each rule, then the documented quirks."""
    cap = r["must_find_per_kind"]
    items: list[dict] = []

    def add(kind, columns, statement, value, source):
        items.append({"id": f"{kind}-{len(items) + 1}", "kind": kind, "columns": columns,
                      "statement": statement, "value": value, "source": source})

    for f in [f for f in key["missing"] if f["pct"] > r["missing_pct_over"]][:cap]:
        add("missing", [f["column"]], f"{f['column']} is {f['pct']}% missing", f["pct"], "rule:missing_pct_over")
    for f in key["correlations"][:cap]:
        a, b = f["columns"]
        add("correlation", [a, b], f"{a} and {b} move together (r = {f['r']})", f["r"], "rule:correlation_abs_over")
    for f in key["skewed"][:cap]:
        add("skew", [f["column"]], f"{f['column']} has a long tail (skew {f['skew']})", f["skew"], "rule:skew_abs_over")
    target = key["target"]
    if target and target["problem"] == "classification" and target["minority_share"] < r["minority_share_under"]:
        share = target["minority_share"]
        add("imbalance", [target["column"]], f"the rarest {target['column']} class is {100 * share:.1f}% of rows",
            share, "rule:minority_share_under")
    for col in key["id_columns"][:cap]:
        add("id", [col], f"{col} is a row identifier, not a predictor", None, "rule:id_min_rows")
    for quirk in known:
        add(quirk["kind"], quirk["columns"], quirk["statement"], check_known(df, quirk), quirk["source"])
    return items


def to_json(key: dict) -> str:
    def plain(o):
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            return float(o)
        raise TypeError(type(o))
    return json.dumps(key, indent=2, ensure_ascii=False, default=plain) + "\n"


def main(argv: list[str] | None = None) -> int:
    only = set(argv if argv is not None else sys.argv[1:])
    rules = load_rules()
    datasets = [d for d in dl.load_manifest() if not only or d["slug"] in only]
    missing_rules = [d["slug"] for d in datasets if d["slug"] not in rules["read"]]
    if missing_rules:
        print(f"FAIL  no reading rule in key_rules.yaml for: {missing_rules}")
        return 1

    KEYS_DIR.mkdir(exist_ok=True)
    problems = 0
    for d in datasets:
        try:
            dl.prepare(d, offline=True)  # the file must be the exact one the key describes
            key = make_key(d, rules)
            (KEYS_DIR / f"{d['slug']}.json").write_text(to_json(key), encoding="utf-8")
            shape = f"{key['rows']:>7} rows x {key['columns']:>3} cols" if "rows" in key else "  (refusal check)        "
            print(f"PASS  {d['slug']:<22} {shape}  {len(key['must_find'])} must-find")
        except (KeyError_, dl.DatasetError, OSError, ValueError) as error:
            problems += 1
            print(f"FAIL  {d['slug']:<22} {error}")
    print(f"\n{len(datasets) - problems} of {len(datasets)} answer keys written to eval/answer_keys/")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
