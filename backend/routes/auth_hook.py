"""FastAPI route — POST /api/auth/before-user-created: Supabase asks this before it creates any account.

Supabase calls it for every new account, including ones made by calling Supabase directly instead of through our
site, so the sign-up checks can't be skipped. The call is signed by Supabase (the Standard Webhooks scheme, with the
secret from the dashboard); anything without a valid signature is refused.

Answer: 200 {} lets the account be created. A 4xx with {"error": {"http_code", "message"}} stops it, and Supabase
shows the message to the person signing up. Guest sign-ins are let through: their limits apply when they analyse.
"""
import base64
import binascii
import hashlib
import hmac
import json
import logging
import time
from typing import Any, Dict, Mapping, Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from ..utils.signup_guard import admit_account, network_id

logger = logging.getLogger(__name__)
router = APIRouter()

SIGNATURE_TOLERANCE_SECONDS = 300  # a signed call older (or newer) than this is refused, so it can't be replayed
NOT_SET_UP = "Sign-ups are not available right now. Please try again later."
STATUS_FOR = {"network_signups": 429}  # every other refusal is a 400


def hook_key(secret: str) -> bytes:
    """The signing key from the dashboard's "v1,whsec_<base64>" secret. Raises ValueError if it isn't one."""
    encoded = secret.strip().removeprefix("v1,").removeprefix("whsec_")
    try:
        key = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("SUPABASE_AUTH_HOOK_SECRET is not a 'v1,whsec_...' secret") from exc
    if not key:
        raise ValueError("SUPABASE_AUTH_HOOK_SECRET is empty")
    return key


def signature_valid(key: bytes, headers: Mapping[str, str], body: bytes, now: Optional[float] = None) -> bool:
    """Standard Webhooks: HMAC-SHA256 over "<id>.<timestamp>.<body>", sent as one or more "v1,<base64>" values."""
    message_id, timestamp, signatures = (headers.get("webhook-id"), headers.get("webhook-timestamp"),
                                         headers.get("webhook-signature"))
    if not (message_id and timestamp and signatures):
        return False
    try:
        sent_at = int(timestamp)
    except ValueError:
        return False
    if abs((time.time() if now is None else now) - sent_at) > SIGNATURE_TOLERANCE_SECONDS:
        return False
    signed = f"{message_id}.{timestamp}.".encode() + body
    expected = base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest()).decode()
    for value in signatures.split():
        version, _, signature = value.partition(",")
        if version == "v1" and hmac.compare_digest(signature, expected):
            return True
    return False


def _refuse(status: int, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"http_code": status, "message": message}})


@router.post("/auth/before-user-created")
async def before_user_created(request: Request) -> JSONResponse:
    accounts, key = request.app.state.accounts, request.app.state.auth_hook_key
    if accounts is None or key is None:
        # Not set up: no account is created unchecked
        logger.error("Sign-up refused: the sign-up hook isn't set up on this server (SUPABASE_AUTH_HOOK_SECRET)")
        return _refuse(503, NOT_SET_UP)
    body = await request.body()
    if not signature_valid(key, request.headers, body):
        return _refuse(401, NOT_SET_UP)
    try:
        payload: Dict[str, Any] = json.loads(body)
        user, metadata = payload["user"], payload.get("metadata") or {}
        user_id = str(user["id"])
    except (ValueError, KeyError, TypeError):
        return _refuse(400, NOT_SET_UP)

    if user.get("is_anonymous"):
        return JSONResponse(status_code=200, content={})  # a guest: limited when they analyse
    ip = metadata.get("ip_address")
    decision = admit_account(accounts.db, user_id, user.get("email") or None,
                             network_id(ip) if isinstance(ip, str) else None, accounts.now())
    if not decision.allowed:
        return _refuse(STATUS_FOR.get(decision.reason or "", 400), decision.message or NOT_SET_UP)
    return JSONResponse(status_code=200, content={})
