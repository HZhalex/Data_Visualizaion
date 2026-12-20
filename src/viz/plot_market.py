"""Axis 1 charts: Developer growth Base-100 (Chart 01) and Layoffs vs. Vietnam (Chart 02)."""

from __future__ import annotations

from pathlib import Path

import matplotlib
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.axes import Axes
from matplotlib.ticker import FuncFormatter

from configs import viz_style
from processing.config_loader import load_yaml_config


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


def _draw_empty_panel(ax: Axes, message: str) -> None:
    """Display an honest Vietnamese data-availability placeholder inside an empty panel.

    Args:
        ax: Matplotlib Axes to annotate.
        message: Explanatory Vietnamese message.

    Returns:
        None.
    """
    ax.text(
        0.5,
        0.5,
        message,
        ha="center",
        va="center",
        fontsize=10.0,
        color=viz_style.TEXT_MUTED,
        transform=ax.transAxes,
    )
    ax.set_xticks([])
    ax.set_yticks([])
    viz_style.style_axes(ax, grid_axis="none")


def _spread_y_positions(items: list[tuple[str, float]], min_gap: float) -> dict[str, float]:
    """De-collide direct end-of-line label Y positions vertically.

    Args:
        items: List of ``(label_key, raw_y)`` pairs.
        min_gap: Minimum vertical separation between adjacent labels.

    Returns:
        Mapping of ``label_key`` to adjusted Y coordinate.
    """
    ordered = sorted(items, key=lambda pair: pair[1])
    placed: dict[str, float] = {}
    last_y: float | None = None
    for key, raw_y in ordered:
        y_pos = raw_y if last_y is None else max(raw_y, last_y + min_gap)
        placed[key] = y_pos
        last_y = y_pos
    return placed


def plot_dev_growth_base100(marts_dir: Path, figures_dir: Path) -> tuple[Path, Path]:
    """Render Chart 01: Multi-line Base-100 developer growth (VN vs. 9 benchmark countries).

    Args:
        marts_dir: Directory containing ``mart_t1_dev_growth_2021_2026.csv``.
        figures_dir: Destination directory for PNG (300 DPI) and SVG outputs.

    Returns:
        Tuple of ``(png_path, svg_path)``.
    """
    viz_style.apply_pub_style()
    df = _read_csv_safe(marts_dir / "mart_t1_dev_growth_2021_2026.csv")
    fig, ax = plt.subplots(figsize=(11.8, 6.8))

    if df.empty:
        _draw_empty_panel(ax, "Chưa có dữ liệu GitHub Innovation Graph tại 05_marts/")
        subtitle = "Luồng 1 — Dữ liệu vĩ mô (2021–2026) | Chỉ số Base-100"
        footer = "Nguồn: GitHub Innovation Graph (chưa có dữ liệu)."
    else:
        min_yr, max_yr = int(df["year"].min()), int(df["year"].max())
        ax.axhline(100.0, color="#94A3B8", linestyle=":", linewidth=1.0, zorder=1)

        end_points: list[tuple[str, float]] = []
        end_meta: dict[str, tuple[int, str, str, float]] = {}
        for code, grp in df.groupby("country"):
            ordered_grp = grp.sort_values("year")
            is_vn = str(code) == "VN"
            color = viz_style.country_color(str(code))
            ax.plot(
                ordered_grp["year"],
                ordered_grp["base100_index"],
                color=color,
                linewidth=2.8 if is_vn else 1.35,
                alpha=1.0 if is_vn else 0.72,
                marker="o" if is_vn else None,
                markersize=5.5 if is_vn else 0,
                zorder=10 if is_vn else 3,
            )
            last = ordered_grp.iloc[-1]
            end_val = float(last["base100_index"])
            end_points.append((str(code), end_val))
            end_meta[str(code)] = (int(last["year"]), str(last["country_vi"]), color, end_val)

        y_span = max(float(df["base100_index"].max()) - float(df["base100_index"].min()), 20.0)
        placed_y = _spread_y_positions(end_points, min_gap=y_span * 0.055)
        for code, y_label in placed_y.items():
            last_yr, name_vi, color, raw_val = end_meta[code]
            delta = raw_val - 100.0
            sign = "+" if delta >= 0 else ""
            ax.text(
                last_yr + 0.08,
                y_label,
                f"{name_vi} ({sign}{delta:.0f}%)",
                color=color,
                fontsize=9.5 if code == "VN" else 8.4,
                fontweight="bold" if code == "VN" else "normal",
                va="center",
            )

        ax.set_xlim(min_yr - 0.1, max_yr + 1.35)
        ax.set_xticks(sorted(df["year"].unique()))
        ax.set_ylabel("Chỉ số tăng trưởng quy mô lập trình viên (Năm gốc = 100)")
        ax.set_xlabel("Năm")
        viz_style.style_axes(ax, grid_axis="y")

        vn_rows = df[df["country"] == "VN"].sort_values("year")
        vn_growth = float(vn_rows.iloc[-1]["base100_index"]) - 100.0 if not vn_rows.empty else 0.0
        total_devs_latest = int(df[df["year"] == max_yr]["developers"].sum())
        subtitle = (
            f"Luồng 1 — GitHub Innovation Graph ({min_yr}–{max_yr}) | "
            f"Chỉ số Base-100 (mốc {min_yr} = 100); Việt Nam tăng {vn_growth:+.0f}%"
        )
        footer = (
            f"Nguồn: GitHub Innovation Graph (developers.csv, quý mới nhất mỗi năm) | "
            f"Tổng quy mô 10 nước năm {max_yr}: n = {total_devs_latest:,} tài khoản hoạt động."
        )

    viz_style.add_chart_chrome(
        fig,
        "Cộng đồng lập trình viên Việt Nam duy trì tốc độ mở rộng nổi bật trong nhóm 10 thị trường",
        subtitle,
        footer,
    )
    return viz_style.save_figure(fig, figures_dir / "01_dev_growth_base100")


def _draw_vn_history_panel(ax_bot: Axes, vn_hist: pd.DataFrame) -> str:
    """Render Panel B (Vietnam historical trajectory) and return its footer note.

    Args:
        ax_bot: Bottom Matplotlib Axes.
        vn_hist: Filtered ``vn_history_yearly`` DataFrame sorted by year.

    Returns:
        Vietnamese source/sample note string for the figure footer.
    """
    if vn_hist.empty:
        _draw_empty_panel(
            ax_bot,
            "Chưa có chuỗi thời gian Việt Nam 2021–2026 (vn_history hoặc GitHub VN)",
        )
        ax_bot.set_title(
            "Panel B (Việt Nam): Diễn biến quy mô nhân lực CNTT Việt Nam 2021–2026",
            loc="left",
            fontsize=10.5,
            fontweight="bold",
        )
        return "VN History (chưa nạp)"

    metric_labels = load_yaml_config("labels_vi.yaml").get("vn_history_metrics") or {}
    metric_name = str(vn_hist.iloc[0]["metric"])
    metric_vi = str(metric_labels.get(metric_name, metric_name))
    unit_name = str(vn_hist.iloc[0]["unit"])
    min_yr, max_yr = int(vn_hist["year"].min()), int(vn_hist["year"].max())
    unique_srcs = [str(s) for s in vn_hist["source_list"].dropna().unique()]
    src_name = (
        f"TopDev Vietnam IT Market Report ({min_yr}–{max_yr})"
        if any("TopDev" in s for s in unique_srcs)
        else ", ".join(unique_srcs)
    )
    ax_bot.plot(
        vn_hist["year"],
        vn_hist["value"],
        color=viz_style.VN_COLOR,
        linewidth=2.8,
        marker="o",
        markersize=6.5,
    )
    ax_bot.fill_between(
        vn_hist["year"], vn_hist["value"], color=viz_style.VN_ACCENT_SOFT, alpha=0.18
    )
    for rec in vn_hist.to_dict(orient="records"):
        ax_bot.annotate(
            f"{int(rec['value']):,}",
            xy=(rec["year"], float(rec["value"])),
            xytext=(0, 7),
            textcoords="offset points",
            ha="center",
            fontsize=8.5,
            fontweight="bold",
            color=viz_style.VN_COLOR,
        )
    ax_bot.set_xticks(sorted(vn_hist["year"].unique()))
    ax_bot.set_ylim(0, float(vn_hist["value"].max()) * 1.18)
    ax_bot.yaxis.set_major_formatter(FuncFormatter(lambda x, _: f"{int(x):,}"))
    ax_bot.set_ylabel(f"Quy mô ({unit_name})")
    ax_bot.set_xlabel("Năm")
    ax_bot.set_title(
        f"Panel B (Việt Nam): Quy mô CNTT Việt Nam {min_yr}–{max_yr} ({metric_vi})",
        loc="left",
        fontsize=10.5,
        fontweight="bold",
        color=viz_style.VN_COLOR,
    )
    viz_style.style_axes(ax_bot, grid_axis="y")
    return f"{src_name} (n = {len(vn_hist)} mốc năm)"


def plot_global_layoffs_vs_vn_volume(marts_dir: Path, figures_dir: Path) -> tuple[Path, Path]:
    """Render Chart 02: Two stacked Small-Multiples panels (Global Layoffs vs. VN trajectory).

    Never combines both series onto a dual-axis chart.

    Args:
        marts_dir: Directory containing ``mart_t1_layoffs_2021_2026.csv`` and
            ``mart_t2_vn_cities_and_history.csv``.
        figures_dir: Destination directory for PNG (300 DPI) and SVG outputs.

    Returns:
        Tuple of ``(png_path, svg_path)``.
    """
    viz_style.apply_pub_style()
    lay_df = _read_csv_safe(marts_dir / "mart_t1_layoffs_2021_2026.csv")
    vn_df = _read_csv_safe(marts_dir / "mart_t2_vn_cities_and_history.csv")
    vn_hist = (
        vn_df[vn_df["record_type"] == "vn_history_yearly"].sort_values("year")
        if not vn_df.empty
        else pd.DataFrame()
    )

    fig, (ax_top, ax_bot) = plt.subplots(2, 1, figsize=(11.5, 7.8), gridspec_kw={"hspace": 0.42})

    # --- Top panel: Global Tech Layoffs (Track 1) ---
    if lay_df.empty:
        _draw_empty_panel(
            ax_top,
            "Chưa có dữ liệu Layoffs.fyi (đặt file CSV vào data/01_raw/external/layoffs_fyi/)",
        )
        ax_top.set_title(
            "Panel A (Luồng 1): Quy mô cắt giảm nhân sự công nghệ toàn cầu theo quý",
            loc="left",
            fontsize=10.5,
            fontweight="bold",
        )
        lay_note = "Layoffs.fyi (chưa nạp)"
    else:
        ax_top.bar(lay_df["period_label"], lay_df["total_laid_off"], color="#6C757D", width=0.68)
        ax_top.set_ylim(0, float(lay_df["total_laid_off"].max()) * 1.22)
        ax_top.set_title(
            "Panel A (Luồng 1): Nhân sự công nghệ bị cắt giảm toàn cầu theo quý (người)",
            loc="left",
            fontsize=10.5,
            fontweight="bold",
        )
        ax_top.set_ylabel("Số nhân sự cắt giảm")
        ax_top.yaxis.set_major_formatter(FuncFormatter(lambda x, _: f"{int(x):,}"))
        ax_top.tick_params(axis="x", rotation=35)
        viz_style.style_axes(ax_top, grid_axis="y")
        peak_idx = int(lay_df["total_laid_off"].idxmax())
        peak = lay_df.loc[peak_idx]
        ax_top.annotate(
            f"Đỉnh: {int(peak['total_laid_off']):,} ({peak['period_label']})",
            xy=(peak["period_label"], float(peak["total_laid_off"])),
            xytext=(0, 8),
            textcoords="offset points",
            ha="center",
            fontsize=8.5,
            fontweight="bold",
            color=viz_style.TEXT_PRIMARY,
        )
        lay_note = f"Layoffs.fyi (n = {int(lay_df['event_count'].sum()):,} đợt cắt giảm)"

    # --- Bottom panel: Vietnam Trajectory (2021-2026) ---
    vn_note = _draw_vn_history_panel(ax_bot, vn_hist)

    viz_style.add_chart_chrome(
        fig,
        "Đối chiếu chu kỳ cắt giảm công nghệ toàn cầu với đà mở rộng nhân lực CNTT Việt Nam",
        "Small Multiples tách 2 trục độc lập (2021–2026) — không ghép trục kép lệch tỷ lệ",
        f"Nguồn: Panel A = {lay_note} | Panel B = {vn_note}.",
        top_margin=0.84,
        bottom_margin=0.11,
    )
    return viz_style.save_figure(fig, figures_dir / "02_global_layoffs_vs_vn_volume")
