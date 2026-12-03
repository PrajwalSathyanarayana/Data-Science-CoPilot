"""Tests for the sample reports: the registry, GET /api/examples/<slug> and its downloads (open to everyone)."""
import json
import os
import re
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.db import FakeDatabase
from backend.utils.accounts import Accounts, FakeAuthenticator
from backend.utils.examples import EXAMPLES, example_data, example_file
from backend.utils.job_runner import JobRunner
from backend.utils.notifier import RecordingNotifier
from backend.utils.report_store import ReportStore
from tests.llm_fakes import ScriptedClient

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULT = {"rows": 730, "columns": 8, "plan": {"target_column": "energy_mwh", "problem_type": "regression"}}
META = {"report_id": "a" * 32, "dataset_name": "city_energy_daily.csv", "created_at": "2026-12-02T18:00:00+00:00",
        "finished_at": "2026-12-02T18:01:10+00:00", "settings": {"target_column": "energy_mwh"}}


def make_sample(root, slug="city-energy-daily", downloads=("report.pdf", "notebook.ipynb")):
    folder = os.path.join(root, slug)
    os.makedirs(folder)
    with open(os.path.join(folder, "report.json"), "w", encoding="utf-8") as handle:
        json.dump(RESULT, handle)
    with open(os.path.join(folder, "meta.json"), "w", encoding="utf-8") as handle:
        json.dump(META, handle)
    for name in downloads:
        with open(os.path.join(folder, name), "wb") as handle:
            handle.write(b"%PDF-1.7 sample" if name.endswith(".pdf") else b'{"cells": []}')
    return folder


@pytest.fixture
def site(tmp_path):
    """The app with accounts on, so the tests show that samples need no sign-in even then."""
    examples = tmp_path / "examples"
    examples.mkdir()
    store = ReportStore(str(tmp_path / "reports"))
    accounts = Accounts(FakeDatabase(), FakeAuthenticator({}), RecordingNotifier(),
                        now=lambda: datetime(2026, 12, 2, tzinfo=timezone.utc))
    runner = JobRunner(store, client=ScriptedClient([]), accounts=accounts)
    with TestClient(create_app(store, runner, accounts=accounts, examples_dir=str(examples))) as client:
        yield client, str(examples)


def test_a_sample_reads_like_a_finished_report_with_lasting_download_links(site):
    client, root = site
    make_sample(root)
    response = client.get("/api/examples/city-energy-daily")  # no sign-in
    assert response.status_code == 200
    body = response.json()
    assert (body["status"], body["dataset_name"], body["expires_at"]) == ("done", "city_energy_daily.csv", None)
    assert body["result"] == RESULT
    assert body["downloads"] == {"report.pdf": "/api/examples/city-energy-daily/report.pdf",
                                 "notebook.ipynb": "/api/examples/city-energy-daily/notebook.ipynb"}
    pdf = client.get(body["downloads"]["report.pdf"])
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert 'filename="city-energy-daily-report.pdf"' in pdf.headers["content-disposition"]


def test_only_the_files_that_exist_are_offered(site):
    client, root = site
    make_sample(root, downloads=("notebook.ipynb",))
    assert list(client.get("/api/examples/city-energy-daily").json()["downloads"]) == ["notebook.ipynb"]
    assert client.get("/api/examples/city-energy-daily/report.pdf").status_code == 404


def test_unknown_and_not_yet_made_samples_are_404(site):
    client, _ = site
    assert client.get("/api/examples/not-a-sample").status_code == 404
    assert client.get("/api/examples/online-orders").status_code == 404  # on the list, but not made yet


@pytest.mark.parametrize("name", ["report.json", "meta.json", "analysis.json", "..%2F..%2F.env", "upload.parquet"])
def test_only_the_pdf_and_notebook_can_be_downloaded(site, name):
    client, root = site
    make_sample(root)
    assert client.get(f"/api/examples/city-energy-daily/{name}").status_code == 404


def test_the_made_up_data_downloads_under_its_own_name(site):
    client, _ = site
    response = client.get("/api/examples/hospital-readmissions/data")
    assert response.status_code == 200
    assert 'filename="hospital_readmissions.xlsx"' in response.headers["content-disposition"]
    with open(os.path.join(ROOT, "samples", "hospital_readmissions.xlsx"), "rb") as handle:
        assert response.content == handle.read()


def test_data_only_for_known_samples(site, tmp_path):
    client, _ = site
    assert client.get("/api/examples/nope/data").status_code == 404
    assert client.get("/api/examples/..%2Fsamples/data").status_code == 404
    assert example_data("city-energy-daily", str(tmp_path)) is None  # a known sample whose file is missing


def test_paths_never_leave_the_sample_folder(tmp_path):
    make_sample(str(tmp_path))
    assert example_file("city-energy-daily", "report.pdf", str(tmp_path)) is not None
    assert example_file("../city-energy-daily", "report.pdf", str(tmp_path)) is None
    assert example_file("city-energy-daily", "../meta.json", str(tmp_path)) is None


def test_every_sample_file_exists_and_matches_a_home_page_card():
    for example in EXAMPLES:
        assert os.path.isfile(os.path.join(ROOT, "samples", example.file)), example.file
    with open(os.path.join(ROOT, "frontend", "src", "features", "home", "content.ts"), encoding="utf-8") as handle:
        cards = re.findall(r"slug: '([a-z-]+)'", handle.read())
    assert cards == [example.slug for example in EXAMPLES]


def test_the_committed_samples_are_complete():
    # Once the samples are made, each folder must hold everything the page and its downloads need
    for example in EXAMPLES:
        folder = os.path.join(ROOT, "examples", example.slug)
        if not os.path.isdir(folder):
            continue
        assert sorted(os.listdir(folder)) == ["meta.json", "notebook.ipynb", "report.json", "report.pdf"], folder
        with open(os.path.join(folder, "meta.json"), encoding="utf-8") as handle:
            assert json.load(handle)["dataset_name"] == example.file
