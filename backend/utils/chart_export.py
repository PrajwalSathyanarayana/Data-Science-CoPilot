"""Utility — the report's Plotly charts as vector PDFs, drawn by Plotly's own engine, for the PDF report.

The website and the PDF show the same figure: Kaleido (Plotly's exporter, using a headless Chrome) prints each
figure to a one-page PDF, which the report builder places on its page. Nothing is redrawn, so the charts are
identical. The only change made for print: WebGL scatter traces become ordinary scatter traces with the same
points and markers, because WebGL can't be drawn as vectors.
"""
import logging
import tempfile
from pathlib import Path
from typing import Any, Dict, Mapping, Sequence, Tuple

import plotly.graph_objects as go
import plotly.io as pio

logger = logging.getLogger(__name__)

EXPORT_WIDTH = 900  # pixels: the default size a chart is laid out at, before it is scaled onto the page
EXPORT_HEIGHT = 500


def for_print(figure_json: Mapping[str, Any]) -> go.Figure:
    """The figure as the website draws it, with WebGL scatter traces switched to the vector kind."""
    figure = go.Figure(figure_json)
    if any(trace.type == "scattergl" for trace in figure.data):
        traces = [go.Scatter(trace.to_plotly_json()) if trace.type == "scattergl" else trace for trace in figure.data]
        figure = go.Figure(data=traces, layout=figure.layout)
    return figure


# One chart to export: (key, figure JSON, width in pixels, height in pixels). The same chart can be exported
# at two sizes (a half-width frame and a full-width one), so the key names the size too
ExportItem = Tuple[str, Mapping[str, Any], int, int]


def export_charts(items: Sequence[ExportItem]) -> Tuple[Dict[str, bytes], Dict[str, str]]:
    """({key: one-page PDF}, {key: why it couldn't be exported}).

    Each chart is laid out at the size it will have on the page, so its labels print at a normal reading size,
    the same way the website lays a chart out for a narrower card. All charts go through one browser session
    (about a quarter of a second each); if that fails, each is tried on its own, so one bad chart never costs
    the others.
    """
    if not items:
        return {}, {}
    folder = Path(tempfile.mkdtemp(prefix="strata_charts_"))
    paths = [folder / f"chart_{n}.pdf" for n in range(len(items))]
    try:
        # One session for every chart; each keeps its own size
        pio.write_images(
            [for_print(figure) for _, figure, _, _ in items], paths, format="pdf",
            width=[width for _, _, width, _ in items], height=[height for _, _, _, height in items],
        )
        return {key: path.read_bytes() for (key, _, _, _), path in zip(items, paths)}, {}
    except Exception:
        logger.warning("Exporting the charts together failed; trying them one by one", exc_info=True)

    exported: Dict[str, bytes] = {}
    failed: Dict[str, str] = {}
    for (key, figure, width, height), path in zip(items, paths):
        try:
            pio.write_image(for_print(figure), path, format="pdf", width=width, height=height)
            exported[key] = path.read_bytes()
        except Exception as exc:
            logger.warning("Chart %s couldn't be exported: %s", key, exc)
            failed[key] = f"{type(exc).__name__}: {str(exc)[:200]}"
    return exported, failed
