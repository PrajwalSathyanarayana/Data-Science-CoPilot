"""FastAPI routes — the site's budget banner, and a signed-in person's report allowance and report list.

GET /api/site            {"warning", "paused", "banner"}: shown to everyone; no amounts leave the server
GET /api/me/usage        whether the caller can start a report now, and what's left today and this month
GET /api/me/reports      the caller's reports, newest first
In open mode (no accounts configured) there are no limits: /api/site reports nothing to show, /api/me/* is 404.
"""
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request

from ..utils.report_store import utc_now
from ..utils.usage_limits import MESSAGES, WARNING_BANNER, site_status

router = APIRouter()


def _accounts(request: Request):
    accounts = request.app.state.accounts
    if accounts is None:
        raise HTTPException(status_code=404, detail="Accounts are not set up on this server.")
    return accounts


@router.get("/site")
def site(request: Request) -> Dict[str, Any]:
    accounts = request.app.state.accounts
    if accounts is None:
        return {"warning": False, "paused": False, "banner": None}
    status = site_status(accounts.db, accounts.now())
    banner = MESSAGES["site_paused"] if status.paused else WARNING_BANNER if status.warning else None
    return {"warning": status.warning, "paused": status.paused, "banner": banner}


@router.get("/me/usage")
def my_usage(request: Request) -> Dict[str, Any]:
    accounts = _accounts(request)
    return accounts.usage(accounts.caller(request, accounts.identify(request)))


@router.get("/me/reports")
def my_reports(request: Request) -> Dict[str, Any]:
    accounts = _accounts(request)
    identity = accounts.identify(request)
    reports = accounts.db.reports_of(identity.user_id)
    return {"reports": [
        {"report_id": r.id, "dataset_name": r.dataset_name, "status": r.status, "created_at": r.created_at.isoformat(),
         "finished_at": r.finished_at.isoformat() if r.finished_at else None}
        for r in reports
    ], "as_of": utc_now().isoformat()}
