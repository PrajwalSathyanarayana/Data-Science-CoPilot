"""FastAPI routes — the site's budget banner, and a signed-in person's allowance, reports and account.

GET    /api/site                 {"warning", "paused", "banner"}: shown to everyone; no amounts leave the server
GET    /api/me/usage             whether the caller can start a report now, and what's left today and this month
GET    /api/me/reports           the caller's reports, newest first, with the step a running one is on; a guest's
                                 carry "expires_at" for the countdown
DELETE /api/me/reports/<id>      delete one report and all its files (204; 404 not theirs; 409 still running)
DELETE /api/me                   delete the account: {"confirm": "<username>"} (204; 400 wrong; 403 guest; 409 running)
In open mode (no accounts configured) there are no limits: /api/site reports nothing to show, /api/me/* is 404.
"""
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from ..utils.deletion import delete_account, delete_report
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
    reports = accounts.reports_for(identity)
    return {"reports": [
        {"report_id": r.id, "dataset_name": r.dataset_name, "status": r.status, "step": r.step,
         "created_at": r.created_at.isoformat(),
         "finished_at": r.finished_at.isoformat() if r.finished_at else None,
         "expires_at": r.expires_at.isoformat() if r.expires_at else None}
        for r in reports
    ], "as_of": utc_now().isoformat()}


@router.delete("/me/reports/{report_id}", status_code=204)
def delete_my_report(report_id: str, request: Request) -> Response:
    accounts = _accounts(request)
    delete_report(accounts, request.app.state.files, accounts.identify(request), report_id)
    return Response(status_code=204)


class DeleteAccount(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: str = Field(max_length=100)  # the username, typed by the person


@router.delete("/me", status_code=204)
def delete_my_account(body: DeleteAccount, request: Request) -> Response:
    accounts = _accounts(request)
    delete_account(accounts, request.app.state.files, accounts.identify(request), body.confirm)
    return Response(status_code=204)
