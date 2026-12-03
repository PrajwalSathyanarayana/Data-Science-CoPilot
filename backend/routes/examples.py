"""FastAPI routes — the sample reports on made-up data, open to everyone (no sign-in, no limits, never expire).

GET /api/examples/<slug>              the sample's report, in the same shape as a finished report's status, with
                                      download links that don't expire (404 unknown or not made yet)
GET /api/examples/<slug>/data         the made-up data file the sample was made from, under its own name
GET /api/examples/<slug>/<filename>   report.pdf or notebook.ipynb of that sample (404 anything else)
"""
import os
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from ..utils.examples import example_data, example_file, load_example

router = APIRouter()

NOT_FOUND = "No sample report with this name."


@router.get("/examples/{slug}")
def sample_report(slug: str, request: Request) -> Dict[str, Any]:
    example = load_example(slug, request.app.state.examples_dir)
    if example is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return example


@router.get("/examples/{slug}/data")
def sample_data(slug: str, request: Request) -> FileResponse:
    # Declared before the route below, so "data" never reaches the report-file list
    path = example_data(slug, request.app.state.sample_data_dir)
    if path is None:
        raise HTTPException(status_code=404, detail="File not found.")
    return FileResponse(path=path, filename=os.path.basename(path), media_type="application/octet-stream")


@router.get("/examples/{slug}/{filename}")
def sample_file(slug: str, filename: str, request: Request) -> FileResponse:
    path = example_file(slug, filename, request.app.state.examples_dir)
    if path is None:
        raise HTTPException(status_code=404, detail="File not found.")
    return FileResponse(path=path, filename=f"{slug}-{filename}", media_type="application/octet-stream")
