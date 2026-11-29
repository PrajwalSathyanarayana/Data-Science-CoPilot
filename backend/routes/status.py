"""FastAPI route — GET /api/status/<report_id>: how an analysis is going, and the report with download links once done.

The result is the public report: what the report page shows. The full results (models, tokens, costs, the review's
original wording, fact IDs, retries) stay on the server.
"""
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request

from ..models import AnalysisRun
from ..models.public_report import public_report
from ..utils.report_store import is_report_id
from ..utils.signed_links import signed_link

router = APIRouter()


@router.get("/status/{report_id}")
def report_status(report_id: str, request: Request) -> Dict[str, Any]:
    store = request.app.state.store
    job = store.load_job(report_id) if is_report_id(report_id) else None
    if job is None:
        raise HTTPException(status_code=404, detail="No report with this ID.")
    accounts = request.app.state.accounts
    if accounts is not None and job.owner is not None and accounts.identify(request).user_id != job.owner:
        # The same answer as a report that doesn't exist, so IDs can't be probed
        raise HTTPException(status_code=404, detail="No report with this ID.")

    body: Dict[str, Any] = job.model_dump(mode="json", exclude={"owner"})
    if job.status == "done":
        saved = store.load_analysis(report_id)
        body["result"] = public_report(AnalysisRun.model_validate(saved)).model_dump(mode="json") if saved else None
        # Fresh links each time, so a page opened later still gets working downloads
        body["downloads"] = {name: signed_link(report_id, name) for name in store.available_files(report_id)}
    return body
