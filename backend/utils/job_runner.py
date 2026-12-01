"""Utility — runs each uploaded file's analysis in the background, so the upload request can answer at once.

The upload request gets a report ID straight away; the website then asks for the status every few seconds.
At most ANALYSIS_WORKERS analyses run at the same time, and at most ANALYSIS_QUEUE_MAX wait or run in total,
so a burst of uploads can't exhaust memory or the API budget. Every status change is saved, so a restart
never leaves a job looking like it's still running.
"""
import logging
import os
import shutil
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor, wait
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Mapping, Optional

import anthropic

from ..agents.critic import review_run_insights
from ..agents.hypothesis import generate_suggestions
from ..agents.insight_generator import generate_insights
from ..agents.orchestrator import run_analysis
from ..config import ANALYSIS_QUEUE_MAX, ANALYSIS_WORKERS, DATASET_NAME_MAX_CHARS
from ..models import AnalysisRun, AnalyzeConfig, CriticResult, HypothesisResult, InsightResult, JobRecord, PdfStatus
from ..tools.notebook_generator import generate_notebook
from .file_handler import FileLoadError, LoadedFile, load_file
from .metrics_log import MetricsLog, run_line
from .report_builder import build_pdf
from .report_files import LocalFiles, ReportFiles, write_public_report
from .report_store import ReportStore, new_report_id, utc_now

if TYPE_CHECKING:
    from .accounts import Accounts

logger = logging.getLogger(__name__)

PDF_FILE = "report.pdf"
UNEXPECTED_ERROR = "Something went wrong while analysing this file. Please try again, or try a different file."


class ServerBusyError(Exception):
    """Too many analyses are waiting already; the upload should be tried again shortly."""


class JobRunner:
    def __init__(
        self,
        store: ReportStore,
        workers: int = ANALYSIS_WORKERS,
        queue_max: int = ANALYSIS_QUEUE_MAX,
        client: Optional[anthropic.Anthropic] = None,
        metrics: Optional[MetricsLog] = None,
        accounts: Optional["Accounts"] = None,
        files: Optional[ReportFiles] = None,
    ) -> None:
        self.store = store
        self.files = files or LocalFiles(store)
        self.metrics = metrics or MetricsLog()
        self.accounts = accounts  # None = open mode: no owners, no limits
        self.queue_max = queue_max
        self.client = client  # None = the real Claude client; tests pass a fake
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="analysis")
        self._lock = threading.Lock()
        self._active: Dict[str, Future] = {}

    def submit(
        self, file_bytes: bytes, filename: str, config: AnalyzeConfig, owner: Optional[str] = None,
        loaded: Optional[LoadedFile] = None, before_start: Optional[Callable[[JobRecord], None]] = None,
    ) -> JobRecord:
        """Queue one analysis and return its job record at once. `loaded` is the file already read by the route
        (with the same unit choices), so the job doesn't read it twice. `before_start` runs before the job is
        queued (it records the report for its owner); if it raises, nothing is queued.

        Raises:
            ServerBusyError: ANALYSIS_QUEUE_MAX analyses are already waiting or running.
        """
        with self._lock:
            if len(self._active) >= self.queue_max:
                raise ServerBusyError()
            job = JobRecord(
                report_id=new_report_id(),
                status="queued",
                step="waiting to start",
                dataset_name=filename[:DATASET_NAME_MAX_CHARS],
                created_at=utc_now(),
                owner=owner,
            )
            if before_start is not None:
                before_start(job)
            self.store.save_job(job)
            future = self._pool.submit(self._run, job, file_bytes, filename, config, time.perf_counter(), loaded)
            self._active[job.report_id] = future
            future.add_done_callback(lambda _, report_id=job.report_id: self._finished(report_id))
        logger.info("Queued job %s (%d bytes)", job.report_id, len(file_bytes))
        return job

    def _finished(self, report_id: str) -> None:
        with self._lock:
            self._active.pop(report_id, None)

    def _update(self, job: JobRecord, **changes: Any) -> None:
        for name, value in changes.items():
            setattr(job, name, value)
        self.store.save_job(job)
        if self.accounts is not None and job.owner is not None:
            try:
                self.accounts.report_progress(job.report_id, job.status, job.step)
            except Exception:
                # Progress is shown from the database; a missed update is caught up by the next one
                logger.warning("Job %s: couldn't save progress to the database", job.report_id)

    def _run(
        self, job: JobRecord, file_bytes: bytes, filename: str, config: AnalyzeConfig, queued_at: float,
        already_loaded: Optional[LoadedFile] = None,
    ) -> None:
        """One analysis from start to finish. Never raises: every problem ends as a failed job with a safe message.

        Whatever happens, one line of measurements is written to the metrics log at the end.
        """
        started = time.perf_counter()
        loaded: Optional[LoadedFile] = None
        run = None
        failure: Optional[str] = None
        try:
            self._update(job, status="running", step="reading the file")
            loaded = already_loaded or load_file(file_bytes, filename, unit_choices=config.units or None)

            run = run_analysis(
                loaded,
                target_column=config.target_column,
                date_dayfirst=config.date_dayfirst,
                client=self.client,
                progress=lambda step: self._update(job, step=step),
            )

            self._update(job, step="writing insights")
            self._add_insights(job, run, loaded)
            self._update(job, step="checking the findings")
            self._review_insights(job, run, loaded)
            self._update(job, step="suggesting what to test next")
            self._add_suggestions(job, run, loaded, config)

            self._update(job, step="writing the notebook")
            payloads: Mapping[str, Mapping[str, Any]] = {r.tool_name: r.payload for r in run.tool_results if r.success}
            run.tool_results.append(generate_notebook(
                loaded, job.dataset_name, job.report_id, tool_payloads=payloads, output_dir=self.store.folder(job.report_id),
                insights=run.insights.insights if run.insights is not None else [],
                suggestions=run.suggestions, flags=run.plan.flags, date_dayfirst=config.date_dayfirst,
            ))

            self._update(job, step="writing the PDF report")
            self._add_pdf(job, run)

            self._update(job, step="saving the report")
            if self.files.keeps_local:
                self.store.save_upload(job.report_id, loaded.df)
            self.store.save_analysis(job.report_id, run)
            write_public_report(self.store, job.report_id, run)
            self.files.publish(job.report_id)
            self._update(job, status="done", step="done", finished_at=utc_now())
            logger.info("Job %s done in %d ms", job.report_id, run.step_timings_ms.get("total", 0))
        except FileLoadError as exc:
            # The loader's messages are written for users ("The file has no data rows")
            failure = "file_unreadable"
            self._fail(job, str(exc))
        except ValueError as exc:
            # The only ValueError the analysis raises on purpose is an unknown target column
            if "target_column" in str(exc):
                failure = "unknown_target"
                self._fail(job, f"The target column '{config.target_column}' is not in this file.")
            else:
                failure = "unexpected"
                logger.exception("Job %s failed", job.report_id)
                self._fail(job, UNEXPECTED_ERROR)
        except Exception:
            failure = "unexpected"
            logger.exception("Job %s failed", job.report_id)
            self._fail(job, UNEXPECTED_ERROR)
        finally:
            self.metrics.write(run_line(
                job,
                file_type=filename.rsplit(".", 1)[-1].lower(),
                file_bytes=len(file_bytes),
                queue_wait_ms=int((started - queued_at) * 1000),
                job_ms=int((time.perf_counter() - started) * 1000),
                run=run,
                rows=loaded.df.shape[0] if loaded is not None else None,
                columns=loaded.df.shape[1] if loaded is not None else None,
                failure=failure,
            ))
            if self.accounts is not None and job.owner is not None:
                try:
                    self.accounts.report_finished(job.report_id, job.status, job.error, failure, run)
                except Exception:
                    # Recording the outcome must never hide the report itself
                    logger.exception("Job %s: couldn't record the outcome for its owner", job.report_id)
            if not self.files.keeps_local:
                # The files are in storage now: the working folder, and the upload in it, go
                shutil.rmtree(self.store.folder(job.report_id), ignore_errors=True)

    def _add_insights(self, job: JobRecord, run: AnalysisRun, loaded: LoadedFile) -> None:
        """Run the insight step and add its result (and any charts it asked for) to the run.

        The step handles its own AI failures with the tools' own lines. A bug in it must not lose a report
        whose tools and charts are already done, so anything else it raises is logged and the report goes on.
        """
        started = time.perf_counter()
        try:
            result = generate_insights(run, loaded.df, client=self.client)
        except Exception:
            logger.exception("Job %s: the insight step failed", job.report_id)
            result = InsightResult(source="fallback", fallback_reason="the insight step failed unexpectedly")
        charts = next((r for r in run.tool_results if r.tool_name == "visualization_analyzer" and r.success), None)
        if charts is not None and result.new_charts:
            charts.payload.setdefault("charts", []).extend(result.new_charts)
        run.insights = result
        run.step_timings_ms["insights"] = round((time.perf_counter() - started) * 1000)

    def _review_insights(self, job: JobRecord, run: AnalysisRun, loaded: LoadedFile) -> None:
        """Review the insights' wording. The review keeps them unchanged when it can't run; a bug in it is
        logged and the insights stay as the writer left them, so the report still finishes."""
        started = time.perf_counter()
        before = run.insights
        try:
            review_run_insights(run, loaded.df, client=self.client)
        except Exception:
            logger.exception("Job %s: the review step failed", job.report_id)
            run.insights = before
            run.critic = CriticResult(status="skipped")
        run.step_timings_ms["critic"] = round((time.perf_counter() - started) * 1000)

    def _add_pdf(self, job: JobRecord, run: AnalysisRun) -> None:
        """Write report.pdf. A PDF that can't be made is recorded and the report finishes without it."""
        started = time.perf_counter()
        result = build_pdf(run, job.dataset_name, job.created_at, os.path.join(self.store.folder(job.report_id), PDF_FILE))
        run.pdf = PdfStatus(ok=result.ok, pages=result.pages, charts_placed=result.charts_placed,
                            charts_failed=result.charts_failed, error=result.error)
        if not result.ok:
            logger.warning("Job %s: the PDF couldn't be made: %s", job.report_id, result.error)
        run.step_timings_ms["pdf"] = round((time.perf_counter() - started) * 1000)

    def _add_suggestions(self, job: JobRecord, run: AnalysisRun, loaded: LoadedFile, config: AnalyzeConfig) -> None:
        """Hypotheses and model suggestions. The step fills its own gaps with Python's basics; a bug in it is
        logged and the report finishes without these two sections."""
        started = time.perf_counter()
        try:
            run.suggestions = generate_suggestions(
                run, loaded.df, config.hypothesis_count, config.model_rec_count, client=self.client,
            )
        except Exception:
            logger.exception("Job %s: the suggestion step failed", job.report_id)
            run.suggestions = HypothesisResult(
                hypotheses_source="fallback", models_source="fallback",
                fallback_reason="the suggestion step failed unexpectedly",
                hypotheses_asked=config.hypothesis_count, models_asked=config.model_rec_count,
            )
        run.step_timings_ms["suggestions"] = round((time.perf_counter() - started) * 1000)

    def _fail(self, job: JobRecord, message: str) -> None:
        logger.warning("Job %s failed: %s", job.report_id, message)
        self._update(job, status="failed", step="failed", error=message, finished_at=utc_now())

    # --- for tests, scripts and shutdown ---

    def active_count(self) -> int:
        with self._lock:
            return len(self._active)

    def wait_idle(self, timeout: float) -> bool:
        """Wait until every job has finished. Returns False if some were still running after `timeout` seconds."""
        with self._lock:
            pending: List[Future] = list(self._active.values())
        _, not_done = wait(pending, timeout=timeout)
        return not not_done

    def shutdown(self) -> None:
        # Running jobs are not waited for; on the next start they are marked as interrupted
        self._pool.shutdown(wait=False, cancel_futures=True)
