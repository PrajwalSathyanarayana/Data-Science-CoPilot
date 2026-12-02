"""FastAPI routes — the site's budget banner, and a signed-in person's allowance, reports and account.

GET    /api/site                 {"warning", "paused", "banner"}: shown to everyone; no amounts leave the server
GET    /api/usernames/<name>     whether a username can be chosen (sign-up form), without saying who has it
GET    /api/me/usage             whether the caller can start a report now, and what's left today and this month
GET    /api/me/reports           the caller's reports, newest first, with the step a running one is on; a guest's
                                 carry "expires_at" for the countdown
GET    /api/me/export            download your data: profile, email and every report's results, as one JSON file
                                 (403 guest)
POST   /api/me/guest-ticket      a guest's ticket for moving their report to an account they sign in to (403 account)
POST   /api/me/claim-guest-report  {"ticket"}: move that guest's reports to the signed-in account -> {"moved": n}
                                 (400 ticket not valid or expired; 403 guest)
DELETE /api/me/reports/<id>      delete one report and all its files (204; 404 not theirs; 409 still running)
DELETE /api/me                   delete the account: {"confirm": "<username>"} (204; 400 wrong; 403 guest; 409 running)
In open mode (no accounts configured) there are no limits: /api/site reports nothing to show, /api/me/* is 404.
"""
import re
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse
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


USERNAME = re.compile(r"^[A-Za-z0-9_]{3,30}$")
# Names that would look like they speak for the site
RESERVED_USERNAMES = {"admin", "administrator", "strata", "support", "help", "root", "system", "moderator", "staff",
                      "security", "official", "api", "null", "undefined"}


@router.get("/usernames/{username}")
def username_available(username: str, request: Request) -> Dict[str, Any]:
    """Whether a username can be chosen, asked while someone types it on the sign-up form. Says nothing about
    who has it. The database's unique rule still decides when the profile is saved."""
    accounts = _accounts(request)
    if not USERNAME.match(username):
        return {"username": username, "available": False, "reason": "Use 3 to 30 letters, digits or underscores."}
    if username.lower() in RESERVED_USERNAMES:
        return {"username": username, "available": False, "reason": "That username is reserved. Try another."}
    if accounts.db.username_taken(username):
        return {"username": username, "available": False, "reason": "That username is taken. Try another."}
    return {"username": username, "available": True, "reason": None}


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


GUEST_HAS_NO_DATA = "Guests don't have an account to download. Create one to keep your report."


@router.get("/me/export")
def export_my_data(request: Request) -> JSONResponse:
    """Everything we hold about the caller that they can see: the profile, the email they sign in with, and each
    report with what its page shows. Costs, tokens and the full analysis details stay on the server, as on the
    report page. Downloaded as one file, so it can be kept or handed to another service."""
    accounts = _accounts(request)
    identity = accounts.identify(request)
    if identity.is_guest:
        raise HTTPException(status_code=403, detail=GUEST_HAS_NO_DATA)
    files = request.app.state.files
    profile = accounts.db.get_profile(identity.user_id)
    reports = []
    for record in accounts.reports_for(identity):
        reports.append({
            "report_id": record.id, "dataset_name": record.dataset_name, "status": record.status,
            "created_at": record.created_at.isoformat(),
            "finished_at": record.finished_at.isoformat() if record.finished_at else None,
            "error": record.error,
            "result": files.public_report(record.id) if record.status == "done" else None,
        })
    body = {
        "exported_at": utc_now().isoformat(),
        "account": {
            "email": accounts.db.user_email(identity.user_id),
            "username": profile.username if profile else None,
            "first_name": profile.first_name if profile else None,
            "last_name": profile.last_name if profile else None,
            "created_at": profile.created_at.isoformat() if profile else None,
        },
        "reports": reports,
    }
    name = f"strata-data-{utc_now().date().isoformat()}.json"
    return JSONResponse(body, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.post("/me/guest-ticket")
def guest_ticket(request: Request) -> Dict[str, Any]:
    """Asked for by the website just before a guest signs in to an account they already have: the sign-in replaces
    the guest's, so the ticket is what lets the guest's report follow them."""
    accounts = _accounts(request)
    ticket, expires_at = accounts.guest_ticket(accounts.identify(request))
    return {"ticket": ticket, "expires_at": expires_at.isoformat()}


class ClaimGuestReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ticket: str = Field(min_length=1, max_length=200)


@router.post("/me/claim-guest-report")
def claim_guest_report(body: ClaimGuestReport, request: Request) -> Dict[str, Any]:
    accounts = _accounts(request)
    return {"moved": accounts.move_guest_reports(accounts.identify(request), body.ticket)}


class DeleteAccount(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: str = Field(max_length=100)  # the username, typed by the person


@router.delete("/me", status_code=204)
def delete_my_account(body: DeleteAccount, request: Request) -> Response:
    accounts = _accounts(request)
    delete_account(accounts, request.app.state.files, accounts.identify(request), body.confirm)
    return Response(status_code=204)
