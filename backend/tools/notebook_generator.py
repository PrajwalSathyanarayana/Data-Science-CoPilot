"""Tool — writes a Jupyter notebook with every chart from the report, each followed by short pandas code that
counts its numbers again from the uploaded file, so anyone can check the report against their own data."""
import json
import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Union

import nbformat
import pandas as pd

from ..config import CHART_MAX_BOXES, MORE_CHARTS_NOTE, MORE_CHARTS_TITLE, OUTLIER_IQR_K, OUTLIER_RARE_PCT, REPORTS_DIR
from ..agents.planner import date_format_used
from ..models import ColumnFlag, HypothesisResult, Insight, ToolResult
from ..utils.file_handler import UNIT_DECIMALS, LoadedFile
from ..utils.formatting import format_pct
from ..utils.text_safety import to_plain_markdown
from ..utils.units import UNIT_NUMBER
from .correlation_analyzer import report_pairs

logger = logging.getLogger(__name__)

TOOL_NAME = "notebook_generator"
NOTEBOOK_FILE = "notebook.ipynb"
REPORT_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")  # report ids become folder names, so nothing like "../"
ROWS_SHOWN = 10  # unusual rows shown by the row-check cell
MISSING_COLUMNS_SHOWN = 20
VALUES_LISTED = 20  # most common values printed by a chart's check cell

# The first code cell: libraries, and the helper that draws the report's own charts
SETUP_CODE = '''import json
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

pd.set_option('display.max_columns', 50)

try:
    import plotly.graph_objects as go
except ImportError:
    go = None


def show_chart(figure_json, title):
    """Draws one of the report's charts, exactly as the report shows it."""
    if go is None:
        print('Install plotly (pip install plotly) to draw this chart again; the saved picture above still shows it.')
        return
    figure = go.Figure(json.loads(figure_json))
    figure.update_layout(title=title, template='plotly_white')
    figure.show()'''

# Before reading the file: a clear message when it isn't next to the notebook, and Colab's own file picker
FIND_FILE_CODE = '''if not Path(FILE).exists():
    try:
        from google.colab import files  # in Google Colab: choose the file
        FILE = next(iter(files.upload()))
    except ImportError:
        raise FileNotFoundError(
            f'Put {FILE} in the same folder as this notebook, or set FILE to where it is, then run this cell again.'
        ) from None
'''


class _Notebook:
    """Collects cells. Every code cell is compile-checked; `checks` records the numbers each check cell should print."""

    def __init__(self) -> None:
        self.cells: List[Any] = []
        self.checks: List[Dict[str, Any]] = []

    def markdown(self, text: str) -> None:
        self.cells.append(nbformat.v4.new_markdown_cell(text))

    def code(self, source: str, finding: Optional[str] = None, expect: Sequence[str] = (), outputs: Sequence[Any] = ()) -> None:
        compile(source, f"<cell {len(self.cells)}>", "exec")  # SyntaxError here means a generator bug
        if finding is not None:
            self.checks.append({"cell": len(self.cells), "finding": finding, "expect": list(expect)})
        cell = nbformat.v4.new_code_cell(source)
        cell.outputs = list(outputs)
        self.cells.append(cell)


# --- writing code safely ---

def _col(df: pd.DataFrame, position: int) -> str:
    """Code for one column: by name, or by position when two columns share the name."""
    name = str(df.columns[position])
    if sum(1 for c in df.columns if str(c) == name) > 1:
        return f"df.iloc[:, {position}]"
    return f"df[{name!r}]"


def _md(text: Any) -> str:
    """Text from the upload or the LLM, made safe for a Markdown cell."""
    return to_plain_markdown(str(text)).replace("\n", " ")


def _event_value(series: pd.Series) -> Any:
    """The value the correlation tool coded as 1 in a two-value column: the less common one (ties: the larger)."""
    numeric = pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series)
    values = series.dropna() if numeric else series.dropna().astype(str)
    counts = values.value_counts().sort_index()
    return counts.index[1] if counts.iloc[1] <= counts.iloc[0] else counts.index[0]


def _coded(df: pd.DataFrame, position: int) -> str:
    """Code turning a two-value column into 1 (the tool's coded value) and 0, keeping gaps."""
    series = df.iloc[:, position]
    event = _event_value(series)
    if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series):
        return f"({_col(df, position)} == {float(event)!r}).astype(float).where({_col(df, position)}.notna())"
    return f"({_col(df, position)}.astype(str) == {str(event)!r}).astype(float).where({_col(df, position)}.notna())"


# --- sections ---

def _load_cells(nb: _Notebook, loaded: LoadedFile, dataset_name: str) -> None:
    nb.markdown(
        f"# Strata analysis: {_md(dataset_name)}\n\n"
        "Every chart from the report is here, each followed by a short cell that counts its numbers again from "
        "your file, so you can check the report against your own data. The file is read exactly as Strata read it.\n\n"
        f"**To run it:** put **{_md(dataset_name)}** in the same folder as this notebook (in Google Colab, the "
        "loading cell asks you to choose it), then run all cells. The charts show even before you run anything; "
        "running a chart's cell draws it again and needs the plotly package."
    )
    nb.code(SETUP_CODE)

    if loaded.file_type == "csv":
        encoding = "utf-8-sig" if loaded.encoding == "utf-8" else loaded.encoding
        read = f"df = pd.read_csv(FILE, sep={loaded.delimiter!r}, encoding={encoding!r})"
    else:
        read = f"df = pd.read_excel(FILE, sheet_name={loaded.sheet_name!r})"
    columns = [str(c) for c in loaded.df.columns]
    converted = _number_column_lines(loaded, columns)
    nb.code(
        f"FILE = {dataset_name!r}\n{FIND_FILE_CODE}{read}\n\n"
        "# Column names as Strata cleaned them (trimmed, lowercase, blanks named, duplicates numbered)\n"
        f"df.columns = {columns!r}\n"
        f"{converted}"
        "print(df.shape)\ndf.head()",
        finding="file loads with the same shape",
        expect=[f"({loaded.df.shape[0]}, {loaded.df.shape[1]})"],
    )


def _number_column_lines(loaded: LoadedFile, columns: List[str]) -> str:
    """Code repeating how Strata read text columns as numbers: placeholders as missing, units removed or converted."""
    positions = {name: i for i, name in enumerate(columns)}
    placeholder_lines, unit_lines = [], []
    for name, read in loaded.units_read.items():
        if name not in positions:
            continue
        col = _col(loaded.df, positions[name])
        scales = {label: f[0] for label, f in read["factors"].items()}
        offsets = {label: f[1] for label, f in read["factors"].items()}
        rounding = f".round({UNIT_DECIMALS}) + 0.0" if len(scales) > 1 else ""
        unit_lines += [
            f"parts = {col}.astype(str).str.extract(UNIT_NUMBER)",
            "unit = parts['prefix'] + parts['suffix']",
            f"{col} = (pd.to_numeric(parts['number'].str.replace(',', '', regex=False)) * unit.map({scales!r})"
            f" + unit.map({offsets!r})){rounding}  # kept in {read['kept']!r}",
        ]
    for name, found in loaded.placeholders_read_as_missing.items():
        if name in positions and name not in loaded.units_read:
            col = _col(loaded.df, positions[name])
            placeholder_lines.append(f"{col} = pd.to_numeric({col}.replace({list(found)!r}, np.nan))")

    code = ""
    if placeholder_lines:
        code += "\n# Placeholders read as missing in number columns, as Strata did\n" + "\n".join(placeholder_lines) + "\n"
    if unit_lines:
        code += (
            "\n# Numbers written with units ($98.06, 54 km), read as Strata did: number * scale + offset per unit\n"
            f"UNIT_NUMBER = {UNIT_NUMBER!r}\n" + "\n".join(unit_lines) + "\n"
        )
    return code


def _missing_cells(nb: _Notebook, df: pd.DataFrame, missing: Mapping[str, Any]) -> None:
    columns = [c for c in missing.get("columns", []) if c["missing"] or c["placeholders"]]
    if not columns:
        return
    nb.markdown("## Missing values")
    shown = sorted(columns, key=lambda c: -(c["missing_pct"] + c["placeholder_pct"]))[:MISSING_COLUMNS_SHOWN]
    nb.markdown("\n".join(
        f"- **{_md(c['name'])}**: {c['missing']:,} missing ({format_pct(c['missing_pct'])})"
        + (f", {c['placeholders']:,} possible placeholders" if c["placeholders"] else "")
        for c in shown
    ))
    nb.code(
        "missing = df.isna().sum()\nmissing = missing[missing > 0].sort_values(ascending=False)\n"
        "for name, count in missing.items():\n    print(f'{name}: {count} missing')\n"
        "if len(missing):\n    missing.head(20).plot.bar(title='Missing values per column', ylabel='rows')\n    plt.show()",
        finding="missing counts",
        expect=[f"{c['name']}: {c['missing']} missing" for c in shown if c["missing"]],
    )
    with_placeholders = [c for c in shown if c["placeholders"]]
    if with_placeholders:
        names = ", ".join(_md(c["name"]) for c in with_placeholders)
        nb.markdown(f"Values that probably mean \"no data\" (counted, not changed) in: {names}")
        positions = {str(n): i for i, n in enumerate(df.columns)}
        lines = ["PLACEHOLDERS = " + repr(sorted({v.lower() for c in with_placeholders for v in c["placeholder_values"] if v != "(blank)"}))]
        for c in with_placeholders:
            lines += [
                f"text = {_col(df, positions[c['name']])}.dropna().astype(str).str.strip()",
                f"print({c['name']!r}, int(((text == '') | text.str.lower().isin(PLACEHOLDERS)).sum()), 'possible placeholders')",
            ]
        nb.code("\n".join(lines), finding="placeholder counts", expect=[f"{c['name']} {c['placeholders']} possible placeholders" for c in with_placeholders])

    positions = {str(n): i for i, n in enumerate(df.columns)}
    for pair in missing.get("missing_together", [])[:5]:
        a, b = pair["columns"]
        nb.markdown(f"**{_md(a)}** and **{_md(b)}** are missing in the same rows ({pair['overlap']:.0%} overlap)")
        nb.code(
            f"both = ({_col(df, positions[a])}.isna() & {_col(df, positions[b])}.isna()).sum()\nprint('missing in both:', both)",
            finding=f"{a} & {b} missing together", expect=[f"missing in both: {pair['both_missing']}"],
        )


def _relationship_cells(nb: _Notebook, df: pd.DataFrame, correlation: Mapping[str, Any]) -> None:
    pairs = report_pairs(correlation)
    if not pairs:
        return
    nb.markdown("## Relationships between columns")
    for pair in pairs:
        (a, b), (i, j), measure = pair["columns"], pair["positions"], pair["measure"]
        label = f"**{_md(a)}** and **{_md(b)}**"
        warning = ""
        if pair["near_duplicate"]:
            warning = " Near-duplicate" + (": involves the target, possible leakage." if pair["involves_target"] else ".")

        if measure == "pearson_spearman":
            nb.markdown(f"{label}: Pearson {pair['pearson']:.2f}, Spearman {pair['spearman']:.2f}." + warning
                        + (f" Banded score {pair['banded']:.2f}: related, but not in a straight line." if pair.get("curve") else ""))
            x, y = _col(df, i), _col(df, j)
            lines = [
                f"x, y = {x}, {y}",
                "print(f\"Pearson {x.corr(y):.4f}\")",
                "print(f\"Spearman {x.corr(y, method='spearman'):.4f}\")",
            ]
            expect = [f"Pearson {pair['pearson']:.4f}"] + ([f"Spearman {pair['spearman']:.4f}"] if pair.get("spearman_exact") else [])
            if pair.get("curve"):
                lines += [
                    "# Average of y in 10 equal-sized bands of x: a curve shows up here even when Pearson is near 0",
                    "bands = pd.qcut(x, 10, duplicates='drop')",
                    "print(y.groupby(bands, observed=True).mean().round(2))",
                ]
            lines += [f"plt.scatter(x, y, s=4, alpha=0.5)\nplt.xlabel({a!r}); plt.ylabel({b!r}); plt.show()"]
            nb.code("\n".join(lines), finding=f"{a} & {b}", expect=expect)

        elif measure in ("point_biserial", "phi"):
            nb.markdown(f"{label}: {pair['value']:.2f} ({measure.replace('_', '-')}); {_md(pair['detail'])}.{warning}")
            first = _coded(df, i) if pair["kinds"][0] == "two-value" else _col(df, i)
            second = _coded(df, j) if pair["kinds"][1] == "two-value" else _col(df, j)
            lines = [
                "# Two-value columns as 1 (the less common value) and 0; then an ordinary correlation",
                f"r = {first}.corr({second})",
                "print(f\"r {r:.4f}\")",
            ]
            if measure == "phi":
                lines.append(f"pd.crosstab({_col(df, i)}, {_col(df, j)})")
            else:
                number, group = (i, j) if pair["kinds"][0] == "number" else (j, i)
                lines.append(f"{_col(df, number)}.groupby({_col(df, group)}).mean()")
            nb.code("\n".join(lines), finding=f"{a} & {b}", expect=[f"r {pair['value']:.4f}"])

        elif measure == "eta":
            number, group = (i, j) if pair["kinds"][0] == "number" else (j, i)
            nb.markdown(f"{label}: eta {pair['value']:.2f} (adjusted for chance); {_md(pair['detail'])}.{warning}")
            nb.code(
                f"averages = {_col(df, number)}.groupby({_col(df, group)}).agg(['mean', 'count']).sort_values('mean', ascending=False)\n"
                "averages['mean'].head(20).plot.bar(ylabel='average'); plt.show()\naverages",
                finding=f"{a} & {b}",
            )
        else:
            nb.markdown(f"{label}: Cramer's V {pair['value']:.2f} (corrected for small samples).{warning}")
            nb.code(f"pd.crosstab({_col(df, i)}, {_col(df, j)}, normalize='index').round(3)", finding=f"{a} & {b}")


def _outlier_cells(nb: _Notebook, df: pd.DataFrame, outliers: Mapping[str, Any]) -> None:
    columns = sorted((c for c in outliers.get("columns", []) if c["outlier_count"]), key=lambda c: -c["outlier_pct"])[:CHART_MAX_BOXES]
    check = outliers.get("row_check", {})
    if not columns and not check.get("rows"):
        return
    nb.markdown(f"## Outliers\n\nBox-plot rule: outside Q1 - {OUTLIER_IQR_K:g} x IQR or Q3 + {OUTLIER_IQR_K:g} x IQR.")
    for c in columns:
        notes = []
        lines = [f"values = {_col(df, c['position'])}.replace([np.inf, -np.inf], np.nan).dropna().astype(float)"]
        if c["dominant"] is not None:
            lines.append(f"values = values[values != {c['dominant']['value']!r}]  # {c['dominant']['share']:.0%} of rows are this value; check the rest")
            notes.append(f"{c['dominant']['share']:.0%} of rows share one value, so the others are checked among themselves")
        if c["log_scale"]:
            lines += [
                "q1, q3 = np.percentile(np.log(values), [25, 75])  # long tail: measured on the log scale",
                f"low, high = np.exp(q1 - {OUTLIER_IQR_K!r} * (q3 - q1)), np.exp(q3 + {OUTLIER_IQR_K!r} * (q3 - q1))",
            ]
            notes.append("long-tailed, so measured on the log scale")
        else:
            lines += [
                "q1, q3 = np.percentile(values, [25, 75])",
                f"low, high = q1 - {OUTLIER_IQR_K!r} * (q3 - q1), q3 + {OUTLIER_IQR_K!r} * (q3 - q1)",
            ]
        outside = "(values < low) | (values > high)"
        if c["few_values"]:
            lines.append(f"share = values.map(values.value_counts(normalize=True))  # few different values: only rare ones count")
            outside = f"({outside}) & (share < {OUTLIER_RARE_PCT / 100!r})"
            notes.append(f"few different values, so only values under {OUTLIER_RARE_PCT:g}% of rows count")
        lines += [
            f"outside = values[{outside}]",
            "print(f\"normal range {low:.4f} to {high:.4f}; {len(outside)} outside\")",
            "plt.boxplot(values, whis=(0, 100)); plt.show()",
            "outside.sort_values()",
        ]
        nb.markdown(f"**{_md(c['name'])}**: {c['outlier_count']:,} outlier(s) ({format_pct(c['outlier_pct'])})" + (f"; {'; '.join(notes)}" if notes else ""))
        nb.code("\n".join(lines), finding=f"outliers in {c['name']}",
                expect=[f"normal range {c['lower']:.4f} to {c['upper']:.4f}; {c['outlier_count']} outside"])

    if check.get("status") == "done" and check.get("rows"):
        rows = [r["row"] - 1 for r in check["rows"][:ROWS_SHOWN]]
        nb.markdown(
            f"**Unusual combinations:** {check['unusual_count']:,} row(s) ({format_pct(check['unusual_pct'])}) are far from how "
            f"{', '.join(_md(c) for c in check['columns'])} usually go together (robust Mahalanobis distance, see the report)."
            + (" Caution: far more than expected; the columns may follow a curve or groups this check can't model." if check.get("warning") else "")
            + f" The {len(rows)} most unusual:"
        )
        nb.code(f"df.iloc[{rows!r}][{check['columns']!r}]", finding="most unusual rows")


# --- the report's charts, each with a cell that counts its numbers again ---

def _chart_output(chart: Mapping[str, Any]) -> Any:
    """The chart as a saved output, so it shows as soon as the notebook opens (Jupyter, VS Code), before running."""
    figure = chart["figure"]
    layout = {**figure.get("layout", {}), "title": {"text": chart["title"]}, "template": "plotly_white"}
    return nbformat.v4.new_output("display_data", data={
        "application/vnd.plotly.v1+json": {"data": figure.get("data", []), "layout": layout},
        "text/plain": f"Chart: {chart['title']} (run this cell to draw it)",
    })


def _f4(value: Any) -> str:
    return f"{float(value):.4f}"


def _dates_code(df: pd.DataFrame, positions: Mapping[str, int], check: Mapping[str, Any]) -> str:
    """Code reading a date column into `dates` exactly as the report did (same format, same day/month order)."""
    col = _col(df, positions[check["column"]])
    if check.get("format"):
        parse = f"pd.to_datetime(raw.dropna().astype(str), format={check['format']!r}, errors='coerce')"
    else:
        parse = f"pd.to_datetime(raw.dropna().astype(str), format='mixed', dayfirst={bool(check.get('dayfirst'))!r}, errors='coerce')"
    return (
        f"raw = {col}\n"
        f"dates = raw if pd.api.types.is_datetime64_any_dtype(raw) else {parse}.reindex(raw.index)\n"
        "if getattr(dates.dt, 'tz', None) is not None:\n    dates = dates.dt.tz_localize(None)\n"
    )


def _check_code(df: pd.DataFrame, chart: Mapping[str, Any]) -> Optional[tuple]:
    """(code, expected printed text) re-counting one chart from the file, or None for a chart without a recipe
    (reports made before charts recorded how they were counted)."""
    check = chart.get("check")
    if not check:
        return None
    positions = {str(n): i for i, n in enumerate(df.columns)}
    names = [str(n) for n in [check.get("column"), check.get("x"), check.get("y"), check.get("group"), check.get("number"),
                              check.get("rows"), check.get("split"), check.get("target"), *check.get("columns", [])] if n is not None]
    if any(n not in positions for n in names):
        return None
    traces = chart["figure"].get("data", [])
    first = traces[0] if traces else {}
    kind = check["type"]

    if kind == "missing":
        cols = [_col(df, positions[n]) for n in check["columns"]]
        lines = [f"for name, column in zip({check['columns']!r}, [{', '.join(cols)}]):",
                 "    print(f'{name}: {column.isna().mean() * 100:.4f}% missing')"]
        expect = [f"{n}: {_f4(y)}% missing" for n, y in zip(check["columns"], first.get("y", []))]
        return "\n".join(lines), expect

    if kind == "missing_together":
        cols = ", ".join(_col(df, positions[n]) for n in check["columns"])
        lines = [f"names, columns = {check['columns']!r}, [{cols}]",
                 "for i in range(len(names)):",
                 "    for j in range(i + 1, len(names)):",
                 "        either = (columns[i].isna() | columns[j].isna()).sum()",
                 "        if either:",
                 "            both = (columns[i].isna() & columns[j].isna()).sum()",
                 "            print(f'{names[i]} & {names[j]}: {both / either:.4f} of rows missing either are missing both')"]
        z = first.get("z", [])
        expect = [f"{a} & {b}: {_f4(z[i][j])} of rows" for i, a in enumerate(check["columns"])
                  for j, b in enumerate(check["columns"]) if j > i and z[i][j] is not None]
        return "\n".join(lines), expect

    if kind == "correlation":
        cols = ", ".join(_col(df, positions[n]) for n in check["columns"])
        lines = [f"numbers = pd.concat([{cols}], axis=1, keys={check['columns']!r}).apply(pd.to_numeric, errors='coerce')",
                 "grid = numbers.corr()",
                 "for i, a in enumerate(grid.columns):",
                 "    for b in grid.columns[i + 1:]:",
                 "        print(f'{a} & {b}: Pearson {grid.loc[a, b]:.4f}')",
                 "grid.round(2)"]
        z = first.get("z", [])
        expect = [f"{a} & {b}: Pearson {_f4(z[i][j])}" for i, a in enumerate(check["columns"])
                  for j, b in enumerate(check["columns"]) if j > i and z[i][j] is not None]
        return "\n".join(lines), expect

    if kind == "value_counts":
        col = _col(df, positions[check["column"]])
        lines = [f"counts = {col}.value_counts()",
                 "print(f'{counts.size} different values')",
                 f"for value, count in counts.head({VALUES_LISTED}).items():",
                 "    print(f'{value}: {count} rows')"]
        ys = first.get("y", [])
        return "\n".join(lines), ([f": {int(ys[0])} rows"] if ys else [])

    if kind == "histogram":
        col = _col(df, positions[check["column"]])
        edges = "np.geomspace(values.min(), values.max(), BARS + 1)" if check.get("log") else "np.histogram_bin_edges(values, bins=BARS)"
        lines = [f"values = pd.to_numeric({col}, errors='coerce').replace([np.inf, -np.inf], np.nan).dropna().astype(float)",
                 f"BARS = {len(first.get('y', []))}",
                 f"counts, edges = np.histogram(values, bins={edges})",
                 "print(f'{len(values)} values from {values.min():g} to {values.max():g}, median {values.median():g}')",
                 "print('rows per bar:', counts.tolist())"]
        return "\n".join(lines), [f"rows per bar: {[int(v) for v in first.get('y', [])]}"]

    if kind == "scatter":
        x, y = _col(df, positions[check["x"]]), _col(df, positions[check["y"]])
        lines = [f"x, y = {x}, {y}",
                 "print(f'{x.notna().sum()} and {y.notna().sum()} values; Pearson {x.corr(y):.4f}')"]
        if chart.get("sampled"):
            lines.append(f"# The report draws a random {chart['sampled']['shown']:,} of these rows, so the chart stays quick")
        return "\n".join(lines), []

    if kind == "group_averages":
        number, group = _col(df, positions[check["number"]]), _col(df, positions[check["group"]])
        lines = [f"averages = {number}.groupby({group}).agg(['mean', 'count']).sort_values('mean', ascending=False)",
                 f"for name, row in averages.head({VALUES_LISTED}).iterrows():",
                 "    print(f\"{name}: average {row['mean']:.4f} ({int(row['count'])} rows)\")"]
        xs, ys, counts = first.get("x", []), first.get("y", []), first.get("customdata", [])
        expect = [f"average {_f4(ys[0])} ({int(counts[0])} rows)"] if xs and counts and not str(xs[0]).startswith("other (") else []
        return "\n".join(lines), expect

    if kind == "group_shares":
        rows, split = _col(df, positions[check["rows"]]), _col(df, positions[check["split"]])
        lines = [f"shares = pd.crosstab({rows}, {split}, normalize='index') * 100",
                 f"for name, row in shares.head({VALUES_LISTED}).iterrows():",
                 "    print(name, '->', ', '.join(f'{value}: {share:.4f}%' for value, share in row.items()))"]
        xs, ys = first.get("x", []), first.get("y", [])
        named = str(first.get("name", ""))
        expect = ([f"{named}: {_f4(ys[0])}%"] if xs and ys and not named.startswith("other (") and not str(xs[0]).startswith("other (") else [])
        return "\n".join(lines), expect

    if kind == "box":
        col = _col(df, positions[check["column"]])
        lines = [f"values = pd.to_numeric({col}, errors='coerce').replace([np.inf, -np.inf], np.nan).dropna().astype(float)"]
        if check.get("without") is not None:
            lines.append(f"values = values[values != {float(check['without'])!r}]  # the value most rows share is left out, as in the report")
        lines += ["q1, median, q3 = np.percentile(values, [25, 50, 75])",
                  "print(f'quartiles {q1:.4f}, {median:.4f}, {q3:.4f}')"]
        box = first
        expect = [f"quartiles {_f4(box['q1'][0])}, {_f4(box['median'][0])}, {_f4(box['q3'][0])}"] if box.get("q1") else []
        return "\n".join(lines), expect

    if kind == "time_counts":
        lines = [_dates_code(df, positions, check).rstrip(),
                 f"counts = dates.dropna().to_frame('date').groupby(pd.Grouper(key='date', freq={check['freq']!r})).size()",
                 "print(f'{dates.notna().sum():,} dated rows from {dates.min().date()} to {dates.max().date()}')",
                 "print('rows per period:', counts.tolist())"]
        return "\n".join(lines), [f"rows per period: {[int(v) for v in first.get('y', [])]}"]

    if kind == "time_target":
        target = _col(df, positions[check["target"]])
        lines = [_dates_code(df, positions, check).rstrip(), f"target = {target}"]
        if check.get("event_count") is not None:
            lines += ["counts = target.value_counts()",
                      "event = counts.index[-1]  # the less common of its two values",
                      "values = 100 * (target == event).astype(float).where(target.notna())"]
        else:
            lines.append("values = pd.to_numeric(target, errors='coerce')")
        lines += [f"per_period = pd.DataFrame({{'date': dates, 'v': values}}).dropna().groupby(pd.Grouper(key='date', freq={check['freq']!r}))['v'].mean()",
                  "print('per period:', [round(v, 4) for v in per_period.dropna()])"]
        ys = [round(float(v), 4) for v in first.get("y", []) if v is not None]
        return "\n".join(lines), [f"per period: {ys}"]
    return None


def _chart_cells(nb: _Notebook, df: pd.DataFrame, chart: Mapping[str, Any]) -> None:
    """One chart: its title and caption, the chart itself (shown before running), then its numbers counted again."""
    nb.markdown(f"#### {_md(chart['title'])}\n\n{_md(chart.get('caption', ''))}")
    figure_json = json.dumps(chart["figure"], allow_nan=False, separators=(",", ":"))
    nb.code(f"show_chart({figure_json!r}, {str(chart['title'])!r})", outputs=[_chart_output(chart)])
    counted = _check_code(df, chart)
    if counted is not None:
        code, expect = counted
        nb.code("# The numbers behind this chart, counted again from your file\n" + code,
                finding=f"chart {chart['id']}", expect=expect)


def _flag_cells(nb: _Notebook, df: pd.DataFrame, flags: Sequence[ColumnFlag], dayfirst: Optional[bool]) -> None:
    """"Spotted in your data": each card's numbers, counted again."""
    positions = {str(n): i for i, n in enumerate(df.columns)}
    flags = [f for f in flags if f.column in positions]
    if not flags:
        return
    nb.markdown("## Spotted in your data")
    for flag in flags:
        col = _col(df, positions[flag.column])
        nb.markdown(f"**{_md(flag.column)}**: {_md(flag.detail)}")
        if flag.kind == "skewed_distribution":
            code = (f"values = {col}.dropna()\n"
                    "print(f'(skew {values.skew():.2f}): mean {values.mean():,.2f} vs median {values.median():,.2f}, '\n"
                    "      f'range {values.min():,.2f} to {values.max():,.2f}')")
            found = re.search(r"\(skew .*", flag.detail)
        elif flag.kind == "class_imbalance":
            code = (f"counts = {col}.value_counts(dropna=True)\n"
                    "print(f\"minority class '{counts.idxmin()}' is {counts.min() / counts.sum():.1%} of rows \"\n"
                    "      f'({counts.min():,} of {counts.sum():,})')")
            found = re.search(r"minority class .*", flag.detail)
        elif flag.kind == "date_column":
            check = {"column": flag.column, "format": date_format_used(df.iloc[:, positions[flag.column]], dayfirst),
                     "dayfirst": bool(dayfirst)}
            code = (_dates_code(df, positions, check)
                    + "present = raw.dropna()\n"
                    + "print(f'{dates[present.index].notna().mean():.0%} of values parse as dates, '\n"
                    + "      f'ranging from {dates.min().date()} to {dates.max().date()}')")
            found = re.search(r"\d+% of values parse as dates, ranging from \S+ to [\d-]+", flag.detail)
        else:
            continue
        nb.code(code, finding=f"{flag.kind} in {flag.column}", expect=[found.group(0)] if found else [])


# Where in this notebook each kind of fact is re-checked, by the fact's letter (D6, M3, C10, O5)
RECHECKED_IN = {"D": "Overview", "M": "Missing values", "C": "Relationships between columns", "O": "Outliers"}


def _insight_line(insight: Union[str, Insight]) -> str:
    if isinstance(insight, str):
        return _md(insight).strip()
    sections = list(dict.fromkeys(RECHECKED_IN[f[0]] for f in insight.fact_ids if f[:1] in RECHECKED_IN))
    key = "**Key finding.** " if insight.key_finding else ""
    where = f" *Measured again in: {', '.join(sections)}.*" if sections else ""
    return f"{key}**{_md(insight.headline).strip()}** {_md(insight.detail).strip()}{where}"


def _insight_cells(nb: _Notebook, df: pd.DataFrame, insights: Sequence[Union[str, Insight]],
                   charts: Sequence[Mapping[str, Any]]) -> None:
    """The report's insights in its order, each followed by its charts, as on the report page: a chart appears once,
    with the first insight that points to it. Charts no insight points to follow under "More about your data"."""
    by_id = {c["id"]: c for c in charts}
    shown: Dict[str, int] = {}
    written = [i for i in insights if (_insight_line(i) if isinstance(i, str) else True)]
    if written:
        nb.markdown("## Insights")
    for insight in written:
        if isinstance(insight, str):
            nb.markdown(f"- {_insight_line(insight)}")
            continue
        sections = list(dict.fromkeys(RECHECKED_IN[f[0]] for f in insight.fact_ids if f[:1] in RECHECKED_IN))
        nb.markdown(
            f"### {insight.number}. {_md(insight.headline).strip()}\n\n"
            + ("**Key finding.** " if insight.key_finding else "") + _md(insight.detail).strip()
            + (f" *Measured again in Detailed checks: {', '.join(sections)}.*" if sections else "")
        )
        later = []
        for chart_id in insight.charts:
            chart = by_id.get(chart_id)
            if chart is None:
                continue
            if chart_id in shown:
                later.append(f"*See \"{_md(chart['title'])}\" with insight {shown[chart_id]} above.*")
                continue
            shown[chart_id] = insight.number
            _chart_cells(nb, df, chart)
        if later:
            nb.markdown("\n\n".join(later))

    rest = [c for c in charts if c["id"] not in shown]
    if rest:
        nb.markdown(f"## {MORE_CHARTS_TITLE}\n\n{MORE_CHARTS_NOTE}" if shown else "## Charts")
        for chart in rest:
            _chart_cells(nb, df, chart)


def _suggestion_cells(nb: _Notebook, suggestions: Optional[HypothesisResult]) -> None:
    """What to test next and the suggested models, as text (the model names are real scikit-learn classes)."""
    if suggestions is None:
        return
    if suggestions.hypotheses:
        lines = [f"{h.number}. **{_md(h.statement).strip()}** How to check it: {_md(h.how_to_check).strip()}"
                 for h in suggestions.hypotheses]
        nb.markdown("## What to test next\n\n" + "\n".join(lines))
    title = "Ways to find groups" if suggestions.section == "groups" else "Models to try"
    readiness = suggestions.readiness
    notes = [f"- {_md(line).strip()}" for line in readiness.reasons + readiness.cautions]
    models = [f"{m.number}. **{_md(m.display_name)}** (scikit-learn `{m.class_name}`): {_md(m.why).strip()}"
              for m in suggestions.models]
    hint = ["Choose a column to predict and re-run to get model suggestions."] if suggestions.choose_target_hint else []
    if notes or models or hint:
        parts = [f"## {title}"]
        if notes:
            heading = "**Not ready for a model:**" if readiness.level == "not_ready" else "**Before you train a model:**"
            parts.append(heading + "\n" + "\n".join(notes))
        if models:
            parts.append("\n".join(models))
        parts += hint
        nb.markdown("\n\n".join(parts))


# --- entry point ---

def generate_notebook(
    loaded: LoadedFile,
    dataset_name: str,
    report_id: str,
    tool_payloads: Optional[Mapping[str, Mapping[str, Any]]] = None,
    insights: Optional[Sequence[Union[str, Insight]]] = None,
    output_dir: Optional[str] = None,
    suggestions: Optional[HypothesisResult] = None,
    flags: Optional[Sequence[ColumnFlag]] = None,
    date_dayfirst: Optional[bool] = None,
) -> ToolResult:
    """Write reports/<report_id>/notebook.ipynb (or into `output_dir`, if given) and return what it contains.

    The notebook reads the file with the settings Strata detected, then follows the report: what was spotted,
    each insight with its charts (the report's own Plotly figures, saved so they show before running), every
    other chart, and the detailed checks. Each chart is followed by a few lines of pandas whose printed numbers
    match it. Text from the upload or the LLM is only placed in Markdown, cleaned of links, images and HTML;
    code cells are built only from tool results, with every value written as a quoted Python literal (a chart's
    figure is one JSON string). Every code cell is compile-checked before the file is written.
    """
    try:
        if not REPORT_ID.match(report_id):
            raise ValueError("report_id may only contain letters, digits, '-' and '_'")
        payloads = tool_payloads or {}
        df = loaded.df

        nb = _Notebook()
        _load_cells(nb, loaded, dataset_name)
        nb.markdown("## Overview")
        nb.code("print(df.dtypes)\ndf.describe(include='all').T")
        _flag_cells(nb, df, flags or [], date_dayfirst)
        _insight_cells(nb, df, insights or [], payloads.get("visualization_analyzer", {}).get("charts", []))
        _suggestion_cells(nb, suggestions)
        # The tools' own measurements, each re-computed: the facts the insights were written from
        before = len(nb.cells)
        _missing_cells(nb, df, payloads.get("missing_value_analyzer", {}))
        _relationship_cells(nb, df, payloads.get("correlation_analyzer", {}))
        _outlier_cells(nb, df, payloads.get("outlier_analyzer", {}))
        if len(nb.cells) > before:
            nb.cells.insert(before, nbformat.v4.new_markdown_cell(
                "# Detailed checks\n\nThe measurements the insights were written from, each computed again."))
            for check in nb.checks:
                if check["cell"] >= before:
                    check["cell"] += 1

        notebook = nbformat.v4.new_notebook()
        notebook.cells = nb.cells
        notebook.metadata["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
        nbformat.validate(notebook)

        folder = Path(output_dir) if output_dir else Path(REPORTS_DIR) / report_id
        folder.mkdir(parents=True, exist_ok=True)
        nbformat.write(notebook, str(folder / NOTEBOOK_FILE))  # nbformat always writes UTF-8

        findings = len(nb.checks) - 1  # the first check is the file loading
        payload = {"file": NOTEBOOK_FILE, "cells": len(nb.cells), "findings_checked": findings, "checks": nb.checks}
        charts = sum(1 for c in nb.cells if c.cell_type == "code" and c.source.startswith("show_chart("))
        payload["charts"] = charts
        summary = (f"Notebook ({NOTEBOOK_FILE}): loads the file as Strata did, shows the report's {charts} chart(s) "
                   f"and re-checks {findings} finding(s) with short pandas code")
        return ToolResult(tool_name=TOOL_NAME, success=True, payload=payload, summary=summary)
    except SyntaxError as exc:
        logger.exception("notebook_generator produced invalid code")
        return ToolResult(tool_name=TOOL_NAME, success=False, payload={}, summary="", error=f"The notebook failed its code check: {exc}")
    except Exception as exc:
        logger.exception("notebook_generator failed")
        return ToolResult(tool_name=TOOL_NAME, success=False, payload={}, summary="", error=str(exc))
