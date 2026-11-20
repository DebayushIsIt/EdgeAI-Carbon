from __future__ import annotations

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK_2 = "#52514e"
MUTED = "#898781"
GRID = "#e1e0d9"
AXIS = "#c3c2b7"
BAND = "#f0efec"

from .palette import NODE_COLOR, NODE_LABEL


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
    ax.plot([x], [y], marker="o", markersize=size, color=color, markeredgecolor=SURFACE,
            markeredgewidth=2, linestyle="none", zorder=zorder)


def end_label(ax, x, y, text, dx=6, dy=0, ha="left", color=INK_2, **kw):
    ax.annotate(text, (x, y), xytext=(dx, dy), textcoords="offset points", ha=ha, va="center",
                color=color, fontsize=9, **kw)


def title(fig, main: str, sub: str) -> None:
    h = fig.get_figheight()
    fig.text(0.01, 1 - 0.08 / h, main, ha="left", va="top", color=INK, fontsize=12.5, fontweight="bold")
    fig.text(0.01, 1 - 0.40 / h, sub, ha="left", va="top", color=INK_2, fontsize=9.5)
