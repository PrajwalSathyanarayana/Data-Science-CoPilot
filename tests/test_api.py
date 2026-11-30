"""Tests for the API: upload checks, background jobs, status, signed downloads and the report store.

A fake Claude client and a temporary reports folder are used, so nothing calls the real API or touches reports/.
"""
import asyncio
import json
import os
import time

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from backend.agents.orchestrator import run_analysis
from backend.app import create_app
from backend.models import AnalyzeConfig, JobRecord
from backend.utils.file_handler import load_file
from backend.models import LLMResponse
from backend.utils.job_runner import UNEXPECTED_ERROR, JobRunner, ServerBusyError
from backend.utils.metrics_log import MetricsLog, call_cost_usd
from backend.utils.report_store import INTERRUPTED_MESSAGE, ReportStore, is_report_id, new_report_id, utc_now
from backend.utils.signed_links import check_link, signed_link
from backend.utils.upload_limit import UploadSizeLimit
from tests.llm_fakes import ScriptedClient, answer, make_response

WEATHER_ANSWER = dict(
    rationale="Storm warnings are rare (4.1%), so the imbalance matters most.",
    focus_columns=["storm_warning", "rainfall_mm", "observed_on"],
    suggested_target="storm_warning",
    flag_order=[1, 3, 2],
)
WEATHER = open("tests/sample_data/weather_ddmm.csv", "rb").read()


@pytest.fixture
def store(tmp_path):
    return ReportStore(str(tmp_path))


def metrics_for(store):
    return MetricsLog(os.path.join(store.root, "metrics", "runs.jsonl"))


# What the insight writer says for the weather file in the tests that check it: one insight using the class-balance
# fact, then the screener's "nothing to remove", then the critic's "every insight is fine"
WEATHER_INSIGHTS = [
    answer(insights=[{
        "category": "target_and_modelling",
        "headline": "Storm warnings are rare: {F1.2} of {F1.3} days have one.",
        "detail": "storm_warning: minority class 'yes' is {F1.1} of rows.",
        "charts": [],
    }]),
    answer(flagged=[]),
    answer(reviews=[]),
]
INSIGHT_DECLINED = make_response("", stop_reason="refusal")
SUGGESTIONS_DECLINED = make_response("", stop_reason="refusal")


def make_client(store, answers=1, max_upload_bytes=None, queue_max=10, insights=None, suggestions=None):
    """An app with a fake Claude: per upload, the planner's answer, then the insight writer declining
    (so the report uses the tools' own lines) unless `insights` scripts its answers (and the critic's), then
    the suggestions: declined (Python's basics) unless `suggestions` scripts them."""
    per_upload = [answer(**WEATHER_ANSWER), *(insights or [INSIGHT_DECLINED]), *(suggestions or [SUGGESTIONS_DECLINED])]
    client = ScriptedClient(per_upload * answers)
    runner = JobRunner(store, client=client, queue_max=queue_max, metrics=metrics_for(store))
    kwargs = {} if max_upload_bytes is None else {"max_upload_bytes": max_upload_bytes}
    return TestClient(create_app(store, runner, **kwargs)), runner


def upload(client, data=WEATHER, name="weather_ddmm.csv", config=None):
    return client.post("/api/analyze", files={"file": (name, data)}, data={"config": json.dumps(config or {})})


def full(store, status):
    """The full results saved on the server (analysis.json): the internals the website never receives."""
    return store.load_analysis(status["report_id"])


def finished_status(client, runner, report_id):
    assert runner.wait_idle(60)
    return client.get(f"/api/status/{report_id}").json()


# --- a normal upload ---

def test_upload_answers_at_once_and_the_job_finishes(store):
    client, runner = make_client(store)
    with client:
        response = upload(client, config={"date_dayfirst": True})
        assert response.status_code == 202
        report_id = response.json()["report_id"]
        assert is_report_id(report_id)
        assert response.json()["status_url"] == f"/api/status/{report_id}"

        status = finished_status(client, runner, report_id)
    assert (status["status"], status["step"], status["error"]) == ("done", "done", None)
    assert [t["tool_name"] for t in full(store, status)["tool_results"]] == [
        "dataset_inspector", "missing_value_analyzer", "outlier_analyzer", "correlation_analyzer",
        "visualization_analyzer", "notebook_generator",
    ]
    assert status["result"]["plan"]["target_column"] == "storm_warning"
    assert set(status["downloads"]) == {"notebook.ipynb", "report.pdf"}  # analysis.json stays on the server
    assert "owner" not in status


def test_finished_job_holds_checked_insights(store):
    client, runner = make_client(store, insights=WEATHER_INSIGHTS)
    with client:
        report_id = upload(client).json()["report_id"]
        status = finished_status(client, runner, report_id)
    insights = full(store, status)["insights"]
    assert insights["source"] == "llm"
    (only,) = insights["insights"]
    assert only["headline"] == "Storm warnings are rare: 14 of 340 days have one."  # numbers filled in by Python
    assert only["fact_ids"] == ["F1"] and only["key_finding"] is True
    assert insights["stats"]["screening"] == "done"
    with open(os.path.join(store.folder(report_id), "analysis.json"), encoding="utf-8") as handle:
        assert json.load(handle)["insights"]["insights"][0]["fact_ids"] == ["F1"]
    with open(os.path.join(store.folder(report_id), "notebook.ipynb"), encoding="utf-8") as handle:
        notebook = handle.read()
    assert "Storm warnings are rare: 14 of 340 days have one." in notebook  # the final insights reach the notebook
    assert "## What to test next" in notebook and "## Models to try" in notebook


def test_the_review_rewords_an_insight_and_the_new_wording_is_screened(store):
    review = answer(reviews=[{"number": 1, "problem": "unclear", "reason": "say what it means",
                              "headline": "Storm warnings are rare: only {F1.2} of {F1.3} days have one, so a model must not just say no."}])
    scripted = [*WEATHER_INSIGHTS[:2], review, answer(reviews=[]), answer(flagged=[])]
    client, runner = make_client(store, insights=scripted)
    with client:
        status = finished_status(client, runner, upload(client).json()["report_id"])
    result = full(store, status)
    (only,) = result["insights"]["insights"]
    assert only["headline"] == "Storm warnings are rare: only 14 of 340 days have one, so a model must not just say no."
    critic = result["critic"]
    assert critic["status"] == "done" and critic["stats"]["reworded"] == 1 and critic["from_numbers"] == [1]
    assert "insights" not in critic  # the reviewed list lives in result["insights"] only
    assert critic["changes"][0]["before_headline"] == "Storm warnings are rare: 14 of 340 days have one."
    assert status["step"] == "done"


def test_a_review_that_removes_every_insight_gives_the_tools_lines(store):
    scripted = [*WEATHER_INSIGHTS[:2], answer(reviews=[{"number": 1, "problem": "filler"}])]
    client, runner = make_client(store, insights=scripted)
    with client:
        status = finished_status(client, runner, upload(client).json()["report_id"])
    insights = full(store, status)["insights"]
    assert (insights["source"], insights["fallback_reason"]) == ("fallback", "every AI-written insight was removed by the review")
    assert insights["fallback_findings"]


def test_a_bug_in_the_review_keeps_the_writers_insights(store, monkeypatch):
    def broken(*args, **kwargs):
        raise KeyError("a bug")
    monkeypatch.setattr("backend.utils.job_runner.review_run_insights", broken)
    client, runner = make_client(store, insights=WEATHER_INSIGHTS[:2])
    with client:
        status = finished_status(client, runner, upload(client).json()["report_id"])
    assert status["status"] == "done"
    assert full(store, status)["insights"]["insights"][0]["headline"] == "Storm warnings are rare: 14 of 340 days have one."
    assert full(store, status)["critic"]["status"] == "skipped"


def test_finished_job_holds_hypotheses_and_real_models(store):
    reply = answer(
        hypotheses=[{"statement": "Storm days get more rain.", "how_to_check": "Compare rainfall_mm on storm and other days."}],
        models=[{"model": "LogisticRegression", "why": "Simple, with class weights for the rare storm days."},
                {"model": "MadeUpForest", "why": "Fast."}],
        readiness="ready",
    )
    # The made-up model is sent back once; the fix returns nothing, so it is dropped
    client, runner = make_client(store, suggestions=[reply, answer(models=[])])
    with client:
        status = finished_status(client, runner, upload(client, config={"hypothesis_count": 2, "model_rec_count": 2}).json()["report_id"])
    suggestions = full(store, status)["suggestions"]
    assert suggestions["section"] == "models" and suggestions["hypotheses_source"] == "llm"
    assert [m["class_name"] for m in suggestions["models"]] == ["LogisticRegression"]  # the made-up one was dropped
    assert suggestions["models"][0]["display_name"] == "Logistic regression"


def test_declined_suggestions_still_give_python_basics(store):
    client, runner = make_client(store)
    with client:
        status = finished_status(client, runner, upload(client).json()["report_id"])
    suggestions = full(store, status)["suggestions"]
    assert (suggestions["hypotheses_source"], suggestions["models_source"]) == ("fallback", "fallback")
    assert [m["class_name"] for m in suggestions["models"]] == ["LogisticRegression"]


def test_a_bug_in_the_suggestion_step_never_loses_the_report(store, monkeypatch):
    def broken(*args, **kwargs):
        raise KeyError("a bug")
    monkeypatch.setattr("backend.utils.job_runner.generate_suggestions", broken)
    client, runner = make_client(store)
    with client:
        status = finished_status(client, runner, upload(client).json()["report_id"])
    assert status["status"] == "done"
    assert full(store, status)["suggestions"]["fallback_reason"] == "the suggestion step failed unexpectedly"


def test_declined_insights_still_give_a_report_with_the_tools_lines(store):
    client, runner = make_client(store)
    with client:
        status = finished_status(client, runner, upload(client).json()["report_id"])
    assert status["status"] == "done"
    insights = full(store, status)["insights"]
    assert (insights["source"], insights["fallback_reason"]) == ("fallback", "the AI insight writer declined the request")
    assert any(f["text"].startswith("class imbalance in storm_warning") for f in insights["fallback_findings"])


def test_a_bug_in_the_insight_step_never_loses_the_report(store, monkeypatch):
    def broken(*args, **kwargs):
        raise KeyError("a bug")
    monkeypatch.setattr("backend.utils.job_runner.generate_insights", broken)
    client, runner = make_client(store)
    with client:
        status = finished_status(client, runner, upload(client).json()["report_id"])
    assert status["status"] == "done"
    assert full(store, status)["insights"]["fallback_reason"] == "the insight step failed unexpectedly"


def test_the_website_gets_the_public_report_and_none_of_the_internals(store):
    client, runner = make_client(store, insights=WEATHER_INSIGHTS)
    with client:
        status = finished_status(client, runner, upload(client).json()["report_id"])
    result = status["result"]
    assert result["findings_kind"] == "insights" and result["plan"]["target_column"] == "storm_warning"
    assert result["insights"][0]["headline"] == "Storm warnings are rare: 14 of 340 days have one."
    assert result["charts"] and result["pdf_available"] is True
    text = json.dumps(result)
    for hidden in ("llm_calls", "input_tokens", "cost_usd", "claude-", "fact_ids", "tagged_", "before_headline",
                   "fallback_reason", "first_try_valid", "step_timings_ms", "tool_results", "screening"):
        assert hidden not in text, hidden
    saved = full(store, status)  # all of it is still on the server
    assert saved["llm_calls"] and saved["insights"]["insights"][0]["fact_ids"] == ["F1"]


def test_saved_files_include_the_cleaned_upload(store):
    client, runner = make_client(store)
    with client:
        report_id = upload(client).json()["report_id"]
        finished_status(client, runner, report_id)
    assert sorted(os.listdir(store.folder(report_id))) == ["analysis.json", "job.json", "notebook.ipynb", "report.json", "report.pdf", "upload.parquet"]
    assert len(pd.read_parquet(os.path.join(store.folder(report_id), "upload.parquet"))) == len(load_file(WEATHER, "w.csv").df)


def test_capital_letter_extension_is_accepted(store):
    client, _ = make_client(store)
    with client:
        assert upload(client, name="WEATHER.CSV").status_code == 202


# --- upload checks ---

@pytest.mark.parametrize("name", ["data.txt", "data", "", "report.csv.exe"])
def test_unsupported_file_types_are_refused(store, name):
    client, _ = make_client(store, answers=0)
    with client:
        response = upload(client, name=name)
    assert response.status_code in (400, 422)  # an empty name is refused by the form parser itself


@pytest.mark.parametrize(
    "config, message",
    [
        ("not json", "not valid JSON"),
        ("[1, 2]", "must be a JSON object"),
        ('{"target_colum": "x"}', "target_colum: Extra inputs are not permitted"),
        ('{"hypothesis_count": 0}', "hypothesis_count"),
        ('{"analysis_depth": "full"}', "analysis_depth: Extra inputs are not permitted"),  # removed: always full
    ],
)
def test_bad_settings_are_refused_with_the_reason(store, config, message):
    client, _ = make_client(store, answers=0)
    with client:
        response = client.post("/api/analyze", files={"file": ("w.csv", WEATHER)}, data={"config": config})
    assert response.status_code == 400
    assert message in response.json()["detail"]


def test_empty_file_is_refused(store):
    client, _ = make_client(store, answers=0)
    with client:
        response = upload(client, data=b"")
    assert response.status_code == 400 and response.json()["detail"] == "The file is empty."


def test_too_large_by_its_stated_size_is_refused_before_reading(store):
    # Limit 1,000 bytes + 64 KB room for the form: a 100 KB upload is refused from its size header alone
    client, _ = make_client(store, answers=0, max_upload_bytes=1000)
    with client:
        response = upload(client, data=b"a,b\n" + b"1,2\n" * 25_000)
    assert response.status_code == 413


def test_too_large_while_reading_is_refused(store):
    # 5 KB passes the header check (under 1,000 + 64 KB) but the route stops counting at 1,000
    client, _ = make_client(store, answers=0, max_upload_bytes=1000)
    with client:
        response = upload(client, data=b"a,b\n" + b"1,2\n" * 1250)
    assert response.status_code == 413
    assert response.json()["detail"].startswith("The file is too large")


def test_invalid_size_header_is_refused():
    sent = []

    async def app(scope, receive, send):
        sent.append("reached the app")

    async def send(message):
        if message["type"] == "http.response.start":
            sent.append(message["status"])

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    guard = UploadSizeLimit(app, path="/api/analyze", max_body_bytes=100)
    scope = {"type": "http", "method": "POST", "path": "/api/analyze", "headers": [(b"content-length", b"12abc")]}
    asyncio.run(guard(scope, receive, send))
    assert sent == [400]


def test_busy_server_asks_to_try_again(store):
    client, _ = make_client(store, answers=0, queue_max=0)
    with client:
        response = upload(client)
    assert response.status_code == 503
    assert response.headers["retry-after"] == "30"


# --- failed jobs ---

def test_a_target_not_in_the_file_is_refused_before_any_job(store):
    client, runner = make_client(store, answers=0)
    with client:
        response = upload(client, config={"target_column": "nope"})
    assert response.status_code == 400
    assert response.json()["detail"] == "The column 'nope' can't be predicted: it isn't a column in this file."
    assert [n for n in os.listdir(store.root) if is_report_id(n)] == []  # no job folder was made


def test_a_target_that_cant_be_predicted_is_refused_with_the_reason(store):
    client, _ = make_client(store, answers=0)
    shop = open("tests/sample_data/shop_orders.csv", "rb").read()
    with client:
        response = upload(client, data=shop, name="shop_orders.csv", config={"target_column": "order_id"})
    assert response.status_code == 400
    assert response.json()["detail"] == (
        "The column 'order_id' can't be predicted: it looks like an ID (a different value in every row).")


def test_every_blocked_reason_reads_as_a_sentence(store):
    # The detail is "...: it <reason>.", so each reason must read after "it"
    client, _ = make_client(store, answers=0)
    shop = open("tests/sample_data/shop_orders.csv", "rb").read()
    with client:
        details = [upload(client, data=shop, name="shop_orders.csv", config={"target_column": c}).json()["detail"]
                   for c in ("order_id", "order_date", "notes", "gift_wrap")]
    assert [d.split(": it ", 1)[1] for d in details] == [
        "looks like an ID (a different value in every row).",
        "holds dates.",
        "holds text with 300 different values: free text or an ID.",
        "has only one value.",
    ]


def test_a_target_with_a_warning_is_allowed(store):
    client, runner = make_client(store, answers=1)
    shop = open("tests/sample_data/shop_orders.csv", "rb").read()
    with client:
        response = upload(client, data=shop, name="shop_orders.csv", config={"target_column": "loyalty_points"})
        assert response.status_code == 202
        runner.wait_idle(60)


def test_unreadable_file_is_refused_with_the_loaders_message(store):
    client, _ = make_client(store, answers=0)
    with client:
        response = upload(client, data=b"only,a,header\n")
    assert response.status_code == 400
    assert response.json()["detail"] and response.json()["detail"] != UNEXPECTED_ERROR


# --- the quick file check (POST /api/preview) ---

def preview(client, data, name):
    return client.post("/api/preview", files={"file": (name, data)})


def test_preview_lists_every_column_as_a_target_with_reasons(store):
    client, _ = make_client(store, answers=0)
    with client:
        body = preview(client, open("tests/sample_data/shop_orders.csv", "rb").read(), "shop_orders.csv").json()
    assert (body["rows"], body["columns"], body["questions"]) == (300, 18, [])
    levels = {t["column"]: t["level"] for t in body["targets"]}
    assert [c for c, level in levels.items() if level == "blocked"] == ["order_id", "order_date", "notes", "gift_wrap"]
    assert sorted(c for c, level in levels.items() if level == "warning") == [
        "basket_items", "delivery_days", "loyalty_points", "support_calls"]
    returned = next(t for t in body["targets"] if t["column"] == "returned")
    assert (returned["level"], returned["problem_type"]) == ("ok", "Classification")
    loyalty = next(t for t in body["targets"] if t["column"] == "loyalty_points")
    assert loyalty["warnings"] == ["missing in 280 of 300 rows (93.3%), so a model could only learn from 20 rows"]


def test_analysis_reuses_the_previewed_file(store):
    client, runner = make_client(store)
    with client:
        preview_id = preview(client, WEATHER, "weather_ddmm.csv").json()["preview_id"]
        response = client.post("/api/analyze", data={"preview_id": preview_id, "config": json.dumps({"date_dayfirst": True})})
        assert response.status_code == 202
        status = finished_status(client, runner, response.json()["report_id"])
    assert status["status"] == "done" and status["result"]["plan"]["target_column"] == "storm_warning"


def test_an_unknown_or_expired_preview_is_refused(store, monkeypatch):
    client, _ = make_client(store, answers=0)
    with client:
        assert client.post("/api/analyze", data={"preview_id": new_report_id()}).status_code == 404
        assert client.post("/api/analyze", data={"preview_id": "../../etc"}).status_code == 404
        preview_id = preview(client, WEATHER, "weather_ddmm.csv").json()["preview_id"]
        later = utc_now() + __import__("datetime").timedelta(hours=2)
        monkeypatch.setattr("backend.utils.report_store.utc_now", lambda: later)
        response = client.post("/api/analyze", data={"preview_id": preview_id})
    assert response.status_code == 404 and "expired" in response.json()["detail"]


def test_expired_previews_are_deleted(store, monkeypatch):
    client, _ = make_client(store, answers=0)
    with client:
        preview(client, WEATHER, "weather_ddmm.csv")
    later = utc_now() + __import__("datetime").timedelta(hours=2)
    monkeypatch.setattr("backend.utils.report_store.utc_now", lambda: later)
    assert store.delete_expired_previews() == 1
    assert os.listdir(os.path.join(store.root, "previews")) == []


def test_file_and_preview_id_are_not_both_accepted(store):
    client, _ = make_client(store, answers=0)
    with client:
        both = client.post("/api/analyze", files={"file": ("w.csv", WEATHER)}, data={"preview_id": new_report_id()})
        neither = client.post("/api/analyze", data={"config": "{}"})
    assert both.status_code == neither.status_code == 400
    assert both.json()["detail"] == "Send either the file or the preview_id from /api/preview, not both."


def test_preview_asks_about_day_month_order_only_when_the_dates_cant_tell(store):
    rows = "\n".join(f"0{d}/0{m}/2026,{d * m}" for d in range(1, 10) for m in range(1, 10))
    client, _ = make_client(store, answers=0)
    with client:
        ambiguous = preview(client, f"when,amount\n{rows}\n".encode(), "a.csv").json()
        clear = preview(client, WEATHER, "weather_ddmm.csv").json()
    (question,) = ambiguous["questions"]
    assert (question["kind"], question["setting"], question["options"]) == ("date_order", "date_dayfirst", ["day_first", "month_first"])
    assert question["columns"] == ["when"] and question["example"] == "01/01/2026"
    assert clear["questions"] == []


def test_preview_asks_which_unit_to_keep_for_mixed_units(store):
    temps = ["21C", "70F", "19C", "68F", "22C", "20C"] * 10
    data = "reading,site\n" + "\n".join(f"{t},{i % 3}" for i, t in enumerate(temps)) + "\n"
    client, _ = make_client(store, answers=0)
    with client:
        body = preview(client, data.encode(), "temps.csv").json()
    (question,) = body["questions"]
    assert (question["kind"], question["setting"]) == ("unit", "units.reading")
    assert question["options"] == ["C", "F"]


def test_preview_checks_type_size_and_unreadable_files(store):
    client, _ = make_client(store, answers=0, max_upload_bytes=1000)
    with client:
        assert preview(client, b"x", "notes.txt").status_code == 400
        assert preview(client, b"a,b\n" + b"1,2\n" * 500, "big.csv").status_code == 413
        assert preview(client, b"only,a,header\n", "h.csv").status_code == 400


def test_unexpected_errors_never_reach_the_user(store, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("internal detail C:\\secret\\path")

    monkeypatch.setattr("backend.utils.job_runner.run_analysis", broken)
    client, runner = make_client(store, answers=0)
    with client:
        report_id = upload(client).json()["report_id"]
        status = finished_status(client, runner, report_id)
    assert status["error"] == UNEXPECTED_ERROR


def test_restart_marks_unfinished_jobs_as_interrupted(store):
    for status in ("queued", "running", "done"):
        store.save_job(JobRecord(report_id=new_report_id(), status=status, step="x", dataset_name="d.csv", created_at=utc_now()))
    client, _ = make_client(store, answers=0)
    with client:  # starting the app runs the check
        pass
    jobs = [store.load_job(name) for name in os.listdir(store.root)]
    assert sorted(job.status for job in jobs) == ["done", "failed", "failed"]
    assert all(job.error == INTERRUPTED_MESSAGE for job in jobs if job.status == "failed")


# --- status ---

@pytest.mark.parametrize("report_id", ["0" * 32, "not-an-id", "..", "A" * 32])
def test_unknown_or_malformed_report_ids_get_404(store, report_id):
    client, _ = make_client(store, answers=0)
    with client:
        assert client.get(f"/api/status/{report_id}").status_code == 404


# --- downloads ---

@pytest.fixture
def finished_report(store):
    client, runner = make_client(store)
    with client:
        report_id = upload(client).json()["report_id"]
        status = finished_status(client, runner, report_id)
        yield client, report_id, status["downloads"]


def test_signed_link_downloads_the_file(finished_report):
    client, _, downloads = finished_report
    response = client.get(downloads["report.pdf"])
    assert response.status_code == 200 and response.content.startswith(b"%PDF")


def test_link_without_signature_is_refused(finished_report):
    client, report_id, _ = finished_report
    assert client.get(f"/api/download/{report_id}/report.pdf").status_code == 403


def test_link_for_another_file_is_refused(finished_report):
    client, _, downloads = finished_report
    assert client.get(downloads["notebook.ipynb"].replace("notebook.ipynb", "report.pdf")).status_code == 403


def test_expired_link_says_so(finished_report):
    client, report_id, _ = finished_report
    old = signed_link(report_id, "report.pdf", now=time.time() - 7200)
    response = client.get(old)
    assert response.status_code == 410 and "expired" in response.json()["detail"]


@pytest.mark.parametrize("filename", ["analysis.json", "report.json", "job.json", "upload.parquet", ".env"])
def test_signed_links_to_files_not_on_the_list_get_404(finished_report, filename):
    client, report_id, _ = finished_report
    assert client.get(signed_link(report_id, filename)).status_code == 404


# --- pieces on their own ---

def test_signature_checks():
    now = 1_000_000.0
    link = signed_link("a" * 32, "report.pdf", now=now)
    expires = int(link.split("expires=")[1].split("&")[0])
    sig = link.split("sig=")[1]
    assert check_link("a" * 32, "report.pdf", expires, sig, now=now) == "ok"
    assert check_link("b" * 32, "report.pdf", expires, sig, now=now) == "invalid"
    assert check_link("a" * 32, "report.pdf", expires + 1, sig, now=now) == "invalid"
    assert check_link("a" * 32, "report.pdf", expires, sig, now=expires + 1) == "expired"
    assert check_link("a" * 32, "report.pdf", None, sig) == "invalid"


@pytest.mark.parametrize("bad", ["..", "../x", "A" * 32, "a" * 31, "a" * 33, ""])
def test_store_refuses_anything_but_our_ids(store, bad):
    with pytest.raises(ValueError):
        store.folder(bad)
    assert store.file_path(bad, "report.pdf") is None


def _job(report_id, step="running"):
    return JobRecord(report_id=report_id, status="running", step=step, dataset_name="w.csv", created_at=utc_now())


def test_reading_the_status_while_the_job_saves_never_fails(store):
    # On Windows a file open for reading can't be replaced; status requests read job.json while the job rewrites it
    import threading
    report_id = new_report_id()
    store.save_job(_job(report_id))
    errors = []

    def keep_saving():
        try:
            for n in range(300):
                store.save_job(_job(report_id, step=f"step {n}"))
        except Exception as exc:  # noqa: BLE001 - the test reports whatever went wrong
            errors.append(exc)

    writer = threading.Thread(target=keep_saving)
    writer.start()
    while writer.is_alive():
        assert store.load_job(report_id) is not None
    writer.join()
    assert errors == []
    assert store.load_job(report_id).step == "step 299"


def test_a_file_held_open_elsewhere_is_replaced_once_it_is_free(store, monkeypatch):
    real_replace, calls = os.replace, []

    def busy_twice(src, dst):
        calls.append(dst)
        if len(calls) <= 2:
            raise PermissionError("held open by a virus scanner")
        real_replace(src, dst)

    monkeypatch.setattr("backend.utils.report_store.os.replace", busy_twice)
    report_id = new_report_id()
    store.save_job(_job(report_id))
    assert len(calls) == 3 and store.load_job(report_id).status == "running"


def test_a_file_that_stays_locked_still_fails_loudly(store, monkeypatch):
    def always_busy(src, dst):
        raise PermissionError("locked")

    monkeypatch.setattr("backend.utils.report_store.os.replace", always_busy)
    monkeypatch.setattr("backend.utils.report_store.time.sleep", lambda seconds: None)
    with pytest.raises(PermissionError):
        store.save_job(_job(new_report_id()))


def test_mixed_type_columns_are_saved_as_text(store):
    report_id = new_report_id()
    os.makedirs(store.folder(report_id))
    store.save_upload(report_id, pd.DataFrame({"mixed": [1, "a", 2.5]}))
    assert pd.read_parquet(os.path.join(store.folder(report_id), "upload.parquet"))["mixed"].tolist() == ["1", "a", "2.5"]


def test_runner_refuses_when_full(store):
    runner = JobRunner(store, queue_max=0, metrics=metrics_for(store))
    with pytest.raises(ServerBusyError):
        runner.submit(WEATHER, "w.csv", AnalyzeConfig())
    runner.shutdown()


def test_progress_names_each_step():
    steps = []
    run_analysis(load_file(WEATHER, "w.csv"), client=ScriptedClient([answer(**WEATHER_ANSWER)]), progress=steps.append)
    assert steps == ["looking at the data", "planning the analysis", "running the analysis tools", "drawing the charts"]


# --- metrics log ---

def test_each_finished_job_writes_one_metrics_line(store):
    client, runner = make_client(store)
    with client:
        report_id = upload(client).json()["report_id"]
        finished_status(client, runner, report_id)
    (line,) = metrics_for(store).read()
    assert (line["report_id"], line["status"], line["failure"]) == (report_id, "done", None)
    assert line["file"] == {"type": "csv", "bytes": len(WEATHER), "rows": 340, "columns": 5}
    assert line["llm"]["calls"] == 1 and line["llm"]["input_tokens"] == 900  # the fake client's usage numbers
    assert line["llm"]["cost_usd"] == round((900 * 4 + 400 * 20) / 1_000_000, 6)
    assert line["planner"]["source"] == "planner" and line["planner"]["valid_first_try"] is True
    assert line["tools"] == {"ran": 6, "failed": [], "finished_early": False}
    assert 0 < line["tokens_est"]["summaries"] < line["tokens_est"]["payloads"]
    assert {"planner", "total", "insights", "critic"} <= set(line["step_timings_ms"])
    assert line["critic"]["status"] == "not_run"  # the tools' own lines aren't reviewed
    assert line["suggestions"]["models_source"] == "fallback" and line["suggestions"]["readiness"] == "ready"
    assert "suggestions" in line["step_timings_ms"]
    assert line["insights"]["source"] == "fallback" and line["insights"]["kept"] == 0
    assert line["insights"]["fallback_findings"] > 0


def test_metrics_count_the_insight_calls_and_their_cost(store):
    client, runner = make_client(store, insights=WEATHER_INSIGHTS)
    with client:
        finished_status(client, runner, upload(client).json()["report_id"])
    (line,) = metrics_for(store).read()
    assert line["llm"]["calls"] == 4  # planner, insight writer, screener, critic
    assert line["critic"]["status"] == "done" and line["critic"]["reviewed"] == 1
    assert line["insights"]["kept"] == 1 and line["insights"]["first_try_valid"] == 1


def test_metrics_line_holds_no_file_name_or_column_names(store):
    client, runner = make_client(store)
    with client:
        report_id = upload(client, name="secret_customers.csv").json()["report_id"]
        finished_status(client, runner, report_id)
    text = json.dumps(metrics_for(store).read())
    assert "secret_customers" not in text
    assert not any(name in text for name in ("storm_warning", "rainfall_mm", "observed_on"))


def test_refused_uploads_start_no_job_and_log_nothing(store):
    client, runner = make_client(store, answers=0)
    with client:
        upload(client, data=b"only,a,header\n")
        upload(client, config={"target_column": "nope"})
        runner.wait_idle(60)
    assert metrics_for(store).read() == []  # refused before queueing: nothing ran, nothing was spent


def test_cost_uses_the_answering_models_price():
    call = LLMResponse(text="", agent="planner", model="claude-opus-5-5", stop_reason="end_turn",
                       input_tokens=1259, output_tokens=547, latency_ms=6449)
    assert call_cost_usd(call) == pytest.approx(0.015976)  # the first live planner call
    assert call_cost_usd(call.model_copy(update={"model": "claude-unknown"})) is None


def test_a_failed_metrics_write_never_fails_the_job(tmp_path):
    blocked = tmp_path / "a_file"
    blocked.write_text("x")
    MetricsLog(str(blocked / "runs.jsonl")).write({"report_id": "x"})  # its folder is a file: logged, not raised
