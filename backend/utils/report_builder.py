"""Utility — builds report.pdf: the website's report as a Letter-size document, with the website's own charts.

The text, order, colours and fonts follow the report page (Inter for text, Space Grotesk for headings, white
cards with light borders, the amber caution box, the green "Checked" strip). Text a reader would open on the
website ("Technical details", "How to check it") is printed in full. Charts are Plotly's own vector PDFs
(utils/chart_export), placed on the page as self-contained blocks with pypdf, so they are identical to the
website's: fpdf2 lays out the text and leaves a frame for each chart, then the charts are put in the frames.
Charts an insight links to sit under that insight; the rest go to a final "More about your data" section.
"""
import io
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from fpdf import FPDF
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject

from ..config import MORE_CHARTS_NOTE, MORE_CHARTS_TITLE
from ..models import CATEGORY_LABELS, AnalysisRun, Insight
from .chart_export import EXPORT_HEIGHT, EXPORT_WIDTH, export_charts

logger = logging.getLogger(__name__)

FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"
PAGE_FORMAT = "letter"
MARGIN = 40.0  # points (1/72 inch) on every side
CARD_PAD = 14.0
GAP = 10.0
CHART_ASPECT = EXPORT_HEIGHT / EXPORT_WIDTH
# Pixels a chart is laid out at per point of page width: 2 prints Plotly's 12-pixel labels at 6 points, and leaves
# the plot enough room inside Plotly's fixed margins for titles and axes
PIXELS_PER_POINT = 2.0
HALF_WIDTH_ASPECT = 0.72  # side-by-side charts are taller for their width, so the plot isn't squashed

# The report page's colours
INK = (17, 24, 39)
BODY = (55, 65, 81)
MUTED = (75, 85, 99)
BORDER = (229, 231, 235)
BLUE = (29, 78, 216)
AMBER_FILL, AMBER_BORDER, AMBER_INK = (255, 247, 237), (254, 215, 170), (124, 45, 18)
GREEN_FILL, GREEN_BORDER, GREEN_INK = (236, 253, 245), (167, 243, 208), (6, 95, 70)
BADGES = {
    "blue": ((219, 234, 254), (30, 58, 138)),
    "orange": ((255, 237, 213), (154, 52, 18)),
    "green": ((209, 250, 229), (6, 95, 70)),
}
FLAG_BADGES = {"class_imbalance": ("Rare outcome", "orange"), "skewed_distribution": ("Long tail", "blue"),
               "date_column": ("Dates found", "blue")}
CATEGORY_ORDER = ["data_quality", "target_and_modelling", "relationships", "unusual_values", "over_time", "other"]
CHECKED_LINE = ("Every number in this report was calculated and written in by Python, and every finding was "
                "checked against the data.")
NOTE_LINE = "Some of these findings may need a closer look. Check them against their charts before relying on them."
CHART_MISSING = "This chart couldn't be added to the PDF; see it in the online report."


@dataclass
class ChartFrame:
    chart_id: str
    page: int  # 1-based, as fpdf2 numbers pages
    x: float
    y: float  # from the top of the page
    width: float
    height: float

    @property
    def export_size(self) -> Tuple[int, int]:
        """The pixel size to lay the chart out at, so its text prints at a normal size in this frame."""
        return round(self.width * PIXELS_PER_POINT), round(self.height * PIXELS_PER_POINT)

    @property
    def key(self) -> str:
        width, height = self.export_size
        return f"{self.chart_id}@{width}x{height}"


@dataclass
class PdfResult:
    ok: bool
    pages: int = 0
    charts_placed: int = 0
    charts_failed: List[str] = field(default_factory=list)
    error: Optional[str] = None


def _plain(text: Any) -> str:
    """One line of report text: control characters removed and runs of spaces closed up."""
    return re.sub(r"\s+", " ", re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", str(text))).strip()


class ReportPdf(FPDF):
    def __init__(self, dataset_name: str) -> None:
        super().__init__(orientation="portrait", unit="pt", format=PAGE_FORMAT)
        self.dataset_name = dataset_name
        self.frames: List[ChartFrame] = []
        self.set_margins(MARGIN, MARGIN, MARGIN)
        self.set_auto_page_break(True, margin=MARGIN + 10)
        self.add_font("Inter", "", str(FONTS / "Inter-Regular.ttf"))
        self.add_font("Inter", "B", str(FONTS / "Inter-SemiBold.ttf"))
        self.add_font("Grotesk", "", str(FONTS / "SpaceGrotesk-Medium.ttf"))
        self.add_font("Grotesk", "B", str(FONTS / "SpaceGrotesk-Bold.ttf"))
        self.alias_nb_pages()

    @property
    def content_width(self) -> float:
        return self.w - 2 * MARGIN

    def footer(self) -> None:
        self.set_y(-MARGIN + 8)
        self.set_font("Inter", "", 8)
        self.set_text_color(*MUTED)
        self.cell(0, 10, f"Strata report - {self.dataset_name}", align="L")
        self.set_x(MARGIN)
        self.cell(0, 10, f"Page {self.page_no()} of {{nb}}", align="R")

    # --- measuring and placing ---

    def text_height(self, text: str, width: float, family: str, style: str, size: float, line: float) -> float:
        self.set_font(family, style, size)
        return self.multi_cell(width, line, text, align="L", dry_run=True, output="HEIGHT")

    def room_for(self, height: float) -> None:
        """Start a new page unless `height` fits below the current position."""
        if self.get_y() + height > self.h - MARGIN - 10:
            self.add_page()

    def write_text(self, text: str, x: float, width: float, family: str, style: str, size: float,
                   colour: Tuple[int, int, int], line: float) -> None:
        self.set_xy(x, self.get_y())
        self.set_font(family, style, size)
        self.set_text_color(*colour)
        # Left-aligned like the website (fpdf2 would justify by default and stretch the spaces)
        self.multi_cell(width, line, text, align="L", new_x="LMARGIN", new_y="NEXT")

    def badge(self, text: str, palette: str, x: float, y: float) -> float:
        fill, ink = BADGES[palette]
        self.set_font("Inter", "B", 8)
        width = self.get_string_width(text) + 12
        self.set_fill_color(*fill)
        self.rect(x, y, width, 14, style="F", round_corners=True, corner_radius=7)
        self.set_text_color(*ink)
        self.set_xy(x, y)
        self.cell(width, 14, text, align="C")
        return width


# One block of text inside a card: (text, family, style, size, colour, line height)
Block = Tuple[str, str, str, float, Tuple[int, int, int], float]


def _card(pdf: ReportPdf, blocks: Sequence[Block], badges: Sequence[Tuple[str, str]] = (),
          fill=(255, 255, 255), border=BORDER) -> None:
    """A rounded card with optional badges on top and text blocks, kept on one page when it fits."""
    inner = pdf.content_width - 2 * CARD_PAD
    heights = [pdf.text_height(b[0], inner, b[1], b[2], b[3], b[5]) for b in blocks]
    badge_row = 20 if badges else 0
    total = 2 * CARD_PAD + badge_row + sum(heights) + 4 * max(len(blocks) - 1, 0)
    pdf.room_for(min(total, pdf.h - 2 * MARGIN - 20))
    top = pdf.get_y()
    pdf.set_fill_color(*fill)
    pdf.set_draw_color(*border)
    pdf.set_line_width(0.8)
    pdf.rect(MARGIN, top, pdf.content_width, total, style="DF", round_corners=True, corner_radius=8)
    x = MARGIN + CARD_PAD
    for text, palette in badges:
        x += pdf.badge(text, palette, x, top + CARD_PAD) + 6
    pdf.set_y(top + CARD_PAD + badge_row)
    for n, (text, family, style, size, colour, line) in enumerate(blocks):
        if n:
            pdf.set_y(pdf.get_y() + 4)
        pdf.write_text(text, MARGIN + CARD_PAD, inner, family, style, size, colour, line)
    pdf.set_y(top + total + GAP)


def _heading(pdf: ReportPdf, text: str, sub: Optional[str] = None) -> None:
    pdf.room_for(70)
    pdf.set_y(pdf.get_y() + 6)
    pdf.write_text(text, MARGIN, pdf.content_width, "Grotesk", "B", 16, INK, 22)
    if sub:
        pdf.write_text(sub, MARGIN, pdf.content_width, "Inter", "", 9.5, MUTED, 13)
    pdf.set_y(pdf.get_y() + 6)


def _chart_row(pdf: ReportPdf, charts: Sequence[Mapping[str, Any]], per_row: int) -> None:
    """Chart cards, `per_row` side by side: the chart's heading on top, the chart, then its caption. The chart
    itself has no title (the heading is the title), and its frame is left empty here: the charts are placed after
    layout."""
    gap = GAP
    width = (pdf.content_width - gap * (per_row - 1)) / per_row
    height = width * (HALF_WIDTH_ASPECT if per_row > 1 else CHART_ASPECT)
    for start in range(0, len(charts), per_row):
        row = charts[start:start + per_row]
        headings = [_plain(c.get("title") or c["id"]) for c in row]
        captions = [_plain(c.get("caption") or "") for c in row]
        heading_h = max(pdf.text_height(t, width - 16, "Inter", "B", 10, 13) for t in headings)
        caption_h = max(pdf.text_height(t, width - 16, "Inter", "", 8, 10.5) if t else 0 for t in captions)
        box_h = 8 + heading_h + 4 + height + caption_h + 12
        pdf.room_for(box_h + 4)
        top = pdf.get_y()
        for n, (chart, heading, caption) in enumerate(zip(row, headings, captions)):
            x = MARGIN + n * (width + gap)
            pdf.set_draw_color(*BORDER)
            pdf.rect(x, top, width, box_h, style="D", round_corners=True, corner_radius=8)
            pdf.set_y(top + 8)
            pdf.write_text(heading, x + 8, width - 16, "Inter", "B", 10, INK, 13)
            chart_top = top + 8 + heading_h + 4
            pdf.frames.append(ChartFrame(chart["id"], pdf.page_no(), x + 4, chart_top, width - 8, height))
            if caption:
                pdf.set_y(chart_top + height + 2)
                pdf.write_text(caption, x + 8, width - 16, "Inter", "", 8, MUTED, 10.5)
        pdf.set_y(top + box_h + GAP)


# --- the sections, in the report page's order ---

def _title(pdf: ReportPdf, run: AnalysisRun, dataset_name: str, created_at: datetime) -> None:
    pdf.set_fill_color(*BLUE)
    pdf.rect(MARGIN, MARGIN, 22, 22, style="F", round_corners=True, corner_radius=5)
    pdf.set_xy(MARGIN, MARGIN)
    pdf.set_font("Grotesk", "B", 12)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(22, 22, "S", align="C")
    pdf.set_xy(MARGIN + 30, MARGIN)
    pdf.set_text_color(*INK)
    pdf.cell(0, 22, "Strata")
    pdf.set_y(MARGIN + 40)
    shape = next((r.payload.get("shape", {}) for r in run.tool_results if r.tool_name == "dataset_inspector" and r.success), {})
    meta = f"Report - {created_at:%d %b %Y}"
    if shape:
        meta += f" - {shape.get('rows', 0):,} rows - {shape.get('columns', 0):,} columns"
    pdf.write_text(meta, MARGIN, pdf.content_width, "Inter", "", 9.5, MUTED, 13)
    pdf.write_text(_plain(dataset_name), MARGIN, pdf.content_width, "Grotesk", "B", 24, INK, 30)
    pdf.set_y(pdf.get_y() + 8)
    plan = run.plan
    predicting = _plain(plan.target_column) if plan.target_column else "Nothing chosen"
    kind = {"classification": "Classification", "regression": "Regression", "clustering": "Finding groups (clustering)",
            "unknown": "Unclear"}.get(plan.problem_type, plan.problem_type)
    chosen = {"user": "You", "planner": "Strata", "none": "-"}.get(plan.target_source, plan.target_source)
    focus = ", ".join(_plain(c) for c in plan.focus_columns) or "-"
    _card(pdf, [
        (f"Predicting: {predicting}    Kind of problem: {kind}    Chosen by: {chosen}", "Inter", "B", 10.5, INK, 14),
        (f"Focus: {focus}", "Inter", "", 9.5, BODY, 13),
    ])


def _spotted(pdf: ReportPdf, run: AnalysisRun) -> None:
    if not run.plan.flags:
        return
    _heading(pdf, "Spotted in your data")
    for flag in run.plan.flags:
        label, palette = FLAG_BADGES.get(flag.kind, ("Noticed", "blue"))
        _card(pdf, [(_plain(flag.column), "Inter", "B", 11, INK, 15), (_plain(flag.detail), "Inter", "", 9.5, BODY, 13)],
              badges=[(label, palette)])


def _insight(pdf: ReportPdf, insight: Insight, charts: Mapping[str, Mapping[str, Any]], shown: Dict[str, int]) -> None:
    """One insight card with its charts. A chart is drawn once, with the first insight that uses it; later ones
    point back to it, as on the website and in the notebook."""
    badges = [("Key finding", "blue")] if insight.key_finding else []
    badges.append((CATEGORY_LABELS[insight.category], "green" if insight.category == "data_quality" else "orange"))
    linked, earlier = [], []
    for chart_id in insight.charts:
        if chart_id not in charts:
            continue
        if chart_id in shown:
            earlier.append(f'See "{_plain(charts[chart_id]["title"])}" with insight {shown[chart_id]} above.')
        else:
            shown[chart_id] = insight.number
            linked.append(charts[chart_id])
    _card(pdf, [
        (_plain(insight.headline), "Inter", "B", 11.5, INK, 15),
        ("Technical details: " + _plain(insight.detail), "Inter", "", 9, MUTED, 12.5),
        *[(line, "Inter", "", 9, MUTED, 12.5) for line in earlier],
    ], badges=badges)
    if linked:
        _chart_row(pdf, linked, per_row=2 if len(linked) > 1 else 1)


def _insights(pdf: ReportPdf, run: AnalysisRun, charts: Mapping[str, Mapping[str, Any]]) -> None:
    result = run.insights
    if result is None:
        return
    if run.critic is not None and run.critic.show_note:
        _card(pdf, [(NOTE_LINE, "Inter", "B", 10, AMBER_INK, 14)], fill=AMBER_FILL, border=AMBER_BORDER)
    if result.source == "llm" and result.insights:
        key = [i for i in result.insights if i.key_finding]
        rest = [i for i in result.insights if not i.key_finding]
        shown: Dict[str, int] = {}  # chart id -> the insight it is drawn with
        if key:
            _heading(pdf, "Key findings")
            for insight in key:
                _insight(pdf, insight, charts, shown)
        for category in CATEGORY_ORDER:
            group = [i for i in rest if i.category == category]
            if group:
                _heading(pdf, CATEGORY_LABELS[category])
                for insight in group:
                    _insight(pdf, insight, charts, shown)
        return
    if result.fallback_findings:
        _heading(pdf, "Findings", "The measured findings, grouped by kind.")
        for category in CATEGORY_ORDER:
            lines = [_plain(f.text) for f in result.fallback_findings if f.category == category]
            if lines:
                _card(pdf, [(CATEGORY_LABELS[category], "Inter", "B", 11, INK, 15),
                            ("\n".join(f"- {line}" for line in lines), "Inter", "", 9.5, BODY, 13)])


def _suggestions(pdf: ReportPdf, run: AnalysisRun) -> None:
    result = run.suggestions
    if result is None:
        return
    if result.hypotheses:
        _heading(pdf, "What to test next", "Ideas the findings point to. They aren't proven yet: each comes with a way to check it.")
        for h in result.hypotheses:
            _card(pdf, [(_plain(h.statement), "Inter", "B", 11, INK, 15),
                        ("How to check it: " + _plain(h.how_to_check), "Inter", "", 9.5, BODY, 13)])
    groups = result.section == "groups"
    readiness = result.readiness
    notes = [_plain(n) for n in readiness.reasons + readiness.cautions]
    if not (result.models or notes or result.choose_target_hint):
        return
    _heading(pdf, "Ways to find groups" if groups else "Models to try")
    if notes:
        title = "Not ready for a model" if readiness.level == "not_ready" else "Before you train a model"
        _card(pdf, [(title, "Inter", "B", 10.5, AMBER_INK, 14), ("\n".join(f"- {n}" for n in notes), "Inter", "", 9.5, AMBER_INK, 13)],
              fill=AMBER_FILL, border=AMBER_BORDER)
    for m in result.models:
        badges = [("Start here", "green")] if m.number == 1 else []
        _card(pdf, [(f"{_plain(m.display_name)}   ({m.class_name})", "Inter", "B", 11, INK, 15),
                    (_plain(m.why), "Inter", "", 9.5, BODY, 13)], badges=badges)
    if result.choose_target_hint:
        pdf.write_text("Choose a column to predict and re-run to get model suggestions.", MARGIN, pdf.content_width,
                       "Inter", "", 9.5, MUTED, 13)


def _checked(pdf: ReportPdf) -> None:
    pdf.set_y(pdf.get_y() + 4)
    _card(pdf, [("Checked: " + CHECKED_LINE, "Inter", "B", 10, GREEN_INK, 14)], fill=GREEN_FILL, border=GREEN_BORDER)


def _appendix(pdf: ReportPdf, unused: Sequence[Mapping[str, Any]]) -> None:
    if not unused:
        return
    pdf.add_page()
    _heading(pdf, MORE_CHARTS_TITLE, MORE_CHARTS_NOTE)
    for chart in unused:
        # Each chart carries its own title, so no heading is repeated above it
        _chart_row(pdf, [chart], per_row=1)


# --- putting the charts in their frames ---

def _place(writer: PdfWriter, page, chart_pdf: bytes, frame: ChartFrame, name: str) -> None:
    """Draw a one-page chart PDF inside the frame as a self-contained block (gradients and all scale with it)."""
    chart_page = PdfReader(io.BytesIO(chart_pdf)).pages[0]
    box = chart_page.mediabox
    form = DecodedStreamObject()
    form.set_data(chart_page.get_contents().get_data())
    form.update({
        NameObject("/Type"): NameObject("/XObject"),
        NameObject("/Subtype"): NameObject("/Form"),
        NameObject("/BBox"): ArrayObject([FloatObject(v) for v in (box.left, box.bottom, box.right, box.top)]),
        NameObject("/Resources"): chart_page["/Resources"].clone(writer),
    })
    resources = page["/Resources"]
    xobjects = resources.get(NameObject("/XObject"))
    if xobjects is None:
        xobjects = DictionaryObject()
        resources[NameObject("/XObject")] = xobjects
    else:
        xobjects = xobjects.get_object()
    # Stored compressed: a scatter chart's thousands of points would otherwise add several MB per chart
    xobjects[NameObject(name)] = writer._add_object(form.flate_encode())
    scale = min(frame.width / float(box.width), frame.height / float(box.height))
    x = frame.x + (frame.width - float(box.width) * scale) / 2
    bottom = float(page.mediabox.height) - frame.y - float(box.height) * scale
    drawing = DecodedStreamObject()
    drawing.set_data(page.get_contents().get_data() + f"\nq {scale:.5f} 0 0 {scale:.5f} {x:.2f} {bottom:.2f} cm {name} Do Q\n".encode())
    page[NameObject("/Contents")] = writer._add_object(drawing.flate_encode())


def _write_missing(pdf: ReportPdf, frame: ChartFrame) -> None:
    pdf.page = frame.page
    pdf.set_xy(frame.x, frame.y + frame.height / 2 - 8)
    pdf.set_font("Inter", "", 9.5)
    pdf.set_text_color(*MUTED)
    pdf.cell(frame.width, 16, CHART_MISSING, align="C")


# --- entry point ---

def build_pdf(run: AnalysisRun, dataset_name: str, created_at: datetime, output_path: str) -> PdfResult:
    """Write the PDF report. Never raises: a failure is reported in the result, and the report goes on without it."""
    try:
        charts_tool = next((r for r in run.tool_results if r.tool_name == "visualization_analyzer" and r.success), None)
        all_charts: List[Mapping[str, Any]] = list(charts_tool.payload.get("charts", [])) if charts_tool else []
        by_id = {c["id"]: c for c in all_charts}
        linked = {cid for i in (run.insights.insights if run.insights is not None else []) for cid in i.charts}

        pdf = ReportPdf(_plain(dataset_name))
        pdf.add_page()
        _title(pdf, run, dataset_name, created_at)
        _spotted(pdf, run)
        _insights(pdf, run, by_id)
        _suggestions(pdf, run)
        _checked(pdf)
        _appendix(pdf, [c for c in all_charts if c["id"] not in linked])

        items = {f.key: (f.key, by_id[f.chart_id]["figure"], *f.export_size) for f in pdf.frames}
        exported, failed = export_charts(list(items.values()))
        for frame in pdf.frames:
            if frame.key not in exported:
                _write_missing(pdf, frame)
        pdf.page = len(pdf.pages)  # back to the last page before writing out

        writer = PdfWriter(clone_from=io.BytesIO(bytes(pdf.output())))
        placed = 0
        for n, frame in enumerate(pdf.frames):
            chart_pdf = exported.get(frame.key)
            if chart_pdf is not None:
                _place(writer, writer.pages[frame.page - 1], chart_pdf, frame, f"/StrataChart{n}")
                placed += 1
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "wb") as handle:
            writer.write(handle)
        failed_ids = sorted({key.split("@")[0] for key in failed})
        return PdfResult(ok=True, pages=len(writer.pages), charts_placed=placed, charts_failed=failed_ids)
    except Exception as exc:
        logger.exception("The PDF report couldn't be built")
        return PdfResult(ok=False, error=f"{type(exc).__name__}: {str(exc)[:300]}")
