"""Axis 4 charts: Tech bump (03), Co-occurrence (06), Work mode (07), and VN cities (08)."""

from __future__ import annotations

from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import seaborn as sns
from matplotlib.axes import Axes
from matplotlib.ticker import MaxNLocator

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


def _draw_empty(ax: Axes, message: str) -> None:
    """Render an honest Vietnamese placeholder message inside an empty Axes.

    Args:
        ax: Target Matplotlib Axes.
        message: Explanatory message.

    Returns:
        None.
    """
    ax.text(
        0.5,
        0.5,
        message,
        ha="center",
        va="center",
        fontsize=9.5,
        color=viz_style.TEXT_MUTED,
        transform=ax.transAxes,
    )
    ax.set_xticks([])
    ax.set_yticks([])
    viz_style.style_axes(ax, grid_axis="none")


def _draw_bump_panel(ax: Axes, sub: pd.DataFrame, title: str, *, highlight_vn: bool) -> None:
    """Plot a single Bump Chart panel (Rank 1 at top to Rank 12 at bottom).

    Args:
        ax: Target Axes.
        sub: Subset of ``mart_t1_tech_trends_2021_2026.csv`` for one market group.
        title: Vietnamese panel title.
        highlight_vn: Whether to emphasize rising technologies in Vietnam crimson.

    Returns:
        None.
    """
    ax.set_title(title, loc="left", fontsize=10.5, fontweight="bold")
    if sub.empty:
        _draw_empty(ax, "Chưa có dữ liệu chuỗi năm 2021–2026")
        return

    years = sorted(sub["year"].unique())
    latest_yr = years[-1]
    top_techs = (
        sub[(sub["year"] == latest_yr) & (sub["rank"] <= 12) & sub["technology"].notna()]
        .sort_values("rank")["technology"]
        .astype(str)
        .tolist()
    )
    accent_techs = {"Python", "TypeScript", "Rust", "Go"}

    for tech in top_techs:
        t_df = sub[sub["technology"].astype(str) == tech].sort_values("year")
        if t_df.empty:
            continue
        is_accent = tech in accent_techs
        color = (
            viz_style.VN_COLOR
            if (highlight_vn and is_accent)
            else ("#1D3557" if is_accent else "#94A3B8")
        )
        ax.plot(
            t_df["year"],
            t_df["rank"],
            color=color,
            linewidth=2.4 if is_accent else 1.25,
            marker="o",
            markersize=4.5 if is_accent else 3.0,
            alpha=1.0 if is_accent else 0.72,
            zorder=8 if is_accent else 3,
        )
        last = t_df.iloc[-1]
        ax.text(
            float(last["year"]) + 0.12,
            float(last["rank"]),
            f"#{int(last['rank'])} {tech}",
            fontsize=8.3,
            fontweight="bold" if is_accent else "normal",
            color=color if is_accent else viz_style.TEXT_PRIMARY,
            va="center",
        )

    ax.invert_yaxis()
    ax.set_ylim(12.6, 0.4)
    ax.set_xlim(min(years) - 0.25, max(years) + 2.55)
    ax.set_xticks(years)
    ax.set_yticks(range(1, 13))
    ax.set_xlabel("Năm")
    ax.set_ylabel("Thứ hạng (1 = cao nhất)")
    viz_style.style_axes(ax, grid_axis="x")


def plot_tech_rank_bump(marts_dir: Path, figures_dir: Path) -> tuple[Path, Path]:
    """Render Chart 03: Two-panel Bump Chart of Top 12 languages/tech (VN vs. Global).

    Prefers ``stackoverflow_survey`` rows when present; otherwise falls back to
    ``github_innovation_graph`` and labels the exact source transparently.

    Args:
        marts_dir: Directory containing ``mart_t1_tech_trends_2021_2026.csv``.
        figures_dir: Destination directory for PNG (300 DPI) and SVG outputs.

    Returns:
        Tuple of ``(png_path, svg_path)``.
    """
    viz_style.apply_pub_style()
    df = _read_csv_safe(marts_dir / "mart_t1_tech_trends_2021_2026.csv")
    fig, (ax_vn, ax_gl) = plt.subplots(1, 2, figsize=(13.2, 6.8), gridspec_kw={"wspace": 0.28})

    if df.empty:
        _draw_empty(ax_vn, "Chưa có dữ liệu Việt Nam")
        _draw_empty(ax_gl, "Chưa có dữ liệu Toàn cầu")
        src_label = "Stack Overflow / GitHub (chưa có dữ liệu)"
        n_note = "n = 0"
    else:
        chosen_src = (
            "stackoverflow_survey"
            if (df["metric_source"] == "stackoverflow_survey").any()
            else "github_innovation_graph"
        )
        scoped = df[df["metric_source"] == chosen_src].copy()
        vn_sub = scoped[scoped["country_group"] == "VN"]
        gl_sub = scoped[scoped["country_group"] == "GLOBAL_10"]
        _draw_bump_panel(ax_vn, vn_sub, "Việt Nam (VN)", highlight_vn=True)
        _draw_bump_panel(ax_gl, gl_sub, "Toàn cầu (10 nước đại diện)", highlight_vn=False)
        src_label = (
            "Stack Overflow Developer Survey"
            if chosen_src == "stackoverflow_survey"
            else "GitHub Innovation Graph (languages.csv)"
        )
        latest_yr = int(scoped["year"].max())
        vn_n = (
            int(vn_sub[vn_sub["year"] == latest_yr]["sample_size_n"].max())
            if not vn_sub.empty
            else 0
        )
        gl_n = (
            int(gl_sub[gl_sub["year"] == latest_yr]["sample_size_n"].max())
            if not gl_sub.empty
            else 0
        )
        n_note = f"Năm {latest_yr}: VN n = {vn_n:,}; Toàn cầu n = {gl_n:,}"

    viz_style.add_chart_chrome(
        fig,
        "Dịch chuyển thứ hạng Top 12 ngôn ngữ & công nghệ giai đoạn 2021–2026",
        f"Luồng 1 — {src_label} | Đối chiếu Việt Nam và 10 thị trường đại diện",
        (
            f"Nguồn: {src_label} | {n_note} "
            "(mẫu số tính theo từng năm, không cộng gộp lượt tích chọn)."
        ),
    )
    return viz_style.save_figure(fig, figures_dir / "03_tech_rank_bump_2021_2026")


def _build_cooccurrence_matrix(sub: pd.DataFrame, top_n: int = 10) -> pd.DataFrame:
    """Convert pairwise co-occurrence rows into a symmetric square matrix.

    Args:
        sub: Subset of ``mart_t2_tech_cooccurrence.csv`` for one market group.
        top_n: Maximum number of top technologies on rows/columns.

    Returns:
        Symmetric DataFrame of co-occurrence counts ordered by total degree.
    """
    if sub.empty:
        return pd.DataFrame()
    degree = (
        pd.concat(
            [
                sub[["tech_a", "co_count"]].rename(columns={"tech_a": "tech"}),
                sub[["tech_b", "co_count"]].rename(columns={"tech_b": "tech"}),
            ],
            ignore_index=True,
        )
        .groupby("tech")["co_count"]
        .sum()
        .sort_values(ascending=False)
        .head(top_n)
    )
    techs = list(degree.index)
    mat = pd.DataFrame(0, index=techs, columns=techs, dtype=int)
    for rec in sub.to_dict(orient="records"):
        a, b, cnt = str(rec["tech_a"]), str(rec["tech_b"]), int(rec["co_count"])
        if a in mat.index and b in mat.columns:
            mat.loc[a, b] = cnt
            mat.loc[b, a] = cnt
    return mat


def plot_tech_cooccurrence_heatmap(marts_dir: Path, figures_dir: Path) -> tuple[Path, Path]:
    """Render Chart 06: Two-panel Co-occurrence Heatmap (VN vs. International, full JD only).

    Args:
        marts_dir: Directory containing ``mart_t2_tech_cooccurrence.csv``.
        figures_dir: Destination directory for PNG (300 DPI) and SVG outputs.

    Returns:
        Tuple of ``(png_path, svg_path)``.
    """
    viz_style.apply_pub_style()
    df = _read_csv_safe(marts_dir / "mart_t2_tech_cooccurrence.csv")
    fig, (ax_vn, ax_intl) = plt.subplots(1, 2, figsize=(13.2, 6.4), gridspec_kw={"wspace": 0.35})

    panels = (
        (ax_vn, "VN", "Việt Nam (full JD)", "Reds"),
        (ax_intl, "INTL", "Quốc tế — 9 nước đại diện (full JD)", "Blues"),
    )
    n_parts: list[str] = []
    for ax, code, title, cmap in panels:
        sub = df[df["market_group"] == code] if not df.empty else pd.DataFrame()
        mat = _build_cooccurrence_matrix(sub)
        ax.set_title(title, loc="left", fontsize=10.5, fontweight="bold")
        if mat.empty:
            _draw_empty(ax, f"Chưa đủ tin full JD cho nhóm {title}")
            n_parts.append(f"{code}: n = 0")
            continue
        mask = np.eye(len(mat), dtype=bool)
        sns.heatmap(
            mat,
            ax=ax,
            mask=mask,
            cmap=cmap,
            annot=True,
            fmt="d",
            linewidths=0.5,
            cbar=False,
            annot_kws={"size": 8.0},
        )
        ax.tick_params(axis="x", rotation=40, labelsize=8.5)
        ax.tick_params(axis="y", rotation=0, labelsize=8.5)
        n_docs = int(sub["sample_size_n"].max())
        n_parts.append(f"{code}: n = {n_docs:,} tin full JD")

    viz_style.add_chart_chrome(
        fig,
        "Các tổ hợp kỹ năng công nghệ đi kèm phổ biến nhất trong mô tả công việc đầy đủ",
        (
            "Luồng 2 — Số lần đồng xuất hiện giữa các cặp công nghệ "
            "(chỉ tính has_full_description = True)"
        ),
        f"Nguồn: Luồng 2 (loại toàn bộ snippet cắt ngắn) | {' ; '.join(n_parts)}.",
        top_margin=0.83,
        bottom_margin=0.18,
    )
    return viz_style.save_figure(fig, figures_dir / "06_tech_cooccurrence_heatmap")


def _draw_workmode_panel_a(ax_l: Axes, t1: pd.DataFrame) -> str:
    """Draw Panel A (Track 1 longitudinal Remote/Hybrid trend 2021-2026).

    Args:
        ax_l: Left Matplotlib Axes.
        t1: Loaded ``mart_t1_workmode_2021_2026.csv`` DataFrame.

    Returns:
        Vietnamese source/sample note for the figure footer.
    """
    ax_l.set_title(
        "Panel A (Luồng 1): Xu hướng Remote/Hybrid 2021–2026",
        loc="left",
        fontsize=10.2,
        fontweight="bold",
    )
    if t1.empty:
        _draw_empty(
            ax_l, "Chưa có dữ liệu Stack Overflow Survey\n(01_raw/external/stackoverflow_survey/)"
        )
        return "Luồng 1: Stack Overflow (chưa nạp)"

    for (grp_code, mode), sub in t1.groupby(["country_group", "work_mode"]):
        if mode == "onsite":
            continue
        ordered = sub.sort_values("year")
        is_vn = str(grp_code) == "VN"
        color = viz_style.VN_COLOR if is_vn else viz_style.WORK_MODE_PALETTE[str(mode)]
        ls = "-" if mode == "hybrid" else "--"
        ax_l.plot(
            ordered["year"],
            ordered["share_pct"],
            color=color,
            linestyle=ls,
            linewidth=2.4 if is_vn else 1.5,
            marker="o",
            label=f"{ordered.iloc[0]['country_group_vi']} — {ordered.iloc[0]['work_mode_vi']}",
        )
    ax_l.set_xticks(sorted(t1["year"].unique()))
    ax_l.set_ylabel("Tỷ lệ người trả lời (%)")
    ax_l.set_xlabel("Năm")
    ax_l.set_ylim(0, 108)
    ax_l.legend(fontsize=8.0, loc="upper left")
    viz_style.style_axes(ax_l, grid_axis="y")
    total_resp = int(t1.drop_duplicates(["country_group", "year"])["sample_size_n"].sum())
    return f"Luồng 1: Stack Overflow (n = {total_resp:,})"


def _draw_workmode_panel_b(ax_r: Axes, t2: pd.DataFrame) -> str:
    """Draw Panel B (Track 2 2026 snapshot excluding ``REMOTE_ONLY`` job boards).

    Args:
        ax_r: Right Matplotlib Axes.
        t2: Loaded ``mart_t2_workmode_by_country.csv`` DataFrame.

    Returns:
        Vietnamese source/sample note for the figure footer.
    """
    ax_r.set_title(
        "Panel B (Luồng 2): Thực tế tuyển dụng 2026 (loại nguồn REMOTE_ONLY)",
        loc="left",
        fontsize=10.2,
        fontweight="bold",
    )
    if t2.empty:
        _draw_empty(ax_r, "Chưa có dữ liệu hình thức làm việc Luồng 2")
        return "Luồng 2: chưa có dữ liệu"

    known = t2[t2["work_mode"].isin(["remote", "hybrid", "onsite"])].copy()
    pivot = known.pivot_table(
        index="country",
        columns="work_mode",
        values="known_share_pct",
        aggfunc="sum",
        fill_value=0.0,
    )
    modes = [m for m in ("remote", "hybrid", "onsite") if m in pivot.columns]
    pivot = pivot[modes]
    peers = [c for c in pivot.index if c != "VN"]
    order = [*sorted(peers), "VN"] if "VN" in pivot.index else sorted(peers)
    pivot = pivot.loc[order]

    meta = (
        t2.drop_duplicates("country")
        .set_index("country")[["country_vi", "known_sample_n"]]
        .to_dict(orient="index")
    )
    y_labels = [
        f"{meta[c]['country_vi']} (n={int(meta[c]['known_sample_n']):,})" for c in pivot.index
    ]
    wm_vi = t2.drop_duplicates("work_mode").set_index("work_mode")["work_mode_vi"].to_dict()

    left = pd.Series(0.0, index=pivot.index)
    for mode in modes:
        vals = pivot[mode]
        ax_r.barh(
            y_labels,
            vals,
            left=left,
            color=viz_style.WORK_MODE_PALETTE[mode],
            height=0.60,
            label=wm_vi.get(mode, mode),
        )
        left = left + vals
    for tick_label, code in zip(ax_r.get_yticklabels(), pivot.index, strict=False):
        if code == "VN":
            tick_label.set_color(viz_style.VN_COLOR)
            tick_label.set_fontweight("bold")
    ax_r.set_xlim(0, 100)
    ax_r.set_xlabel("Tỷ trọng trên các tin có nêu rõ hình thức (%)")
    ax_r.legend(loc="upper center", bbox_to_anchor=(0.5, -0.14), ncol=3, fontsize=8.2)
    viz_style.style_axes(ax_r, grid_axis="x")
    t2_n = int(t2.drop_duplicates("country")["sample_size_n"].sum())
    return f"Luồng 2 (đã loại Jobicy/Himalayas/RemoteOK/Remotive): n = {t2_n:,} tin"


def plot_workmode_trends_and_snapshot(marts_dir: Path, figures_dir: Path) -> tuple[Path, Path]:
    """Render Chart 07: Two-panel work-mode analysis (Track 1 trend + Track 2 2026 snapshot).

    Strictly excludes ``is_remote_only_source == True`` sources in Panel B.

    Args:
        marts_dir: Directory containing ``mart_t1_workmode_2021_2026.csv`` and
            ``mart_t2_workmode_by_country.csv``.
        figures_dir: Destination directory for PNG (300 DPI) and SVG outputs.

    Returns:
        Tuple of ``(png_path, svg_path)``.
    """
    viz_style.apply_pub_style()
    t1 = _read_csv_safe(marts_dir / "mart_t1_workmode_2021_2026.csv")
    t2 = _read_csv_safe(marts_dir / "mart_t2_workmode_by_country.csv")
    fig, (ax_l, ax_r) = plt.subplots(1, 2, figsize=(13.2, 6.6), gridspec_kw={"wspace": 0.30})

    t1_note = _draw_workmode_panel_a(ax_l, t1)
    t2_note = _draw_workmode_panel_b(ax_r, t2)

    viz_style.add_chart_chrome(
        fig,
        "Hình thức làm việc Remote / Hybrid / Onsite: Xu hướng dài hạn và thực tế tuyển dụng 2026",
        "Tách 2 panel độc lập Luồng 1 (Khảo sát 2021–2026) và Luồng 2 (Tin tuyển dụng 2026)",
        f"{t1_note} | {t2_note}.",
        top_margin=0.83,
        bottom_margin=0.20,
    )
    return viz_style.save_figure(fig, figures_dir / "07_workmode_trends_and_snapshot")


def plot_vn_geographic_concentration(marts_dir: Path, figures_dir: Path) -> tuple[Path, Path]:
    """Render Chart 08: Horizontal Bar Chart of Vietnam IT job concentration by city.

    Args:
        marts_dir: Directory containing ``mart_t2_vn_cities_and_history.csv``.
        figures_dir: Destination directory for PNG (300 DPI) and SVG outputs.

    Returns:
        Tuple of ``(png_path, svg_path)``.
    """
    viz_style.apply_pub_style()
    df = _read_csv_safe(marts_dir / "mart_t2_vn_cities_and_history.csv")
    cities = (
        df[df["record_type"] == "vn_city_2026"].sort_values("value", ascending=True)
        if not df.empty
        else pd.DataFrame()
    )
    fig, ax = plt.subplots(figsize=(11.0, 6.2))

    if cities.empty:
        _draw_empty(ax, "Chưa có dữ liệu phân bố thành phố Việt Nam tại 05_marts/")
        footer = "Nguồn: Luồng 2 — Tin tuyển dụng CNTT tại Việt Nam (chưa có dữ liệu)."
    else:
        max_val = float(cities["value"].max())
        colors = [
            viz_style.NEUTRAL_LIGHT
            if str(rec["city_norm"]) == "unspecified_vn"
            else (viz_style.VN_COLOR if float(rec["value"]) == max_val else viz_style.NEUTRAL_DARK)
            for rec in cities.to_dict(orient="records")
        ]
        bars = ax.barh(cities["city_vi"], cities["value"], color=colors, height=0.60)
        for bar, rec in zip(bars, cities.to_dict(orient="records"), strict=False):
            ax.text(
                bar.get_width() + max_val * 0.02,
                bar.get_y() + bar.get_height() / 2.0,
                f"{int(rec['value']):,} tin ({float(rec['share_pct']):.1f}%)",
                va="center",
                fontsize=9.0,
                fontweight="bold" if float(rec["value"]) == max_val else "normal",
                color=viz_style.VN_COLOR
                if float(rec["value"]) == max_val
                else viz_style.TEXT_PRIMARY,
            )
        ax.set_xlim(0, max_val * 1.32)
        ax.xaxis.set_major_locator(MaxNLocator(integer=True))
        ax.set_xlabel("Số lượng tin tuyển dụng CNTT hợp lệ")
        viz_style.style_axes(ax, grid_axis="x")
        n_vn = int(cities["sample_size_n"].max())
        sources_txt = str(cities.iloc[0]["source_list"])
        warn = " | Cảnh báo LOW_N (n < 200)." if n_vn < 200 else ""
        footer = f"Nguồn: Luồng 2 ({sources_txt}) | Cỡ mẫu Việt Nam n = {n_vn:,} tin{warn}"

    viz_style.add_chart_chrome(
        fig,
        "Mức độ tập trung địa lý của nhu cầu tuyển dụng CNTT tại các thành phố Việt Nam",
        "Luồng 2 — Số lượng và tỷ trọng tin tuyển dụng CNTT hợp lệ năm 2026 theo tỉnh/thành phố",
        footer,
    )
    return viz_style.save_figure(fig, figures_dir / "08_vn_geographic_concentration")
