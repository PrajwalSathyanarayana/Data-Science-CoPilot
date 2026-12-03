"""FastAPI app factory — creates the app, its storage and background job runner, and registers the routes."""
from contextlib import asynccontextmanager
from typing import AsyncIterator, Optional

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import (
    ALLOWED_ORIGINS,
    APP_ENV,
    CLEANUP_EVERY_SECONDS,
    CLEANUP_FIRST_RUN_SECONDS,
    EXAMPLES_DIR,
    FAKE_AI,
    MAX_FILE_SIZE,
    SAMPLE_DATA_DIR,
    SUPABASE_AUTH_HOOK_SECRET,
    UPLOAD_FORM_ALLOWANCE_BYTES,
)
from .routes import account, analyze, auth_hook, download, examples, health, preview, status
from .utils.accounts import Accounts
from .utils.accounts_setup import accounts_from_config, files_from_config
from .utils.deletion import CleanupSchedule
from .utils.fake_ai import DecliningClient
from .utils.job_runner import JobRunner
from .utils.report_files import LocalFiles, ReportFiles
from .utils.report_store import INTERRUPTED_MESSAGE, ReportStore
from .utils.upload_limit import UploadSizeLimit


def create_app(
    store: Optional[ReportStore] = None,
    runner: Optional[JobRunner] = None,
    max_upload_bytes: int = MAX_FILE_SIZE,
    accounts: Optional[Accounts] = None,
    files: Optional[ReportFiles] = None,
    app_env: str = APP_ENV,
    cleanup_every_seconds: Optional[float] = CLEANUP_EVERY_SECONDS,
    auth_hook_secret: str = SUPABASE_AUTH_HOOK_SECRET,
    examples_dir: str = EXAMPLES_DIR,
    sample_data_dir: str = SAMPLE_DATA_DIR,
    fake_ai: bool = FAKE_AI,
) -> FastAPI:
    """Build the app. Tests pass their own store (a temporary folder) and runner (a fake Claude client).

    `accounts` turns on sign-in, report limits and the budget. Without it the app runs in open mode, which is only
    allowed outside production. `files` is where finished reports are kept: Supabase Storage in production,
    the local reports folder otherwise. With accounts on, a clean-up runs every `cleanup_every_seconds`
    (None turns it off, for tests that run it themselves). `auth_hook_secret` checks Supabase's signature on its
    "before user created" calls; a malformed secret stops the app at start rather than refusing every sign-up.
    `examples_dir` holds the committed sample reports and `sample_data_dir` their made-up data (tests pass
    folders of their own). `fake_ai` (browser tests
    only) gives the job runner a stand-in for Claude that declines everything; it is refused in production.
    """
    if fake_ai and app_env.lower() == "production":
        raise RuntimeError("STRATA_FAKE_AI is for browser tests only and can't be used in production")
    if accounts is None and app_env.lower() == "production":
        raise RuntimeError("Accounts must be configured in production: the site can't run without sign-in and limits")
    if app_env.lower() == "production" and (files is None or files.keeps_local):
        raise RuntimeError("Report storage must be configured in production: a server's own disk is wiped on redeploy")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.store = store or ReportStore()
        # Jobs cut off by the last shutdown would otherwise look like they're still running
        app.state.store.mark_interrupted()
        app.state.files = files or LocalFiles(app.state.store)
        if accounts is not None:
            accounts.mark_interrupted(INTERRUPTED_MESSAGE)
        app.state.runner = runner or JobRunner(app.state.store, accounts=accounts, files=app.state.files,
                                               client=DecliningClient() if fake_ai else None)
        cleanup = None
        if accounts is not None and cleanup_every_seconds is not None:
            cleanup = CleanupSchedule(accounts, app.state.files, app.state.store,
                                      every=cleanup_every_seconds, first_run=CLEANUP_FIRST_RUN_SECONDS)
            cleanup.start()
        yield
        if cleanup is not None:
            cleanup.stop()
        app.state.runner.shutdown()

    app = FastAPI(title="Strata", lifespan=lifespan)
    app.state.max_upload_bytes = max_upload_bytes
    app.state.accounts = accounts
    app.state.examples_dir = examples_dir
    app.state.sample_data_dir = sample_data_dir
    app.state.auth_hook_key = auth_hook.hook_key(auth_hook_secret) if auth_hook_secret else None

    app.add_middleware(
        CORSMiddleware,
        allow_origins=ALLOWED_ORIGINS,
        allow_methods=["*"],
        allow_headers=["*"],
        allow_credentials=True,
    )
    for path in ("/api/analyze", "/api/preview"):
        app.add_middleware(UploadSizeLimit, path=path, max_body_bytes=max_upload_bytes + UPLOAD_FORM_ALLOWANCE_BYTES)

    app.include_router(analyze.router, prefix="/api", tags=["analyze"])
    app.include_router(preview.router, prefix="/api", tags=["preview"])
    app.include_router(status.router, prefix="/api", tags=["status"])
    app.include_router(download.router, prefix="/api", tags=["download"])
    app.include_router(health.router, prefix="/api", tags=["health"])
    app.include_router(examples.router, prefix="/api", tags=["examples"])
    app.include_router(account.router, prefix="/api", tags=["account"])
    app.include_router(auth_hook.router, prefix="/api", tags=["auth"])
    return app


app = create_app(accounts=accounts_from_config(), files=files_from_config())
