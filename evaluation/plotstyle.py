"""Shared chart style for report figures (static PNG, light surface).

Follows the dataviz method: colour follows the node (same slot in every chart),
2 px lines, >= 8 px markers with a 2 px surface ring, solid hairline grid, text in
ink tokens (never the series colour), direct labels plus a legend, one y-axis.
Palette slots 1-5 validated with validate_palette.js (light): all hard checks pass;
aqua/yellow/magenta are below 3:1 on the surface, so every chart carries direct
labels and the numbers are also in summary.md (the table view).
"""

from __future__ import annotations

import os

# one BLAS thread: charts need no parallel maths, and on a laptop with little free
# commit memory OpenBLAS can fail to allocate per-thread buffers
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK_2 = "#52514e"
MUTED = "#898781"
GRID = "#e1e0d9"
AXIS = "#c3c2b7"
BAND = "#f0efec"          # neutral wash for annotated regions

# colour follows the entity, in fixed slot order
NODE_COLOR = {
    "edge1": "#2a78d6",      # slot 1 blue    - the phone
    "mumbai": "#eb6834",     # slot 2 orange
    "us_east_1": "#1baf7a",  # slot 3 aqua
    "stockholm": "#eda100",  # slot 4 yellow
    "edge2": "#e87ba4",      # slot 5 magenta
}
NODE_LABEL = {"edge1": "Phone (edge1)", "edge2": "Edge 2", "mumbai": "Mumbai",
              "us_east_1": "us-east-1", "stockholm": "Stockholm"}


def setup() -> None:
    plt.rcParams.update({
        "font.family": ["Segoe UI", "DejaVu Sans", "sans-serif"],
        "font.size": 10,
        "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
        "axes.edgecolor": AXIS, "axes.linewidth": 1.0, "axes.labelcolor": INK_2,
        "axes.titlecolor": INK, "axes.titlesize": 11, "axes.titleweight": "bold",
        "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "grid.linestyle": "-",
        "axes.spines.top": False, "axes.spines.right": False,
        "xtick.color": MUTED, "ytick.color": MUTED, "xtick.labelcolor": INK_2, "ytick.labelcolor": INK_2,
        "legend.frameon": False, "legend.labelcolor": INK_2,
        "lines.linewidth": 2.0, "lines.solid_capstyle": "round", "lines.solid_joinstyle": "round",
    })


def marker(ax, x, y, color, size=8, zorder=5):
    """>= 8 px dot with a 2 px surface ring."""
    ax.plot([x], [y], marker="o", markersize=size, color=color, markeredgecolor=SURFACE,
            markeredgewidth=2, linestyle="none", zorder=zorder)


def end_label(ax, x, y, text, dx=6, dy=0, ha="left", color=INK_2, **kw):
    ax.annotate(text, (x, y), xytext=(dx, dy), textcoords="offset points", ha=ha, va="center",
                color=color, fontsize=9, **kw)


def title(fig, main: str, sub: str) -> None:
    h = fig.get_figheight()                     # fixed spacing in inches, whatever the height
    fig.text(0.01, 1 - 0.08 / h, main, ha="left", va="top", color=INK, fontsize=12.5, fontweight="bold")
    fig.text(0.01, 1 - 0.40 / h, sub, ha="left", va="top", color=INK_2, fontsize=9.5)
