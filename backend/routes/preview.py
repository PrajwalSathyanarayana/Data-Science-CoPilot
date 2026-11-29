"""FastAPI route — POST /api/preview: the quick file check when a file is chosen (no AI, no cost).

Reads the file exactly as the analysis will and answers with every column's verdict as a target and only the
questions this file needs. The file is kept for an hour under a preview ID, which POST /api/analyze then takes
instead of the file, so the website sends it only once.
"""
from typing import Any, Dict

from fastapi import APIRouter, File, Request, UploadFile

from ..agents.file_check import file_questions, judge_all_targets
from ..config import DATASET_NAME_MAX_CHARS
from ..models import FilePreview
from ..utils.report_store import new_report_id
from .analyze import load_upload, read_upload

router = APIRouter()


@router.post("/preview")
async def preview_file(request: Request, file: UploadFile = File(...)) -> Dict[str, Any]:
    contents, filename = await read_upload(request, file)
    loaded = await load_upload(contents, filename)
    preview_id = new_report_id()
    expires_at = request.app.state.store.save_preview(preview_id, contents, filename)
    preview = FilePreview(
        preview_id=preview_id,
        dataset_name=filename[:DATASET_NAME_MAX_CHARS],
        rows=len(loaded.df),
        columns=loaded.df.shape[1],
        expires_at=expires_at,
        targets=judge_all_targets(loaded.df),
        questions=file_questions(loaded),
        loading_notes=loaded.notes(),
    )
    return preview.model_dump(mode="json")
