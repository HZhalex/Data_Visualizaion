"""Axis 3 chart: Seniority gap comparison across benchmark countries (Chart 05)."""

from __future__ import annotations

from pathlib import Path

import matplotlib
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from configs import viz_style

SENIORITY_ORDER: tuple[str, ...] = (
    "intern",
    "fresher",
    "junior",
    "mid",
    "senior",
    "lead_manager",
    "unspecified",
)


def _read_csv_safe(path: Path) -> pd.DataFrame:
    """Read a mart CSV safely, returning an empty DataFrame when missing or empty.

    Args:
        path: Path to CSV mart file.

    Returns:
        Loaded DataFrame or empty DataFrame.
    """
    if not path.exists() or path.stat().st_size == 0:
        return pd.DataFrame()
    return pd.read_csv(path)


def plot_seniority_gap_comparison(marts_dir: Path, figures_dir: Path) -> tuple[Path, Path]:
    """Render Chart 05: 100% Stacked Horizontal Bar comparing seniority structure by country.

    Args:
        marts_dir: Directory containing ``mart_t2_seniority_by_country.csv``.
        figures_dir: Destination directory for PNG (300 DPI) and SVG outputs.

    Returns:
        Tuple of ``(png_path, svg_path)``.
    """
    viz_style.apply_pub_style()
    df = _read_csv_safe(marts_dir / "mart_t2_seniority_by_country.csv")
    fig, ax = plt.subplots(figsize=(12.0, 6.6))

    if df.empty:
        ax.text(
            0.5,
            0.5,
            "Chưa có dữ liệu cấp bậc Luồng 2 tại 05_marts/",
            ha="center",
            va="center",
            color=viz_style.TEXT_MUTED,
            transform=ax.transAxes,
        )
        ax.set_xticks([])
        ax.set_yticks([])
        viz_style.style_axes(ax, grid_axis="none")
        footer = "Nguồn: Luồng 2 — Tin tuyển dụng IT (chưa có dữ liệu)."
    else:
        pivot = df.pivot_table(
            index="country",
            columns="seniority",
            values="share_pct",
            aggfunc="sum",
            fill_value=0.0,
        )
        present_levels = [lv for lv in SENIORITY_ORDER if lv in pivot.columns]
        pivot = pivot[present_levels]
        row_sums = pivot.sum(axis=1).replace(0, 1.0)
        pivot = pivot.div(row_sums, axis=0) * 100.0

        sample_sizes = df.groupby("country")["sample_size_n"].max()
        peers = [c for c in sample_sizes.sort_values(ascending=True).index if c != "VN"]
        order = [*peers, "VN"] if "VN" in pivot.index else peers
        pivot = pivot.loc[order]

        country_meta = (
            df.drop_duplicates("country")
            .set_index("country")[["country_vi", "sample_size_n", "low_n_flag"]]
            .to_dict(orient="index")
        )
        level_labels = (
            df.drop_duplicates("seniority").set_index("seniority")["seniority_vi"].to_dict()
        )
        y_labels = [
            f"{country_meta[c]['country_vi']} (n={int(country_meta[c]['sample_size_n']):,})"
            f"{' *' if bool(country_meta[c]['low_n_flag']) else ''}"
            for c in pivot.index
        ]

        left = pd.Series(0.0, index=pivot.index)
        for lv in present_levels:
            vals = pivot[lv]
            color = viz_style.SENIORITY_PALETTE.get(lv, "#CED4DA")
            bars = ax.barh(
                y_labels,
                vals,
                left=left,
                color=color,
                height=0.62,
                label=level_labels.get(lv, lv),
            )
            text_color = (
                "#FFFFFF" if lv in ("mid", "senior", "lead_manager") else viz_style.TEXT_PRIMARY
            )
            for bar, pct in zip(bars, vals, strict=False):
                if pct >= 8.5:
                    ax.text(
                        bar.get_x() + bar.get_width() / 2.0,
                        bar.get_y() + bar.get_height() / 2.0,
                        f"{pct:.0f}%",
                        ha="center",
                        va="center",
                        fontsize=8.0,
                        color=text_color,
                        fontweight="bold",
                    )
            left = left + vals

        for tick_label, code in zip(ax.get_yticklabels(), pivot.index, strict=False):
            if code == "VN":
                tick_label.set_color(viz_style.VN_COLOR)
                tick_label.set_fontweight("bold")

        ax.set_xlim(0, 100)
        ax.set_xlabel("Tỷ trọng theo cấp bậc kinh nghiệm (%)")
        ax.legend(
            loc="upper center",
            bbox_to_anchor=(0.5, -0.11),
            ncol=4,
            frameon=False,
            fontsize=8.5,
        )
        viz_style.style_axes(ax, grid_axis="x")

        total_n = int(df.drop_duplicates("country")["sample_size_n"].sum())
        warn_txt = " | * Cảnh báo LOW_N (n < 200)." if bool(df["low_n_flag"].any()) else ""
        footer = (
            f"Nguồn: Luồng 2 — Tin tuyển dụng thực tế 2026 (it_confirmed, loại trùng fp_key) | "
            f"Tổng cỡ mẫu n = {total_n:,} tin{warn_txt}"
        )

    viz_style.add_chart_chrome(
        fig,
        "Khoảng cách cấp bậc tuyển dụng: Tỷ trọng Fresher/Junior so với Mid và Senior/Lead",
        "Luồng 2 — Cơ cấu 100% cấp bậc yêu cầu trong tin tuyển dụng CNTT năm 2026 theo quốc gia",
        footer,
        top_margin=0.84,
        bottom_margin=0.22,
    )
    return viz_style.save_figure(fig, figures_dir / "05_seniority_gap_comparison")
