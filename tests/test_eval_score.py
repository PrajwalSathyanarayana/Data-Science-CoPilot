"""Tests for eval/score.py: the matching rule, and a whole run scored from a small folder built here."""

import json

from eval import score as S


# --- The matching rule ---


def test_a_fact_needs_its_column_and_words_of_its_kind():
    assert S.mentions("Cabin is missing for 77% of passengers", "missing", ["Cabin"])
    assert not S.mentions("Cabin has many distinct values", "missing", ["Cabin"])  # right column, wrong kind
    assert not S.mentions("Age is missing for 20% of rows", "missing", ["Cabin"])  # right kind, wrong column


def test_column_names_match_with_spaces_or_dashes():
    assert S.mentions("Native country has 583 gaps", "missing", ["native-country"])
    assert S.mentions("Y house price of unit area has a long tail", "skew", ["Y house price of unit area"])


def test_a_correlation_needs_both_columns():
    assert S.mentions("temp and atemp move together (r = 0.99)", "correlation", ["temp", "atemp"])
    assert not S.mentions("temp is strongly correlated with the target", "correlation", ["temp", "atemp"])


def test_duplicate_rows_need_no_column():
    assert S.mentions("65 rows appear twice in the file", "duplicate_rows", [])


def test_whole_file_statements_count_only_when_they_name_no_column():
    key = {"must_find": [], "missing": [{"column": "sex", "count": 11, "pct": 3.2}], "correlations": [],
           "skewed": [], "id_columns": [], "target": None, "column_names": ["sex", "island"]}
    assert S.is_real({"text": "5 of 9 columns have gaps"}, key, None)
    assert not S.is_real({"text": "island has gaps"}, key, None)  # names a column without missing values
    assert S.is_real({"text": "sex: 11 missing (3.2%)"}, key, None)


# --- A whole run ---


def key(slug, target="y", problem="classification", must=None):
    return {"slug": slug, "rows": 100, "missing": [{"column": "age", "count": 10, "pct": 10.0}],
            "correlations": [], "skewed": [], "id_columns": [], "column_names": ["age", "y"],
            "target": {"column": target, "problem": problem, "minority_share": 0.3} if target else None,
            "must_find": must if must is not None else [
                {"id": "missing-1", "kind": "missing", "columns": ["age"], "statement": "", "value": 10}]}


def write_report(reports, report_id, insights, rows=100, missing=10):
    folder = reports / report_id
    folder.mkdir(parents=True)
    report = {"insights": [{"headline": h, "detail": "", "category": "data_quality"} for h in insights],
              "findings": [], "plan": {"flags": []}, "suggestions": {"readiness": {"reasons": [], "cautions": []}}}
    analysis = {"loading_notes": [], "unit_notes": [], "tool_results": [
        {"tool_name": "dataset_inspector", "success": True, "payload": {"shape": {"rows": rows}}},
        {"tool_name": "missing_value_analyzer", "success": True,
         "payload": {"columns": [{"name": "age", "missing": missing, "placeholders": 0}]}}]}
    (folder / "report.json").write_text(json.dumps(report), encoding="utf-8")
    (folder / "analysis.json").write_text(json.dumps(analysis), encoding="utf-8")


def test_a_small_run_is_scored_end_to_end(tmp_path, monkeypatch):
    keys, fault_keys, run_dir = tmp_path / "keys", tmp_path / "fkeys", tmp_path / "run"
    keys.mkdir(), fault_keys.mkdir()
    for slug in ("titanic", "iris", "household-power"):
        (keys / f"{slug}.json").write_text(json.dumps(key(slug)), encoding="utf-8")
    (fault_keys / "fault-09-student-duplicates.json").write_text(json.dumps({
        "source": "iris", "planted": {"kind": "duplicate_rows", "columns": [], "strata_checks_for_it": False}}),
        encoding="utf-8")
    monkeypatch.setattr(S.dl, "load_manifest", lambda: [
        {"slug": s, "problem": "classification"} for s in ("titanic", "iris", "household-power")])

    write_report(run_dir / "reports", "r1", ["age is missing for 10% of rows"])
    write_report(run_dir / "reports", "r2", ["Nothing unusual here"], rows=99)
    write_report(run_dir / "reports", "r3", ["12 rows appear twice", "age has gaps in 10% of rows"])
    uploads = [
        {"name": "titanic", "group": "clean", "status": "done", "as_expected": True, "report_id": "r1",
         "suggested_target": "y", "problem_type": "classification", "seconds": 10, "cost_usd": 0.2},
        {"name": "iris", "group": "clean", "status": "done", "as_expected": True, "report_id": "r2",
         "suggested_target": "other", "problem_type": "regression", "seconds": 20, "cost_usd": 0.4},
        {"name": "household-power", "group": "clean", "status": "refused", "as_expected": True, "seconds": 0},
        {"name": "fault-09-student-duplicates", "group": "fault", "status": "done", "as_expected": True,
         "report_id": "r3", "suggested_target": "y", "problem_type": "classification", "seconds": 30,
         "cost_usd": 0.3},
    ]
    run_dir.mkdir(exist_ok=True)
    (run_dir / "run.json").write_text(json.dumps({"mode": "dry", "commit": "abc", "uploads": uploads}),
                                      encoding="utf-8")

    s = S.score_run(run_dir, keys, fault_keys)["summary"]
    assert s["analysed"] == {"n": 2, "of": 2, "pct": 100.0}
    assert s["refusal_as_expected"] is True
    assert s["reading_rows"]["n"] == 1  # iris read 99 rows of 100
    assert s["target"] == {"n": 1, "of": 2, "pct": 50.0}
    assert s["problem_type"]["n"] == 1
    assert s["must_find_recall"] == {"n": 1, "of": 2, "pct": 50.0}
    assert s["detection"]["recall"]["n"] == 1
    assert s["detection"]["precision"] == {"n": 2, "of": 2, "pct": 100.0}
    assert s["cost_usd"]["total"] == 0.9


def test_names_are_compared_the_way_strata_tidies_them():
    assert S.same_name("survived", "Survived")
    assert S.same_name("native country", "native-country")
    assert not S.same_name(None, "Survived")
    report_names = {"payload": {"columns": [{"name": "age", "missing": 177, "placeholders": 0}]}}
    analysis = {"tool_results": [
        {"tool_name": "dataset_inspector", "success": True, "payload": {"shape": {"rows": 891}}},
        {"tool_name": "missing_value_analyzer", "success": True, **report_names}]}
    key = {"rows": 891, "missing": [{"column": "Age", "count": 177, "pct": 19.87}]}
    assert S.reading_score(key, analysis)["missing_match"] == 1


# --- Claude's reports ---

CLAUDE_REPORT = """## Target and problem type
The column to predict is **Survived**, so this is **binary classification**.

## What is worth knowing

**Cabin is mostly empty.** 687 of 891 missing (77.1%).

**Fare is skewed** (skewness 4.79).

## Hypotheses to test
1. Women survived more often.
2. Class mattered.
"""


def test_a_markdown_report_splits_into_paragraphs_and_list_lines():
    texts = [i["text"] for i in S.markdown_items(CLAUDE_REPORT)]
    assert "1. Women survived more often." in texts and "2. Class mattered." in texts
    assert any(t.startswith("**Cabin is mostly empty.**") for t in texts)
    assert not any(t.startswith("##") for t in texts)  # headings are not statements


def test_claude_s_target_and_problem_type_are_read_from_its_section():
    key = {"target": {"column": "Survived"}, "problem": "classification"}
    assert S.claude_target(S.target_section(CLAUDE_REPORT), key) == (True, True)
    assert S.claude_target("Predict Pclass, a regression or a classification", key) == (False, False)  # two types
