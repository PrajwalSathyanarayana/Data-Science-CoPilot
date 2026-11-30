"""Utility — where a finished report's files are kept, and how the website and the developer get them.

Every analysis writes, in its working folder:
- report.json    the public report: exactly what the report page shows
- report.pdf, notebook.ipynb   the two downloads
- analysis.json  the full results (models, tokens, costs, the review's history): for the developer only

`LocalFiles` keeps them in the reports folder on this computer (development and tests). `SupabaseFiles` copies
them to the private "reports" bucket once the report is done, so they survive restarts and redeploys; the working
folder, the upload with it, is then deleted.

People never get analysis.json: it sits under internal/<report_id>/, the bucket has no access rules (only the
server's secret key reads it), and download links are made only for the names on REPORT_FILES.
"""
import json
import os
import shutil
from typing import Any, Dict, Optional, Protocol

import httpx2 as httpx

from ..config import DOWNLOAD_LINK_SECONDS, REPORT_FILES
from ..models import AnalysisRun
from ..models.public_report import public_report
from .report_store import ANALYSIS_FILE, ReportStore, is_report_id
from .signed_links import signed_link

PUBLIC_FILE = "report.json"
BUCKET = "reports"
INTERNAL_FOLDER = "internal"
TIMEOUT_SECONDS = 30.0
CONTENT_TYPES = {"report.json": "application/json", "report.pdf": "application/pdf",
                 "notebook.ipynb": "application/x-ipynb+json", ANALYSIS_FILE: "application/json"}


class ReportFiles(Protocol):
    keeps_local: bool  # True = the working folder is where the files stay

    def publish(self, report_id: str) -> None:
        """Make a finished report's files available. Raises if they can't be kept (the report then fails)."""
    def public_report(self, report_id: str) -> Optional[Dict[str, Any]]:
        """What the report page shows, or None."""
    def download_links(self, report_id: str) -> Dict[str, str]:
        """{file name: link that works for an hour} for the downloads that exist."""
    def analysis(self, report_id: str) -> Optional[Dict[str, Any]]:
        """The full results, for the developer. Never sent to the website."""
    def delete(self, report_id: str) -> None:
        """Delete every file of the report. Files already gone are fine; raises if any can't be deleted."""


def write_public_report(store: ReportStore, report_id: str, run: AnalysisRun) -> None:
    path = os.path.join(store.folder(report_id), PUBLIC_FILE)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(public_report(run).model_dump(mode="json"), handle, allow_nan=False)


class LocalFiles:
    keeps_local = True

    def __init__(self, store: ReportStore) -> None:
        self.store = store

    def publish(self, report_id: str) -> None:
        return None  # already in place

    def public_report(self, report_id: str) -> Optional[Dict[str, Any]]:
        if not is_report_id(report_id):
            return None
        path = os.path.join(self.store.folder(report_id), PUBLIC_FILE)
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as handle:
                return json.load(handle)
        # A report saved before report.json existed: built from the full results, which never leave the server
        saved = self.store.load_analysis(report_id)
        return public_report(AnalysisRun.model_validate(saved)).model_dump(mode="json") if saved else None

    def download_links(self, report_id: str) -> Dict[str, str]:
        return {name: signed_link(report_id, name) for name in self.store.available_files(report_id)}

    def analysis(self, report_id: str) -> Optional[Dict[str, Any]]:
        return self.store.load_analysis(report_id) if is_report_id(report_id) else None

    def delete(self, report_id: str) -> None:
        if not is_report_id(report_id):
            raise ValueError("not a report ID")
        folder = self.store.folder(report_id)
        if os.path.isdir(folder):
            shutil.rmtree(folder)


class StorageError(Exception):
    """Supabase Storage answered with an error. The message never holds a key."""


class SupabaseFiles:
    keeps_local = False

    def __init__(self, url: str, secret_key: str, store: ReportStore, client: Optional[httpx.Client] = None) -> None:
        self.store = store
        self._base = f"{url.rstrip('/')}/storage/v1"
        headers = {"apikey": secret_key}
        if secret_key.startswith("eyJ"):
            headers["Authorization"] = f"Bearer {secret_key}"
        self._http = client or httpx.Client(timeout=TIMEOUT_SECONDS)
        self._http.headers.update(headers)

    @staticmethod
    def path(report_id: str, name: str) -> str:
        """Where a file sits in the bucket. Only our IDs and known names; analysis.json in its own folder."""
        if not is_report_id(report_id) or name not in CONTENT_TYPES:
            raise ValueError("not a report file")
        return f"{INTERNAL_FOLDER}/{report_id}/{name}" if name == ANALYSIS_FILE else f"{report_id}/{name}"

    def publish(self, report_id: str) -> None:
        folder = self.store.folder(report_id)
        for name, content_type in CONTENT_TYPES.items():
            local = os.path.join(folder, name)
            if not os.path.isfile(local):
                continue  # a PDF that couldn't be made
            with open(local, "rb") as handle:
                response = self._http.post(f"{self._base}/object/{BUCKET}/{self.path(report_id, name)}", content=handle.read(),
                                           headers={"Content-Type": content_type, "x-upsert": "true"})
            if response.status_code >= 400:
                raise StorageError(f"upload of {name}: {response.status_code}")

    def _read_json(self, report_id: str, name: str) -> Optional[Dict[str, Any]]:
        if not is_report_id(report_id):
            return None
        response = self._http.get(f"{self._base}/object/authenticated/{BUCKET}/{self.path(report_id, name)}")
        if response.status_code in (400, 404):
            return None  # Storage answers a missing file with either
        if response.status_code >= 400:
            raise StorageError(f"reading {name}: {response.status_code}")
        return response.json()

    def public_report(self, report_id: str) -> Optional[Dict[str, Any]]:
        return self._read_json(report_id, PUBLIC_FILE)

    def analysis(self, report_id: str) -> Optional[Dict[str, Any]]:
        return self._read_json(report_id, ANALYSIS_FILE)

    def delete(self, report_id: str) -> None:
        paths = [self.path(report_id, name) for name in CONTENT_TYPES]
        response = self._http.request("DELETE", f"{self._base}/object/{BUCKET}", json={"prefixes": paths})
        if response.status_code >= 400:
            raise StorageError(f"deleting files: {response.status_code}")

    def download_links(self, report_id: str) -> Dict[str, str]:
        links: Dict[str, str] = {}
        for name in REPORT_FILES:  # never analysis.json or report.json
            response = self._http.post(f"{self._base}/object/sign/{BUCKET}/{self.path(report_id, name)}",
                                       json={"expiresIn": DOWNLOAD_LINK_SECONDS})
            if response.status_code < 400 and response.json().get("signedURL"):
                # download=<name> makes the browser save it under its own name
                links[name] = f"{self._base}{response.json()['signedURL']}&download={name}"
        return links
