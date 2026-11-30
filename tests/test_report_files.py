"""Tests for where finished reports are kept: the requests to Supabase Storage (offline), and the whole flow with
remote storage: the page from report.json, downloads never including analysis.json, the working folder and
upload removed, and reports cut off by a restart failed and refunded."""
import json
import os
from datetime import datetime, timezone

import httpx2 as httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.db import FakeDatabase, ReportRecord
from backend.utils.accounts import Accounts, FakeAuthenticator, Identity
from backend.utils.job_runner import JobRunner
from backend.utils.metrics_log import MetricsLog
from backend.utils.notifier import RecordingNotifier
from backend.utils.report_files import PUBLIC_FILE, StorageError, SupabaseFiles
from backend.utils.report_store import ANALYSIS_FILE, ReportStore
from tests.llm_fakes import ScriptedClient, answer, make_response
from tests.test_api import WEATHER, WEATHER_ANSWER

URL = "https://proj.supabase.co"
RID = "c" * 32
NOW = datetime(2026, 11, 29, 15, tzinfo=timezone.utc)


class FakeStorage:
    """Stands in for Supabase Storage: keeps uploaded objects, signs links, answers reads."""

    def __init__(self):
        self.objects, self.requests, self.fail_uploads = {}, [], False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path.removeprefix("/storage/v1/object/")
        if request.method == "POST" and path.startswith("sign/reports/"):
            name = path.removeprefix("sign/reports/")
            if name not in self.objects:
                return httpx.Response(400, json={"error": "not_found"})
            return httpx.Response(200, json={"signedURL": f"/object/sign/reports/{name}?token=t"})
        if request.method == "POST" and path.startswith("reports/"):
            if self.fail_uploads:
                return httpx.Response(500, json={})
            self.objects[path.removeprefix("reports/")] = request.content
            return httpx.Response(200, json={"Key": path})
        if request.method == "GET" and path.startswith("authenticated/reports/"):
            name = path.removeprefix("authenticated/reports/")
            if name not in self.objects:
                return httpx.Response(400, json={"error": "not_found"})
            return httpx.Response(200, content=self.objects[name])
        if request.method == "DELETE" and path == "reports":
            gone = [name for name in json.loads(request.content)["prefixes"] if self.objects.pop(name, None) is not None]
            return httpx.Response(200, json=[{"name": name} for name in gone])
        return httpx.Response(404, json={})


def remote(tmp_path, storage):
    store = ReportStore(str(tmp_path))
    return store, SupabaseFiles(URL, "sb_secret_test", store, client=httpx.Client(transport=httpx.MockTransport(storage)))


def write_report(store, names=("report.json", "report.pdf", "notebook.ipynb", "analysis.json")):
    os.makedirs(store.folder(RID), exist_ok=True)
    for name in names:
        with open(os.path.join(store.folder(RID), name), "w", encoding="utf-8") as handle:
            handle.write(json.dumps({"file": name}))


# ---------------------------------------------------------------------------
# The requests to Supabase Storage
# ---------------------------------------------------------------------------

def test_analysis_json_has_its_own_folder():
    assert SupabaseFiles.path(RID, "report.pdf") == f"{RID}/report.pdf"
    assert SupabaseFiles.path(RID, ANALYSIS_FILE) == f"internal/{RID}/analysis.json"
    for bad_id, name in [("../x", "report.pdf"), (RID, "job.json"), (RID, "upload.parquet"), (RID, "../.env")]:
        with pytest.raises(ValueError):
            SupabaseFiles.path(bad_id, name)


def test_publishing_uploads_each_file_with_its_type(tmp_path):
    storage = FakeStorage()
    store, files = remote(tmp_path, storage)
    write_report(store, names=("report.json", "notebook.ipynb", "analysis.json"))  # the PDF couldn't be made
    files.publish(RID)
    assert sorted(storage.objects) == sorted([f"internal/{RID}/analysis.json", f"{RID}/notebook.ipynb", f"{RID}/report.json"])
    upload = storage.requests[0]
    assert upload.headers["apikey"] == "sb_secret_test" and upload.headers["x-upsert"] == "true"
    assert upload.headers["content-type"] == "application/json"


def test_a_failed_upload_fails_the_publish(tmp_path):
    storage = FakeStorage()
    storage.fail_uploads = True
    store, files = remote(tmp_path, storage)
    write_report(store)
    with pytest.raises(StorageError, match="500"):
        files.publish(RID)


def test_download_links_are_only_for_the_downloads(tmp_path):
    storage = FakeStorage()
    store, files = remote(tmp_path, storage)
    write_report(store, names=("report.json", "notebook.ipynb", "analysis.json"))
    files.publish(RID)
    links = files.download_links(RID)
    assert links == {"notebook.ipynb": f"{URL}/storage/v1/object/sign/reports/{RID}/notebook.ipynb?token=t&download=notebook.ipynb"}
    signed = [r.url.path for r in storage.requests if "/sign/" in r.url.path]
    assert all("analysis" not in path and PUBLIC_FILE not in path for path in signed)
    assert json.loads(storage.requests[-1].content) == {"expiresIn": 3600}


def test_reading_the_page_and_the_full_results(tmp_path):
    storage = FakeStorage()
    store, files = remote(tmp_path, storage)
    write_report(store)
    files.publish(RID)
    assert files.public_report(RID) == {"file": "report.json"}
    assert files.analysis(RID) == {"file": "analysis.json"}
    assert files.public_report("d" * 32) is None and files.public_report("not-an-id") is None


# ---------------------------------------------------------------------------
# The whole flow with remote storage
# ---------------------------------------------------------------------------

@pytest.fixture
def site(tmp_path):
    storage, db = FakeStorage(), FakeDatabase()
    store, files = remote(tmp_path, storage)
    accounts = Accounts(db, FakeAuthenticator({"t": Identity("user-priya", False)}), RecordingNotifier(), now=lambda: NOW)
    declined = make_response("", stop_reason="refusal")
    runner = JobRunner(store, client=ScriptedClient([answer(**WEATHER_ANSWER), declined, declined] * 3),
                       metrics=MetricsLog(os.path.join(store.root, "m.jsonl")), accounts=accounts, files=files)
    with TestClient(create_app(store, runner, accounts=accounts, files=files)) as client:
        yield client, runner, store, storage, db


HEADERS = {"Authorization": "Bearer t"}


def analyse(client, runner, **upload):
    response = client.post("/api/analyze", data={"config": json.dumps({"date_dayfirst": True})}, headers=HEADERS,
                           **(upload or {"files": {"file": ("weather.csv", WEATHER)}}))
    assert response.status_code == 202, response.text
    assert runner.wait_idle(60)
    return response.json()["report_id"]


def test_a_finished_report_lives_in_storage_and_its_folder_is_gone(site):
    client, runner, store, storage, db = site
    report_id = analyse(client, runner)
    assert sorted(storage.objects) == sorted([f"internal/{report_id}/analysis.json", f"{report_id}/notebook.ipynb",
                                              f"{report_id}/report.json", f"{report_id}/report.pdf"])
    assert not os.path.exists(store.folder(report_id))  # the upload went with the folder
    status = client.get(f"/api/status/{report_id}", headers=HEADERS).json()
    assert (status["status"], status["step"]) == ("done", "done")
    assert status["dataset_name"] == "weather.csv" and status["result"]["rows"] > 0 and status["result"]["charts"]
    assert sorted(status["downloads"]) == ["notebook.ipynb", "report.pdf"]
    # The page holds what people see, never the internals
    assert "llm_calls" not in json.dumps(status) and "cost" not in json.dumps(status["result"])


def test_progress_is_kept_in_the_database(site):
    client, runner, _, _, db = site
    report_id = analyse(client, runner)
    record = db.get_report(report_id)
    assert (record.status, record.step, record.owner_id) == ("done", "done", "user-priya")


def test_a_chosen_file_is_deleted_once_its_analysis_starts(site):
    client, runner, store, _, _ = site
    preview_id = client.post("/api/preview", files={"file": ("weather.csv", WEATHER)}).json()["preview_id"]
    response = client.post("/api/analyze", data={"preview_id": preview_id, "config": json.dumps({"date_dayfirst": True})},
                           headers=HEADERS)
    assert response.status_code == 202
    assert runner.wait_idle(60)
    assert store.load_preview(preview_id) is None


def test_reports_cut_off_by_a_restart_are_failed_and_refunded(tmp_path):
    db = FakeDatabase()
    db.add_report(ReportRecord(id=RID, owner_id="user-priya", dataset_name="w.csv", status="running", created_at=NOW))
    accounts = Accounts(db, FakeAuthenticator({}), RecordingNotifier(), now=lambda: NOW)
    store, files = remote(tmp_path, FakeStorage())
    with TestClient(create_app(store, JobRunner(store, client=ScriptedClient([])), accounts=accounts, files=files)):
        pass
    record = db.get_report(RID)
    assert (record.status, record.failure, record.refunded) == ("failed", "unexpected", True)
    assert "server restarted" in record.error


def test_production_needs_report_storage(tmp_path):
    accounts = Accounts(FakeDatabase(), FakeAuthenticator({}))
    with pytest.raises(RuntimeError, match="Report storage must be configured in production"):
        create_app(ReportStore(str(tmp_path)), accounts=accounts, app_env="production")
