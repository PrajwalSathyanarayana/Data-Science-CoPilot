"""FastAPI route — GET /api/status/<report_id>: how an analysis is going, and the report with download links once done.

The result is the public report: what the report page shows. The full results (models, tokens, costs, the review's
original wording, fact IDs, retries) stay on the server.

With accounts on, progress comes from the database and the files from storage, so a report survives restarts.
A guest's report carries "expires_at" (the page counts down to it); after that time, or once deleted, it's a 404.
A failed report says whether it counts against the person's limits ("counts_toward_limit"): it doesn't when the
problem was ours. It is null until that is decided, a moment after the failure is saved.
"""
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request

from ..utils.report_store import is_report_id

router = APIRouter()

NOT_FOUND = "No report with this ID."
STATUS_FIELDS = ("status", "step", "dataset_name", "created_at", "finished_at", "error", "expires_at")


@router.get("/status/{report_id}")
def report_status(report_id: str, request: Request) -> Dict[str, Any]:
    if not is_report_id(report_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    accounts = request.app.state.accounts
    if accounts is not None:
        identity = accounts.identify(request)
        record = accounts.visible_report(identity, report_id)
        if record is None:
            # Someone else's report gets the same answer as one that doesn't exist, so IDs can't be probed
            raise HTTPException(status_code=404, detail=NOT_FOUND)
        saved = record.model_dump(mode="json")
        body: Dict[str, Any] = {"report_id": record.id, **{name: saved[name] for name in STATUS_FIELDS}}
        decided = record.status == "failed" and record.failure is not None
        body["counts_toward_limit"] = (not record.refunded) if decided else None
    else:
        job = request.app.state.store.load_job(report_id)
        if job is None:
            raise HTTPException(status_code=404, detail=NOT_FOUND)
        body = job.model_dump(mode="json", exclude={"owner"})

    if body["status"] == "done":
        files = request.app.state.files
        body["result"] = files.public_report(report_id)
        # Fresh links each time, so a page opened later still gets working downloads
        body["downloads"] = files.download_links(report_id)
    return body
