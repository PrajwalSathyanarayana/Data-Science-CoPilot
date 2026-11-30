"""Smoke test for report storage (a stand-in Supabase Storage, offline, free): what's uploaded where, which links
are made, and that the full results never get a link.

Run from the project root:
    python -m scripts.smoke.smoke_report_files
"""
import json
import os
import tempfile

import httpx2 as httpx

from backend.utils.report_files import SupabaseFiles
from backend.utils.report_store import ReportStore
from scripts.smoke.common import SmokeRunner
from tests.test_report_files import FakeStorage


def main() -> None:
    runner = SmokeRunner("report files: Supabase Storage paths and links")
    rid = "e" * 32
    storage, store = FakeStorage(), ReportStore(tempfile.mkdtemp())
    files = SupabaseFiles("https://proj.supabase.co", "sb_secret_x", store, client=httpx.Client(transport=httpx.MockTransport(storage)))
    os.makedirs(store.folder(rid))
    for name in ("report.json", "report.pdf", "notebook.ipynb", "analysis.json"):
        with open(os.path.join(store.folder(rid), name), "w", encoding="utf-8") as handle:
            json.dump({"file": name}, handle)
    files.publish(rid)
    runner.section("Upload")
    runner.check("full results in their own folder", True, f"internal/{rid}/analysis.json" in storage.objects)
    runner.check("four files uploaded", 4, len(storage.objects))
    runner.section("Links")
    runner.check("links only for the downloads", ["notebook.ipynb", "report.pdf"], sorted(files.download_links(rid)))
    runner.check("page read back", {"file": "report.json"}, files.public_report(rid))
    runner.check("unknown report", None, files.public_report("f" * 32))
    runner.finish()


if __name__ == "__main__":
    main()
