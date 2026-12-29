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
# Places of the names at the corners of a triangle: left, right and top
_CORNERS = ((0.0, -0.04, "top"), (1.0, -0.04, "top"), (0.5, 3**0.5 / 2 + 0.04, "bottom"))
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
    corners: tuple[str, ...] = ()  # names at the corners of a triangle with the side 1, instead of axes
    notes: list[tuple[float, float, str]] = field(default_factory=list)  # formulas beside points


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
            + ("" if plot.corners else "%{y:.4g}" if plot.names else "%{x:.4g}, %{y:.4g}"),
        )
    for place, _ in plot.ticks:
        figure.add_vline(x=place, line_width=1, line_color=guide, opacity=0.5)
    if plot.zero_x:
        figure.add_vline(x=0, line_width=1, line_dash="dash", line_color=guide)
    if plot.zero_y:
        figure.add_hline(y=0, line_width=1, line_dash="dash", line_color=guide)
    figure.update_layout(
        height=620 if plot.corners else 480,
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
    if plot.corners:
        figure.update_xaxes(visible=False, range=(-0.1, 1.1))
        figure.update_yaxes(visible=False, range=(-0.1, 0.96), scaleanchor="x")
        for (x, y, side), name in zip(_CORNERS, plot.corners, strict=True):
            figure.add_annotation(x=x, y=y, text=f"<b>{name}</b>", showarrow=False, yanchor=side)
    for x, y, name in plot.notes:
        figure.add_annotation(x=x, y=y, text=re.sub(r"(\d+)", r"<sub>\1</sub>", name), showarrow=False, yshift=14)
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
    if plot.corners:
        axes.set_axis_off()
        axes.set_aspect("equal")
        axes.set_xlim(-0.1, 1.1)
        axes.set_ylim(-0.1, 0.96)
        for (x, y, side), name in zip(_CORNERS, plot.corners, strict=True):
            axes.text(x, y, name, ha="center", va=side, fontweight="bold")
    for x, y, name in plot.notes:
        axes.annotate(re.sub(r"(\d+)", r"$_{\1}$", name), (x, y), xytext=(0, 5), textcoords="offset points",
                      ha="center", fontsize=8)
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


def crystal(structure):
    """Draw the atoms of one cell, its edges and the bonds inside it. Drag to turn it."""
    import plotly.graph_objects as go
    import plotly.io as pio
    from pymatgen.core.molecule_structure_comparator import CovalentRadius

    pio.json.config.default_engine = "json"  # see interactive()
    dark = st.context.theme.type == "dark"
    colors, guide = (DARK, "#9c9c9c") if dark else (LIGHT, "#666666")
    matrix = structure.lattice.matrix
    symbols = [site.specie.symbol for site in structure]
    fractions = structure.frac_coords % 1.0
    fractions[fractions > 1 - 1e-6] = 0.0
    places = fractions @ matrix
    figure = go.Figure()

    corners = [(np.array(start), axis) for axis in range(3) for start in np.ndindex(2, 2, 2) if not start[axis]]
    edges = [row for start, axis in corners
             for row in (start @ matrix, (start + np.eye(3)[axis]) @ matrix, [np.nan] * 3)]
    _path(figure, edges, "Cell", guide, 2)

    radii = np.array([CovalentRadius.radius.get(symbol, 1.5) for symbol in symbols])
    distances = np.linalg.norm(places[:, None] - places[None], axis=2)
    bonded = np.triu(distances <= 1.15 * (radii[:, None] + radii[None]), 1)
    metal = np.array([site.specie.is_metal for site in structure])
    if not metal.all():  # metal atoms of a compound such as TiO2 are close, but bonded through the others
        bonded &= ~(metal[:, None] & metal[None])
    near = np.argwhere(bonded)
    _path(figure, [row for i, j in near for row in (places[i], places[j], [np.nan] * 3)], "Bonds", guide, 5)

    for number, symbol in enumerate(dict.fromkeys(symbols)):
        chosen = np.array([other == symbol for other in symbols])
        x, y, z = places[chosen].T
        figure.add_scatter3d(  # atoms are moved into the cell, so its corners are the limits
            x=x, y=y, z=z, mode="markers", name=symbol, hovertemplate="%{x:.3f}, %{y:.3f}, %{z:.3f} Å",
            marker={"size": 6 + 6 * radii[chosen][0], "color": colors[number % len(colors)],
                    "line": {"width": 1, "color": guide}},
        )
    # Equal scales on all axes. The longest side has a fixed length, so that a tall cell fits.
    limits = np.array(_limits(matrix))
    size = limits[:, 1] - limits[:, 0]
    axes = {f"{axis}axis": {"visible": False, "range": ends}
            for axis, ends in zip("xyz", limits.tolist(), strict=True)}
    ratio = dict(zip("xyz", (1.5 * size / size.max()).tolist(), strict=True))
    figure.update_layout(
        height=460, margin={"l": 0, "r": 0, "t": 10, "b": 0}, legend={"orientation": "h", "y": 1.02},
        scene={"aspectmode": "manual", "aspectratio": ratio, **axes,
               "camera": {"projection": {"type": "orthographic"}, "eye": {"x": 1.5, "y": -1.7, "z": 0.7}}},
    )
    return figure


def _limits(matrix) -> list[list[float]]:
    corners = np.array([np.array(corner) @ matrix for corner in np.ndindex(2, 2, 2)])
    return np.stack([corners.min(axis=0), corners.max(axis=0)], axis=1).tolist()


def _path(figure, rows, name: str, color: str, width: int) -> None:
    if rows:
        x, y, z = np.array(rows, float).T
        figure.add_scatter3d(x=x, y=y, z=z, mode="lines", name=name, showlegend=False, hoverinfo="skip",
                             line={"color": color, "width": width})
