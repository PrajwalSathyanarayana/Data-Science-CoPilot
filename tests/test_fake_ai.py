"""Tests for the browser tests' stand-in for Claude (STRATA_FAKE_AI=1): a full report for free, never in production."""
import json
import time

import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.utils.report_store import ReportStore
from tests.test_api import WEATHER


def test_with_the_stand_in_a_report_finishes_from_the_tools_own_findings(tmp_path):
    with TestClient(create_app(ReportStore(str(tmp_path)), fake_ai=True)) as client:
        started = client.post("/api/analyze", files={"file": ("weather_ddmm.csv", WEATHER)},
                              data={"config": json.dumps({"date_dayfirst": True})})
        assert started.status_code == 202
        status = {}
        for _ in range(240):
            status = client.get(f"/api/status/{started.json()['report_id']}").json()
            if status["status"] in ("done", "failed"):
                break
            time.sleep(0.5)
    assert status["status"] == "done", status.get("error")
    result = status["result"]
    assert result["findings_kind"] == "findings" and result["findings"] and result["charts"]
    assert sorted(status["downloads"]) == ["notebook.ipynb", "report.pdf"]


def test_the_stand_in_is_refused_in_production(tmp_path):
    with pytest.raises(RuntimeError, match="browser tests only"):
        create_app(ReportStore(str(tmp_path)), fake_ai=True, app_env="production")
