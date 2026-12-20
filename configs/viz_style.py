"""Publication-grade visualization style rules for Vietnamese IT workforce charts.

Grounds all charts in Cleveland & McGill (1984), Tamara Munzner's What-Why-How
framework, and Edward Tufte's Data-Ink Ratio principle.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib as mpl
import matplotlib.pyplot as plt
from matplotlib.axes import Axes
from matplotlib.figure import Figure

# Pre-attentive highlight for Vietnam; calm neutral tones for benchmark countries.
VN_COLOR: str = "#D62828"
VN_ACCENT_SOFT: str = "#F28482"
NEUTRAL_LIGHT: str = "#CBD5E1"
NEUTRAL_DARK: str = "#6C757D"

BENCHMARK_PALETTE: dict[str, str] = {
    "VN": VN_COLOR,
    "SG": "#457B9D",
    "US": "#495057",
    "DE": "#5C677D",
    "GB": "#6C757D",
    "JP": "#7F8C8D",
    "KR": "#8D99AE",
    "IN": "#95A5A6",
    "AU": "#ADB5BD",
    "CN": "#3D5A80",
}

WORK_MODE_PALETTE: dict[str, str] = {
    "remote": "#2A9D8F",
    "hybrid": "#457B9D",
    "onsite": "#8D99AE",
    "unspecified": "#CED4DA",
}

SENIORITY_PALETTE: dict[str, str] = {
    "intern": "#E9ECEF",
    "fresher": "#ADB5BD",
    "junior": "#74A9CF",
    "mid": "#3690C0",
    "senior": "#0570B0",
    "lead_manager": "#034E7B",
    "unspecified": "#DEE2E6",
}

CATEGORICAL_PALETTE: list[str] = [
    "#1D3557",
    "#457B9D",
    "#2A9D8F",
    "#E9C46A",
    "#F4A261",
    "#E76F51",
    "#6D597A",
    "#355070",
    "#B56576",
    "#8D99AE",
    "#52796F",
    "#84A59D",
    "#B08968",
    "#9C6644",
    "#CED4DA",
]

FONT_STACK: list[str] = ["DejaVu Sans", "Arial", "Segoe UI", "Noto Sans"]
DPI_PUBLICATION: int = 300
DEFAULT_FIGSIZE: tuple[float, float] = (11.5, 6.8)
GRID_ALPHA: float = 0.25
TEXT_PRIMARY: str = "#1B1F24"
TEXT_MUTED: str = "#57606A"
SPINE_COLOR: str = "#D0D7DE"


def apply_pub_style() -> None:
    """Configure global Matplotlib rcParams for Vietnamese publication figures.

    Returns:
        None.
    """
    params: dict[str, Any] = {
        "font.family": "sans-serif",
        "font.sans-serif": FONT_STACK,
        "axes.unicode_minus": False,
        "figure.facecolor": "#FFFFFF",
        "axes.facecolor": "#FFFFFF",
        "axes.edgecolor": SPINE_COLOR,
        "axes.linewidth": 0.8,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.color": "#94A3B8",
        "grid.alpha": GRID_ALPHA,
        "grid.linestyle": "--",
        "grid.linewidth": 0.6,
        "axes.axisbelow": True,
        "text.color": TEXT_PRIMARY,
        "axes.labelcolor": TEXT_PRIMARY,
        "xtick.color": TEXT_MUTED,
        "ytick.color": TEXT_MUTED,
        "xtick.labelsize": 9.5,
        "ytick.labelsize": 9.5,
        "axes.labelsize": 10.5,
        "legend.frameon": False,
        "legend.fontsize": 9.0,
        "savefig.dpi": DPI_PUBLICATION,
        "savefig.bbox": "tight",
    }
    mpl.rcParams.update(params)


def country_color(code: str) -> str:
    """Return the pre-attentive hex color assigned to a benchmark country.

    Args:
        code: Two-letter ISO country code (e.g. ``"VN"``, ``"US"``).

    Returns:
        Hex color string with Vietnam highlighted and other countries muted.
    """
    return BENCHMARK_PALETTE.get(code.upper(), "#ADB5BD")


def style_axes(ax: Axes, *, grid_axis: str = "y") -> None:
    """Apply clean Tufte-inspired spine and grid styling to a Matplotlib Axes.

    Args:
        ax: Target Matplotlib Axes object.
        grid_axis: Axis along which to show subtle dashed gridlines (``"x"``,
            ``"y"``, ``"both"``, or ``"none"``).

    Returns:
        None.
    """
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color(SPINE_COLOR)
    ax.spines["bottom"].set_color(SPINE_COLOR)
    ax.tick_params(length=3, color=SPINE_COLOR)
    if grid_axis == "none":
        ax.grid(False)
    else:
        ax.grid(True, axis=grid_axis, alpha=GRID_ALPHA, linestyle="--", linewidth=0.6)


def add_chart_chrome(
    fig: Figure,
    action_title: str,
    subtitle: str,
    footer: str,
    *,
    top_margin: float = 0.84,
    bottom_margin: float = 0.14,
) -> None:
    """Attach standardized Vietnamese Action Title, Subtitle, and Footer to a Figure.

    Args:
        fig: Matplotlib Figure to annotate.
        action_title: Vietnamese headline stating the main analytical takeaway.
        subtitle: Measurement unit, 2021-2026 scope, and Track 1/Track 2 label.
        footer: Data sources, sample size ``n = ...``, and bias/LOW_N warnings.
        top_margin: Upper subplot boundary leaving room for title and subtitle.
        bottom_margin: Lower subplot boundary leaving room for footer notes.

    Returns:
        None.
    """
    fig.subplots_adjust(top=top_margin, bottom=bottom_margin)
    fig.text(
        0.06,
        0.955,
        action_title,
        fontsize=13.5,
        fontweight="bold",
        color=TEXT_PRIMARY,
        ha="left",
        va="top",
    )
    fig.text(
        0.06,
        0.905,
        subtitle,
        fontsize=10.0,
        color=TEXT_MUTED,
        ha="left",
        va="top",
    )
    fig.text(
        0.06,
        0.02,
        footer,
        fontsize=8.2,
        color=TEXT_MUTED,
        ha="left",
        va="bottom",
    )


def save_figure(fig: Figure, output_stem: Path) -> tuple[Path, Path]:
    """Export a Matplotlib Figure as both 300 DPI PNG and vector SVG.

    Args:
        fig: Matplotlib Figure ready for export.
        output_stem: Target path without extension (or with extension stripped).

    Returns:
        Tuple of ``(png_path, svg_path)`` written to disk.
    """
    base = output_stem.with_suffix("")
    base.parent.mkdir(parents=True, exist_ok=True)
    png_path = base.with_suffix(".png")
    svg_path = base.with_suffix(".svg")
    fig.savefig(png_path, dpi=DPI_PUBLICATION, bbox_inches="tight", facecolor="#FFFFFF")
    fig.savefig(svg_path, bbox_inches="tight", facecolor="#FFFFFF")
    plt.close(fig)
    return png_path, svg_path
