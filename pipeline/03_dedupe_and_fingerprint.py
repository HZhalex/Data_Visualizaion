"""Pipeline Step 03: Two-tier deduplication (exact URL + SHA-256 cross-platform fingerprint).

Quarantines Tier 1 exact URL duplicates to ``03_quarantine/step03_url_dups.parquet``,
flags Tier 2 cross-platform duplicates via ``is_fp_dup=True``, writes overlap
diagnostics to ``outputs/audit_logs/03_dedupe_report.md``, and enforces exact
conservation (``diff == 0``).
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from processing.dedupe import dedupe_two_tier
from validation.conservation import assert_conservation, validate_staging_contract


def _render_dedupe_report(
    total_in: int,
    kept_df: pd.DataFrame,
    url_dups_df: pd.DataFrame,
    overlap_df: pd.DataFrame,
) -> str:
    """Render Markdown deduplication summary and cross-source overlap matrix.

    Args:
        total_in: Number of rows entering Step 03.
        kept_df: Rows retained after Tier 1 URL dedup.
        url_dups_df: Quarantined Tier 1 URL duplicates.
        overlap_df: Cross-platform shared fingerprint counts.

    Returns:
        Markdown report string.
    """
    fp_dups = int(kept_df["is_fp_dup"].sum()) if not kept_df.empty else 0
    unique_jobs = len(kept_df) - fp_dups
    lines = [
        "# Bước 03 — Báo Cáo Khử Trùng 2 Tầng (`03_dedupe_report.md`)\n",
        f"- **Đầu vào:** {total_in}",
        f"- **Loại trùng URL (Tầng 1 → Quarantine):** {len(url_dups_df)}",
        f"- **Giữ lại sau Tầng 1:** {len(kept_df)}",
        f"- **Cờ trùng chéo đa sàn (`is_fp_dup=True`, Tầng 2):** {fp_dups}",
        f"- **Số tin duy nhất chuẩn (`is_fp_dup=False`):** {unique_jobs}\n",
        "## Ma trận trùng lặp chéo giữa các nguồn (`source_A × source_B`)\n",
    ]
    if overlap_df.empty:
        lines.append("_Không phát hiện bản ghi trùng chéo giữa các nguồn khác nhau._\n")
    else:
        lines.append("| Nguồn A | Nguồn B | Số cụm `fp_key` trùng |")
        lines.append("|---|---|---:|")
        for row in overlap_df.to_dict(orient="records"):
            lines.append(f"| `{row['source_a']}` | `{row['source_b']}` | {row['shared_fps']} |")
    return "\n".join(lines) + "\n"


def run_step(data_dir: Path, audit_dir: Path) -> tuple[int, int]:
    """Execute Step 03 two-tier deduplication with conservation verification.

    Args:
        data_dir: Root data directory containing ``02_staging/`` and ``03_quarantine/``.
        audit_dir: Output ``outputs/audit_logs`` directory.

    Returns:
        Tuple of ``(kept_count, url_dup_count)``.
    """
    staging_dir = data_dir / "02_staging"
    quarantine_dir = data_dir / "03_quarantine"
    quarantine_dir.mkdir(parents=True, exist_ok=True)
    audit_dir.mkdir(parents=True, exist_ok=True)

    cleaned_df = pd.read_parquet(staging_dir / "jobs_cleaned.parquet")
    kept_df, url_dups_df, overlap_df = dedupe_two_tier(cleaned_df)

    assert_conservation("step03_dedupe_url", cleaned_df, kept_df, dup_df=url_dups_df)
    validate_staging_contract(kept_df, step_name="step03_dedupe_and_fingerprint")

    kept_df.to_parquet(staging_dir / "jobs_deduped.parquet", index=False)
    url_dups_df.to_parquet(quarantine_dir / "step03_url_dups.parquet", index=False)
    report_md = _render_dedupe_report(len(cleaned_df), kept_df, url_dups_df, overlap_df)
    (audit_dir / "03_dedupe_report.md").write_text(report_md, encoding="utf-8")

    print(
        f"[step03] in={len(cleaned_df)} kept={len(kept_df)} url_dups={len(url_dups_df)} "
        f"fp_dups={int(kept_df['is_fp_dup'].sum()) if not kept_df.empty else 0}"
    )
    return len(kept_df), len(url_dups_df)


def main() -> None:
    """CLI entrypoint for Pipeline Step 03.

    Returns:
        None.
    """
    parser = argparse.ArgumentParser(
        description="Step 03: Two-tier URL & fingerprint deduplication"
    )
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--audit-dir", type=Path, default=Path("outputs/audit_logs"))
    args = parser.parse_args()
    run_step(args.data_dir, args.audit_dir)


if __name__ == "__main__":
    main()
