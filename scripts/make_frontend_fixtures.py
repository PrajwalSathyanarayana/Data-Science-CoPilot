"""Save finished reports as test data for the website: frontend/src/test/fixtures/<name>-report.json.

The website's tests check the report page and its charts against real server output, so each file is exactly what
GET /api/status returns as "result" (the public report: no models, tokens or costs). The site itself never loads
these files; it always asks the API.

Re-run it after changing what the server sends, with any finished reports in the local reports/ folder:
    python -m scripts.make_frontend_fixtures weather=<report_id> shop=<report_id>
"""
import json
import sys
from pathlib import Path

from backend.utils.report_files import LocalFiles
from backend.utils.report_store import ReportStore, is_report_id

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "frontend" / "src" / "test" / "fixtures"


def main(pairs: list) -> int:
    files = LocalFiles(ReportStore(str(ROOT / "reports")))
    for pair in pairs:
        name, _, report_id = pair.partition("=")
        if not name.isidentifier() or not is_report_id(report_id):
            print(f"FAIL: expected name=<report_id>, got {pair!r}")
            return 1
        report = files.public_report(report_id)
        if report is None:
            print(f"FAIL: no finished report {report_id} in reports/")
            return 1
        path = OUT_DIR / f"{name}-report.json"
        path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        kinds = sorted({chart["kind"] for chart in report["charts"]})
        print(f"PASS: {path.relative_to(ROOT)}: {len(report['charts'])} charts ({', '.join(kinds)})")
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    sys.exit(main(sys.argv[1:]))
