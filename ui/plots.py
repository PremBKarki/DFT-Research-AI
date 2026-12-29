"""One description of a plot, drawn interactively by Plotly and exported by Matplotlib."""

import csv
import io
import re
from dataclasses import dataclass, field

import numpy as np
import streamlit as st

# Found by a search: every pair stays distinct, also for red-green colour-blind readers, and each has a
# contrast of at least 3 : 1. The tests check both, so measure before you change one. The order is fixed.
LIGHT = ("#1824e4", "#c01800", "#0c9c9c", "#b48400", "#900090", "#0c6c3c", "#9c78fc", "#fc4884")
DARK = ("#6090fc", "#e4003c", "#3ca884", "#d88400", "#905490", "#007800", "#9c00fc", "#f03ccc")
DASHES = {"solid": "-", "dash": "--", "dot": ":"}
SYMBOLS = (("circle", "o"), ("square", "s"), ("diamond", "D"), ("triangle-up", "^"))


@dataclass
class Line:
    name: str
    x: np.ndarray  # NaN breaks the line
    y: np.ndarray
    color: int = 0
    dash: str = "solid"
    marks: str = "lines"  # "lines", "markers" or "lines+markers"
    labels: list[str] | None = None  # shown when pointing at a marker
    symbol: int = 0


@dataclass
class Plot:
    x_label: str
    y_label: str
    lines: list[Line]
    x_range: tuple[float, float] | None = None
    y_range: tuple[float, float] | None = None
    ticks: list[tuple[float, str]] = field(default_factory=list)  # named places on x
    names: list[str] | None = None  # formulas of materials that x counts, instead of a quantity
    zero_x: bool = False  # mark x = 0
    zero_y: bool = False


def show(plot: Plot, key: str) -> None:
    """Draw the plot, with downloads for papers and further analysis."""
    st.plotly_chart(interactive(plot), key=f"{key}_plot", width="stretch")
    with st.popover("Download plot"):
        for kind in ("png", "pdf", "svg"):
            st.download_button(
                kind.upper(), lambda kind=kind: export(plot, kind), f"{key}.{kind}",
                key=f"{key}_{kind}", on_click="ignore",
            )
        st.download_button(
            "Data (CSV)", lambda: to_csv(plot), f"{key}.csv", key=f"{key}_csv", on_click="ignore"
        )


def interactive(plot: Plot):
    import plotly.graph_objects as go
    import plotly.io as pio

    # Plotly would use orjson, whose versions up to 3.13.0 can write outside their memory
    # (CVE-2026-111186, CVE-2026-120506). Names in a plot can come from uploaded files.
    pio.json.config.default_engine = "json"

    dark = st.context.theme.type == "dark"
    colors, guide = (DARK, "#9c9c9c") if dark else (LIGHT, "#666666")
    figure = go.Figure()
    for line in plot.lines:
        figure.add_scatter(
            x=line.x, y=line.y, name=line.name, mode=line.marks, text=line.labels,
            line={"color": colors[line.color % len(colors)], "width": 2, "dash": line.dash},
            marker={"size": 9, "symbol": SYMBOLS[line.symbol][0]},
            hovertemplate=("%{text}<br>" if line.labels else "")
            + ("%{y:.4g}" if plot.names else "%{x:.4g}, %{y:.4g}"),
        )
    for place, _ in plot.ticks:
        figure.add_vline(x=place, line_width=1, line_color=guide, opacity=0.5)
    if plot.zero_x:
        figure.add_vline(x=0, line_width=1, line_dash="dash", line_color=guide)
    if plot.zero_y:
        figure.add_hline(y=0, line_width=1, line_dash="dash", line_color=guide)
    figure.update_layout(
        height=480,
        margin={"l": 10, "r": 10, "t": 30, "b": 10},
        showlegend=len(plot.lines) > 1,
        legend={"orientation": "h", "y": 1.02, "yanchor": "bottom"},
    )
    figure.update_xaxes(title=_subscript(plot.x_label, "<sub>", "</sub>"), range=plot.x_range, zeroline=False)
    figure.update_yaxes(title=_subscript(plot.y_label, "<sub>", "</sub>"), range=plot.y_range, zeroline=False)
    if plot.ticks:
        figure.update_xaxes(
            tickvals=[place for place, _ in plot.ticks],
            ticktext=[name for _, name in plot.ticks],
            showgrid=False,
        )
    if plot.names:
        figure.update_xaxes(tickvals=list(range(len(plot.names))), ticktext=[re.sub(r"(\d+)", r"<sub>\1</sub>", n) for n in plot.names],
                            range=(-0.5, len(plot.names) - 0.5))
    return figure


def _subscript(label: str, start: str, end: str) -> str:
    """Write E_F and E_VBM with a real subscript."""
    return re.sub(r"_(\w+)", lambda match: start + match[1] + end, label)


def export(plot: Plot, kind: str) -> bytes:
    """Return the plot as a PNG, PDF or SVG file in a style for papers."""
    from matplotlib.figure import Figure  # without pyplot: safe with several browser tabs

    figure = Figure(figsize=(6, 4.2), layout="constrained")
    axes = figure.add_subplot()
    for line in plot.lines:
        axes.plot(
            line.x, line.y, label=line.name, linewidth=1.3,
            linestyle=DASHES[line.dash] if "lines" in line.marks else "none",
            marker=SYMBOLS[line.symbol][1] if "markers" in line.marks else None, markersize=5,
            color=LIGHT[line.color % len(LIGHT)],
        )
    for place, _ in plot.ticks:
        axes.axvline(place, color="0.7", linewidth=0.7, zorder=0)
    if plot.zero_x:
        axes.axvline(0, color="0.4", linewidth=0.8, linestyle="--", zorder=0)
    if plot.zero_y:
        axes.axhline(0, color="0.4", linewidth=0.8, linestyle="--", zorder=0)
    axes.set_xlabel(_subscript(plot.x_label, r"$_\mathrm{", "}$"))
    axes.set_ylabel(_subscript(plot.y_label, r"$_\mathrm{", "}$"))
    if plot.ticks:
        axes.set_xticks(
            [place for place, _ in plot.ticks], [name for _, name in plot.ticks]
        )
        axes.set_xlim(plot.ticks[0][0], plot.ticks[-1][0])
    if plot.names:
        names = [re.sub(r"(\d+)", r"$_{\1}$", name) for name in plot.names]
        axes.set_xticks(range(len(names)), names)
        axes.set_xlim(-0.5, len(plot.names) - 0.5)
    if plot.x_range:
        axes.set_xlim(plot.x_range)
    if plot.y_range:
        axes.set_ylim(plot.y_range)
    if len(plot.lines) > 1:
        axes.legend(frameon=False, fontsize=9)
    target = io.BytesIO()
    figure.savefig(target, format=kind, dpi=300)
    return target.getvalue()


def to_csv(plot: Plot) -> bytes:
    target = io.StringIO()
    writer = csv.writer(target, lineterminator="\n")
    writer.writerow(["series", plot.x_label, plot.y_label])
    for line in plot.lines:
        for x, y in zip(line.x, line.y, strict=True):
            missing = np.isnan(x) or np.isnan(y)
            place = plot.names[int(x)] if plot.names else float(x)
            writer.writerow([line.name, "", ""] if missing else [line.name, place, float(y)])
    return target.getvalue().encode("utf-8-sig")  # so that Excel shows symbols correctly


def branches(x: np.ndarray, values: np.ndarray, breaks: list[int]) -> tuple:
    """Join all bands into one line, with gaps between bands and separate path parts."""
    parts_x, parts_y = [], []
    edges = [0, *breaks, len(x)]
    for band in values.T:
        for start, end in zip(edges, edges[1:], strict=False):
            parts_x += [x[start:end], [np.nan]]
            parts_y += [band[start:end], [np.nan]]
    return np.concatenate(parts_x), np.concatenate(parts_y)
