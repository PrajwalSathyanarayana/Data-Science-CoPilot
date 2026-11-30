"""FastAPI route — POST /api/analyze: checks the upload and its settings, then starts the analysis in the background.

The file comes either directly, or as the `preview_id` from POST /api/preview, so the website sends it only once.
Before anything is queued, the file is read and the chosen target is checked: a column that can't be predicted is
refused here (400), so no job is started and nothing is spent. It answers at once with a report ID; the website
then asks GET /api/status/<report_id> for progress.
"""
import json
from typing import Any, Dict, Optional, Tuple

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import ValidationError

from ..agents.file_check import judge_target
from ..config import ALLOWED_FILE_TYPE, MAX_FILE_SIZE, UPLOAD_CHUNK_BYTES
from ..models import AnalyzeConfig
from ..utils.file_handler import FileLoadError, LoadedFile, load_file
from ..utils.job_runner import ServerBusyError

router = APIRouter()

TOO_LARGE = f"The file is too large. The limit is {MAX_FILE_SIZE // (1024 * 1024)} MB."
PREVIEW_GONE = "This chosen file has expired or doesn't exist. Please choose the file again."
ONE_SOURCE = "Send either the file or the preview_id from /api/preview, not both."


def _parse_config(raw: str) -> AnalyzeConfig:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="The settings (config) are not valid JSON.")
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="The settings (config) must be a JSON object.")
    try:
        return AnalyzeConfig.model_validate(data)
    except ValidationError as exc:
        problems = "; ".join(f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}" for error in exc.errors())
        raise HTTPException(status_code=400, detail=f"The settings (config) have problems: {problems}")


def _check_file_type(filename: str) -> None:
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if extension not in ALLOWED_FILE_TYPE:
        raise HTTPException(status_code=400, detail=f"Unsupported file type. Allowed types: {', '.join(ALLOWED_FILE_TYPE)}")


async def _read_within_limit(file: UploadFile, limit: int) -> bytes:
    """Read the upload 1 MB at a time and stop as soon as it passes the limit, so memory never holds more."""
    pieces = []
    total = 0
    while chunk := await file.read(UPLOAD_CHUNK_BYTES):
        total += len(chunk)
        if total > limit:
            raise HTTPException(status_code=413, detail=TOO_LARGE)
        pieces.append(chunk)
    return b"".join(pieces)


async def read_upload(request: Request, file: UploadFile) -> Tuple[bytes, str]:
    """The upload's bytes and name, after the type and size checks. Shared with the preview route."""
    filename = (file.filename or "").strip()
    _check_file_type(filename)
    contents = await _read_within_limit(file, request.app.state.max_upload_bytes)
    if not contents:
        raise HTTPException(status_code=400, detail="The file is empty.")
    return contents, filename


async def load_upload(contents: bytes, filename: str, settings: Optional[AnalyzeConfig] = None) -> LoadedFile:
    """Read the file as the analysis will (off the request thread: a large file takes seconds). 400 if unreadable."""
    try:
        return await run_in_threadpool(load_file, contents, filename, unit_choices=(settings.units if settings else None) or None)
    except FileLoadError as exc:
        # The loader's messages are written for users ("The file has no data rows")
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/analyze", status_code=202)
async def analyze_file(
    request: Request,
    file: Optional[UploadFile] = File(None),
    preview_id: Optional[str] = Form(None),
    config: str = Form("{}"),
) -> Dict[str, Any]:
    settings = _parse_config(config)
    accounts = request.app.state.accounts
    caller = None
    if accounts is not None:
        # Limits first: a refused request costs nothing and doesn't wait for the file
        caller = accounts.caller(request, accounts.identify(request))
        accounts.check_limits(caller)
    if (file is None) == (preview_id is None):
        raise HTTPException(status_code=400, detail=ONE_SOURCE)
    if file is not None:
        contents, filename = await read_upload(request, file)
    else:
        found = request.app.state.store.load_preview(preview_id)
        if found is None:
            raise HTTPException(status_code=404, detail=PREVIEW_GONE)
        contents, filename = found

    loaded = await load_upload(contents, filename, settings)
    if settings.target_column is not None:
        verdict = judge_target(loaded.df, settings.target_column)
        if verdict.level == "blocked":
            raise HTTPException(
                status_code=400, detail=f"The column '{settings.target_column}' can't be predicted: it {verdict.reason}."
            )

    try:
        job = request.app.state.runner.submit(
            contents, filename, settings, owner=caller.user_id if caller is not None else None, loaded=loaded,
            before_start=(lambda new: accounts.report_started(caller, new.report_id, new.dataset_name)) if caller else None,
        )
    except ServerBusyError:
        raise HTTPException(
            status_code=503,
            detail="Too many files are being analysed right now. Please try again in a minute.",
            headers={"Retry-After": "30"},
        )
    if preview_id is not None and not request.app.state.files.keeps_local:
        request.app.state.store.delete_preview(preview_id)  # the file is in the job now; not kept twice
    return {"report_id": job.report_id, "status": job.status, "status_url": f"/api/status/{job.report_id}"}
