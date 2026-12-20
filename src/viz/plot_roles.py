"""Axis 2 chart: Role family structure comparison across countries (Chart 04)."""

from __future__ import annotations

from pathlib import Path

import matplotlib
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from configs import viz_style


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


def _prepare_role_pivot(df: pd.DataFrame, top_k: int = 7) -> tuple[pd.DataFrame, list[str]]:
    """Build 100% stacked pivot grouping tail roles into 'Các nhóm chức danh khác'.

    Args:
        df: Loaded ``mart_t2_roles_by_country.csv`` DataFrame.
        top_k: Number of leading role families displayed individually.

    Returns:
        Tuple of ``(pivot_df_with_VN_first, ordered_role_labels_vi)``.
    """
    top_roles = (
        df.groupby("role_family_vi")["job_count"]
        .sum()
        .sort_values(ascending=False)
        .head(top_k)
        .index.tolist()
    )
    work = df.copy()
    other_label = "Các nhóm chức danh khác"
    work["role_plot"] = work["role_family_vi"].where(
        work["role_family_vi"].isin(top_roles), other_label
    )
    pivot = work.pivot_table(
        index="country",
        columns="role_plot",
        values="share_pct",
        aggfunc="sum",
        fill_value=0.0,
    ).astype(float)
    # Normalize each row cleanly to 100% to absorb rounding drift.
    row_sums = pivot.sum(axis=1).replace(0, 1.0)
    pivot = pivot.div(row_sums, axis=0) * 100.0

    # Pin Vietnam at the top (last row in horizontal barh) and sort peers by sample size.
    sample_sizes = df.groupby("country")["sample_size_n"].max()
    peers = [c for c in sample_sizes.sort_values(ascending=True).index if c != "VN"]
    order = [*peers, "VN"] if "VN" in pivot.index else peers
    ordered_cols = [*top_roles, other_label] if other_label in pivot.columns else top_roles
    return pivot.loc[order, ordered_cols], ordered_cols


def plot_roles_structure_comparison(marts_dir: Path, figures_dir: Path) -> tuple[Path, Path]:
    """Render Chart 04: 100% Stacked Horizontal Bar of IT role families by country.

    Args:
        marts_dir: Directory containing ``mart_t2_roles_by_country.csv``.
        figures_dir: Destination directory for PNG (300 DPI) and SVG outputs.

    Returns:
        Tuple of ``(png_path, svg_path)``.
    """
    viz_style.apply_pub_style()
    df = _read_csv_safe(marts_dir / "mart_t2_roles_by_country.csv")
    fig, ax = plt.subplots(figsize=(12.2, 6.8))

    if df.empty:
        ax.text(
            0.5,
            0.5,
            "Chưa có dữ liệu cơ cấu chức danh Luồng 2 tại 05_marts/",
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
        pivot, ordered_cols = _prepare_role_pivot(df)
        country_meta = (
            df.drop_duplicates("country")
            .set_index("country")[["country_vi", "sample_size_n", "low_n_flag"]]
            .to_dict(orient="index")
        )
        y_labels = []
        for code in pivot.index:
            info = country_meta[code]
            warn = " *" if bool(info["low_n_flag"]) else ""
            y_labels.append(f"{info['country_vi']} (n={int(info['sample_size_n']):,}){warn}")

        left = pd.Series(0.0, index=pivot.index)
        for idx, role_vi in enumerate(ordered_cols):
            vals = pivot[role_vi]
            is_other = role_vi == "Các nhóm chức danh khác"
            color = (
                viz_style.NEUTRAL_LIGHT
                if is_other
                else viz_style.CATEGORICAL_PALETTE[idx % len(viz_style.CATEGORICAL_PALETTE)]
            )
            bars = ax.barh(y_labels, vals, left=left, color=color, height=0.62, label=role_vi)
            text_color = viz_style.TEXT_PRIMARY if is_other else "#FFFFFF"
            for bar, pct in zip(bars, vals, strict=False):
                if pct >= 9.0:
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
        ax.set_xlabel("Tỷ trọng tin tuyển dụng CNTT (%)")
        ax.legend(
            loc="upper center",
            bbox_to_anchor=(0.5, -0.11),
            ncol=3,
            frameon=False,
            fontsize=8.6,
        )
        viz_style.style_axes(ax, grid_axis="x")

        total_n = int(df.drop_duplicates("country")["sample_size_n"].sum())
        low_n_any = bool(df["low_n_flag"].any())
        warn_txt = " | * Cảnh báo LOW_N (n < 200)." if low_n_any else ""
        footer = (
            f"Nguồn: Luồng 2 — Tin tuyển dụng thực tế 2026 (it_confirmed, đã loại trùng fp_key) | "
            f"Tổng cỡ mẫu n = {total_n:,} tin{warn_txt}"
        )

    viz_style.add_chart_chrome(
        fig,
        "Cơ cấu nhu cầu 14 nhóm chức danh CNTT giữa Việt Nam và các thị trường đại diện",
        (
            "Luồng 2 — Tỷ trọng 100% tin tuyển dụng CNTT hợp lệ năm 2026 "
            "(Top 7 nhóm dẫn đầu + nhóm khác)"
        ),
        footer,
        top_margin=0.84,
        bottom_margin=0.22,
    )
    return viz_style.save_figure(fig, figures_dir / "04_roles_structure_comparison")
