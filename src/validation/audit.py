"""Step 06 comprehensive pipeline audit report builder.

Synthesizes conservation ledgers across Steps 01-05, Canary Samples results,
minimum sample-size checks (``n >= 200``, tagging ``[WARN: LOW_N]``), per-source
``description_len`` percentiles, and Track 1 vs. Track 2 technology control checks.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

import pandas as pd

from processing.config_loader import load_yaml_config
from validation.canary import evaluate_canaries, render_canary_markdown
from validation.conservation import assert_conservation, description_percentiles


def _read_parquet_or_empty(path: Path) -> pd.DataFrame:
    """Read a Parquet file if it exists, otherwise return an empty DataFrame.

    Args:
        path: Parquet file path.

    Returns:
        Loaded DataFrame or empty DataFrame.
    """
    if not path.exists():
        return pd.DataFrame()
    return pd.read_parquet(path)


def _sample_size_section(
    processed_df: pd.DataFrame,
    track1_so_df: pd.DataFrame,
    min_n: int,
) -> str:
    """Render minimum sample-size audit tables for Track 1 and Track 2.

    Args:
        processed_df: Step 05 ``jobs_processed`` DataFrame.
        track1_so_df: Optional Track 1 Stack Overflow staged DataFrame.
        min_n: Minimum sample-size threshold (default 200).

    Returns:
        Markdown section string with ``[WARN: LOW_N]`` flags where ``n < min_n``.
    """
    bench = list((load_yaml_config("countries_benchmark.yaml").get("countries") or {}).keys())
    valid_t2 = (
        processed_df[
            (processed_df.get("it_status") == "it_confirmed")
            & (
                ~processed_df.get("is_fp_dup", pd.Series(False, index=processed_df.index)).fillna(
                    False
                )
            )
        ]
        if not processed_df.empty
        else processed_df
    )

    lines = [
        f"## 3. Kiểm Tra Cỡ Mẫu Tối Thiểu (`n >= {min_n}`)\n",
        "### Luồng 2 — Tin tuyển dụng IT hợp lệ (`it_confirmed`, đã loại trùng `fp_key`)",
        "| Quốc gia | Số tin hợp lệ (`n`) | Đủ mô tả (`has_full_description`) | Trạng thái |",
        "|---|---:|---:|---|",
    ]
    for code in bench:
        sub = valid_t2[valid_t2["country"] == code] if not valid_t2.empty else valid_t2
        n_val = len(sub)
        full_n = (
            int(sub["has_full_description"].sum())
            if n_val and "has_full_description" in sub.columns
            else 0
        )
        flag = "OK" if n_val >= min_n else "[WARN: LOW_N]"
        lines.append(f"| `{code}` | {n_val} | {full_n} | {flag} |")

    if not track1_so_df.empty and {"country", "survey_year"}.issubset(track1_so_df.columns):
        lines.append("\n### Luồng 1 — Stack Overflow Survey theo `(quốc gia, năm)`")
        lines.append("| Quốc gia | Năm | Số người trả lời (`n`) | Trạng thái |")
        lines.append("|---|---:|---:|---|")
        grouped = (
            track1_so_df[track1_so_df["country"].isin(bench)]
            .groupby(["country", "survey_year"])
            .size()
            .reset_index(name="n")
        )
        for row in grouped.to_dict(orient="records"):
            flag = "OK" if int(row["n"]) >= min_n else "[WARN: LOW_N]"
            lines.append(f"| `{row['country']}` | {row['survey_year']} | {row['n']} | {flag} |")
    else:
        lines.append(
            "\n_Chưa có dữ liệu Stack Overflow Survey trong "
            "`02_staging/track1_stackoverflow.parquet`._"
        )
    return "\n".join(lines) + "\n"


def _top_tech_track2(processed_df: pd.DataFrame, country: str, top_k: int = 10) -> list[str]:
    """Extract Top-K technologies from Track 2 full-JD IT jobs for one country.

    Args:
        processed_df: Step 05 ``jobs_processed`` DataFrame.
        country: ISO-2 country code.
        top_k: Number of top technologies to return.

    Returns:
        List of canonical technology names ordered by descending frequency.
    """
    if processed_df.empty or "technologies" not in processed_df.columns:
        return []
    mask = (
        (processed_df["country"] == country)
        & (processed_df["it_status"] == "it_confirmed")
        & (~processed_df["is_fp_dup"].fillna(False))
        & (processed_df["has_full_description"].fillna(False))
    )
    counter: Counter[str] = Counter()
    for items in processed_df.loc[mask, "technologies"]:
        if isinstance(items, (list, tuple)):
            counter.update(items)
        elif hasattr(items, "tolist") and not isinstance(items, (str, bytes)):
            counter.update(items.tolist())
    return [tech for tech, _ in counter.most_common(top_k)]


def _top_tech_track1_github(gh_lang_df: pd.DataFrame, country: str, top_k: int = 10) -> list[str]:
    """Extract Top-K languages from Track 1 GitHub Innovation Graph for one country.

    Args:
        gh_lang_df: Staged GitHub ``languages`` DataFrame.
        country: ISO-2 country code.
        top_k: Number of top languages to return.

    Returns:
        List of language names ordered by latest-year total pushers.
    """
    if gh_lang_df.empty or not {"country", "language", "num_pushers"}.issubset(gh_lang_df.columns):
        return []
    sub = gh_lang_df[gh_lang_df["country"] == country]
    if sub.empty:
        return []
    latest_year = int(sub["year"].max())
    latest = sub[sub["year"] == latest_year].groupby("language")["num_pushers"].sum()
    return [str(lang) for lang in latest.sort_values(ascending=False).head(top_k).index]


def _control_source_section(
    processed_df: pd.DataFrame,
    gh_lang_df: pd.DataFrame,
) -> str:
    """Render per-source description quantiles and Track 1 vs. Track 2 Top-10 tech check.

    Args:
        processed_df: Step 05 ``jobs_processed`` DataFrame.
        gh_lang_df: Optional Track 1 GitHub languages DataFrame.

    Returns:
        Markdown section string.
    """
    lines = [
        "## 4. Control-Source Check (Độ Dài Mô Tả Theo Nguồn & Đối Chiếu Luồng 1 vs. Luồng 2)\n",
        "### Phân vị độ dài `description_len` theo `source_id`",
        "| `source_id` | Số tin | `p10` | `p50` | `p90` | `% full JD` |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    if not processed_df.empty:
        for src_id, grp in processed_df.groupby("source_id"):
            pcts = description_percentiles(grp)
            full_pct = round(float(grp["has_full_description"].mean() * 100.0), 1)
            lines.append(
                f"| `{src_id}` | {len(grp)} | {pcts['p10']} | {pcts['p50']} | "
                f"{pcts['p90']} | {full_pct}% |"
            )

    lines.append(
        "\n### Đối chiếu Top 10 công nghệ: Luồng 1 (GitHub) vs. Luồng 2 (Tin tuyển dụng full JD)"
    )
    lines.append("| Quốc gia | Top 10 Luồng 1 (GitHub Languages) | Top 10 Luồng 2 (Jobs full JD) |")
    lines.append("|---|---|---|")
    for code in ("VN", "US", "DE"):
        t1 = ", ".join(_top_tech_track1_github(gh_lang_df, code)) or "_chưa có dữ liệu_"
        t2 = ", ".join(_top_tech_track2(processed_df, code)) or "_chưa có mẫu full JD_"
        lines.append(f"| `{code}` | {t1} | {t2} |")
    return "\n".join(lines) + "\n"


def run_full_pipeline_audit(
    data_dir: Path,
    report_path: Path,
) -> dict[str, Any]:
    """Verify conservation across Steps 01-05, check Canaries, and write audit report.

    Args:
        data_dir: Root data directory containing ``02_staging/``, ``03_quarantine/``,
            and ``04_processed/``.
        report_path: Destination Markdown file (``outputs/audit_logs/pipeline_audit_report.md``).

    Returns:
        Summary dictionary with conservation ledger, canary counts, and report path.
    """
    staging_dir = data_dir / "02_staging"
    quarantine_dir = data_dir / "03_quarantine"
    processed_dir = data_dir / "04_processed"

    staged = _read_parquet_or_empty(staging_dir / "jobs_staged.parquet")
    cleaned = _read_parquet_or_empty(staging_dir / "jobs_cleaned.parquet")
    deduped = _read_parquet_or_empty(staging_dir / "jobs_deduped.parquet")
    it_kept = _read_parquet_or_empty(staging_dir / "jobs_it.parquet")
    processed = _read_parquet_or_empty(processed_dir / "jobs_processed.parquet")

    q_step02 = _read_parquet_or_empty(quarantine_dir / "step02_technical.parquet")
    q_step03 = _read_parquet_or_empty(quarantine_dir / "step03_url_dups.parquet")
    q_step04 = _read_parquet_or_empty(quarantine_dir / "step04_non_it.parquet")

    c02 = assert_conservation("Step 02 — Clean Technical", staged, cleaned, quarantine_df=q_step02)
    c03 = assert_conservation("Step 03 — URL Dedup", cleaned, deduped, dup_df=q_step03)
    c04 = assert_conservation("Step 04 — IT Filter", deduped, it_kept, quarantine_df=q_step04)
    c05 = assert_conservation("Step 05 — Feature Extract", it_kept, processed)
    c_e2e = assert_conservation(
        "End-to-End (Step 01 -> 05)",
        staged,
        processed,
        quarantine_df=pd.concat([q_step02, q_step04], ignore_index=True),
        dup_df=q_step03,
    )
    ledger = [c02, c03, c04, c05, c_e2e]

    canaries = evaluate_canaries(
        processed,
        quarantine_step02=q_step02,
        quarantine_step03=q_step03,
        quarantine_step04=q_step04,
    )

    reg = load_yaml_config("sources_registry.yaml")
    min_n = int((reg.get("quality_thresholds") or {}).get("min_sample_size_country", 200))
    t1_so = _read_parquet_or_empty(staging_dir / "track1_stackoverflow.parquet")
    t1_gh_lang = _read_parquet_or_empty(staging_dir / "track1_github_languages.parquet")

    ledger_lines = [
        "# Báo Cáo Kiểm Toán Pipeline (Bước 01 → Bước 05)\n",
        "## 1. Bảng Bảo Toàn Số Dòng (`Input == Kept + Quarantine + Dup`, Sai Lệch = 0)\n",
        "| Bước | Đầu vào | Giữ lại | Quarantine | Loại trùng | Sai lệch | Kết quả |",
        "|---|---:|---:|---:|---:|---:|---|",
    ]
    for item in ledger:
        ledger_lines.append(
            f"| {item.step_name} | {item.input_count} | {item.kept_count} | "
            f"{item.quarantine_count} | {item.dup_count} | {item.diff} | "
            f"{'PASS' if item.passed else 'FAIL'} |"
        )

    report_md = "\n".join(
        [
            "\n".join(ledger_lines) + "\n",
            "## 2. Kiểm Toán Bộ Canary Samples Cố Định\n",
            render_canary_markdown(canaries),
            _sample_size_section(processed, t1_so, min_n),
            _control_source_section(processed, t1_gh_lang),
        ]
    )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report_md, encoding="utf-8")

    found_canaries = [c for c in canaries if c.found]
    return {
        "report_path": report_path,
        "staged_count": len(staged),
        "processed_count": len(processed),
        "quarantine_total": len(q_step02) + len(q_step03) + len(q_step04),
        "conservation_all_passed": all(r.passed for r in ledger),
        "canaries_found": len(found_canaries),
        "canaries_passed": sum(1 for c in found_canaries if c.passed),
    }
