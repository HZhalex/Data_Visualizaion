"""Pipeline Step 08: Render all 8 publication-grade Vietnamese charts (PNG 300 DPI + SVG).

Reads exclusively from ``data/05_marts/mart_*.csv`` and delegates rendering to
the four plotting modules in ``src/viz/``.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from viz.plot_market import plot_dev_growth_base100, plot_global_layoffs_vs_vn_volume
from viz.plot_roles import plot_roles_structure_comparison
from viz.plot_seniority import plot_seniority_gap_comparison
from viz.plot_tech_workmode import (
    plot_tech_cooccurrence_heatmap,
    plot_tech_rank_bump,
    plot_vn_geographic_concentration,
    plot_workmode_trends_and_snapshot,
)


def run_step(marts_dir: Path, figures_dir: Path) -> list[tuple[Path, Path]]:
    """Render all 8 publication charts as paired PNG (300 DPI) and SVG files.

    Args:
        marts_dir: Input directory containing ``mart_*.csv`` files.
        figures_dir: Output directory (``outputs/figures``).

    Returns:
        List of 8 ``(png_path, svg_path)`` tuples produced.
    """
    figures_dir.mkdir(parents=True, exist_ok=True)
    renderers = (
        plot_dev_growth_base100,
        plot_global_layoffs_vs_vn_volume,
        plot_tech_rank_bump,
        plot_roles_structure_comparison,
        plot_seniority_gap_comparison,
        plot_tech_cooccurrence_heatmap,
        plot_workmode_trends_and_snapshot,
        plot_vn_geographic_concentration,
    )
    outputs: list[tuple[Path, Path]] = []
    for render_fn in renderers:
        png_path, svg_path = render_fn(marts_dir, figures_dir)
        outputs.append((png_path, svg_path))
        print(f"[step08] rendered {png_path.name} + {svg_path.name}")
    return outputs


def main() -> None:
    """CLI entrypoint for Pipeline Step 08.

    Returns:
        None.
    """
    parser = argparse.ArgumentParser(description="Step 08: Render 8 publication-grade charts")
    parser.add_argument("--marts-dir", type=Path, default=Path("data/05_marts"))
    parser.add_argument("--figures-dir", type=Path, default=Path("outputs/figures"))
    args = parser.parse_args()
    run_step(args.marts_dir, args.figures_dir)


if __name__ == "__main__":
    main()
