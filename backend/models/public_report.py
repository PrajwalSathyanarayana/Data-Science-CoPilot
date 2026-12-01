"""The public report: what the website (and the PDF) shows, and nothing about how it was made.

The full results (analysis.json) stay on the server: which AI models ran, tokens and costs, the review's original
wording, fact IDs, retries and timings are never sent to the browser or offered for download. The website gets
this model instead, built from the full results by `public_report()`.
"""
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from .analysis_run import AnalysisRun
from .insight import CATEGORY_LABELS, InsightCategory


class PublicFlag(BaseModel):
    kind: str
    column: str
    detail: str


class PublicPlan(BaseModel):
    target_column: Optional[str] = None
    problem_type: str
    chosen_by: Optional[Literal["you", "strata"]] = None  # who chose the target
    focus_columns: List[str] = Field(default_factory=list)
    rationale: str
    flags: List[PublicFlag] = Field(default_factory=list)  # "Spotted in your data"
    column_labels: Dict[str, str] = Field(default_factory=dict)


class PublicInsight(BaseModel):
    number: int
    category: InsightCategory
    category_label: str
    headline: str
    detail: str  # "Technical details"
    charts: List[str] = Field(default_factory=list)
    key_finding: bool = False


class PublicFinding(BaseModel):
    """A tool's own finding line, shown when there are no written insights."""

    category: InsightCategory
    category_label: str
    text: str


class PublicHypothesis(BaseModel):
    number: int
    statement: str
    how_to_check: str


class PublicModel(BaseModel):
    number: int
    display_name: str
    class_name: str
    why: str


class PublicReadiness(BaseModel):
    level: Literal["ready", "cautions", "not_ready"]
    reasons: List[str] = Field(default_factory=list)
    cautions: List[str] = Field(default_factory=list)


class PublicSuggestions(BaseModel):
    section: Literal["models", "groups"]
    hypotheses: List[PublicHypothesis] = Field(default_factory=list)
    models: List[PublicModel] = Field(default_factory=list)
    readiness: PublicReadiness
    choose_target_hint: bool = False
    hypotheses_asked: Optional[int] = None  # the upper limits the person chose; None on older reports
    models_asked: Optional[int] = None


class PublicReport(BaseModel):
    rows: Optional[int] = None
    columns: Optional[int] = None
    plan: PublicPlan
    findings_kind: Literal["insights", "findings", "none"] = "none"  # written insights, or the tools' own lines
    insights: List[PublicInsight] = Field(default_factory=list)
    findings: List[PublicFinding] = Field(default_factory=list)
    show_note: bool = False  # "Some of these findings may need a closer look"
    charts: List[Dict[str, Any]] = Field(default_factory=list)  # id, kind, title, caption, columns, figure
    suggestions: Optional[PublicSuggestions] = None
    loading_notes: List[str] = Field(default_factory=list)  # how the file was read, in plain words
    pdf_available: bool = False


CHART_FIELDS = ("id", "kind", "title", "caption", "columns", "figure", "sampled")


def public_report(run: AnalysisRun) -> PublicReport:
    """The reader's view of a finished analysis: everything the report page shows, nothing about how it was made."""
    plan = run.plan
    inspector = next((r for r in run.tool_results if r.tool_name == "dataset_inspector" and r.success), None)
    shape = inspector.payload.get("shape", {}) if inspector is not None else {}
    charts_tool = next((r for r in run.tool_results if r.tool_name == "visualization_analyzer" and r.success), None)
    charts = [{k: c[k] for k in CHART_FIELDS if k in c} for c in (charts_tool.payload.get("charts", []) if charts_tool else [])]

    report = PublicReport(
        rows=shape.get("rows"),
        columns=shape.get("columns"),
        plan=PublicPlan(
            target_column=plan.target_column,
            problem_type=plan.problem_type,
            chosen_by={"user": "you", "planner": "strata"}.get(plan.target_source),
            focus_columns=list(plan.focus_columns),
            rationale=plan.rationale,
            flags=[PublicFlag(kind=f.kind, column=f.column, detail=f.detail) for f in plan.flags],
            column_labels=dict(plan.column_labels),
        ),
        charts=charts,
        loading_notes=list(run.loading_notes),
        show_note=bool(run.critic is not None and run.critic.show_note),
        pdf_available=bool(run.pdf is not None and run.pdf.ok),
    )
    insights = run.insights
    if insights is not None and insights.source == "llm" and insights.insights:
        report.findings_kind = "insights"
        report.insights = [
            PublicInsight(number=i.number, category=i.category, category_label=CATEGORY_LABELS[i.category],
                          headline=i.headline, detail=i.detail, charts=list(i.charts), key_finding=i.key_finding)
            for i in insights.insights
        ]
    elif insights is not None and insights.fallback_findings:
        report.findings_kind = "findings"
        report.findings = [PublicFinding(category=f.category, category_label=CATEGORY_LABELS[f.category], text=f.text)
                           for f in insights.fallback_findings]
    suggestions = run.suggestions
    if suggestions is not None:
        report.suggestions = PublicSuggestions(
            section=suggestions.section,
            hypotheses=[PublicHypothesis(number=h.number, statement=h.statement, how_to_check=h.how_to_check)
                        for h in suggestions.hypotheses],
            models=[PublicModel(number=m.number, display_name=m.display_name, class_name=m.class_name, why=m.why)
                    for m in suggestions.models],
            readiness=PublicReadiness(level=suggestions.readiness.level, reasons=list(suggestions.readiness.reasons),
                                      cautions=list(suggestions.readiness.cautions)),
            choose_target_hint=suggestions.choose_target_hint,
            hypotheses_asked=suggestions.hypotheses_asked,
            models_asked=suggestions.models_asked,
        )
    return report
