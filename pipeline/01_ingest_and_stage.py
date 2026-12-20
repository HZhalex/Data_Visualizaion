"""Pipeline Step 01: Ingest raw Track 1 & Track 2 files into Unified Staging Parquet.

Reads immutable ``01_raw/crawl/*/*.jsonl`` and ``01_raw/external/*``, validates
the Unified Schema Contract and 100% provenance, writes ``02_staging/*.parquet``,
and publishes inventory report ``outputs/audit_logs/01_staging_summary.md``.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from crawlers import historical
from processing.clean import ingest_crawl_directory
from validation.conservation import description_percentiles, validate_staging_contract


def _build_staging_summary_md(
    jobs_df: pd.DataFrame,
    track1_counts: dict[str, int],
) -> str:
    """Render Markdown inventory summary for Step 01 staging outputs.

    Args:
        jobs_df: Staged Track 2 DataFrame.
        track1_counts: Mapping of staged Track 1 table names to row counts.

    Returns:
        Markdown string describing inventory, date range, nulls, and truncation.
    """
    pcts = description_percentiles(jobs_df)
    trunc_pct = (
        round(float(jobs_df["description_truncated"].mean() * 100.0), 2)
        if not jobs_df.empty
        else 0.0
    )
    valid_dates = (
        jobs_df["date_posted"].dropna() if not jobs_df.empty else pd.Series(dtype="object")
    )
    date_range = f"{valid_dates.min()} -> {valid_dates.max()}" if not valid_dates.empty else "N/A"

    lines = [
        "# Bước 01 — Báo Cáo Tồn Kho Staging (`01_staging_summary.md`)\n",
        f"- **Tổng số dòng Luồng 2 (Jobs):** {len(jobs_df)}",
        f"- **Dải ngày `date_posted`:** `{date_range}`",
        f"- **Tỷ lệ `description_truncated`:** {trunc_pct}%",
        (
            f"- **Phân vị `description_len`:** "
            f"`p10={pcts['p10']}`, `p50={pcts['p50']}`, `p90={pcts['p90']}`\n"
        ),
        "## Phân bố Luồng 2 theo `(source_id, country)`\n",
        "| `source_id` | `country` | Số dòng | `% full JD` | `% thiếu company` |",
        "|---|---|---:|---:|---:|",
    ]
    if not jobs_df.empty:
        for (src, code), grp in jobs_df.groupby(["source_id", "country"]):
            full_pct = round(float(grp["has_full_description"].mean() * 100.0), 1)
            null_co = round(float(grp["company"].isna().mean() * 100.0), 1)
            lines.append(f"| `{src}` | `{code}` | {len(grp)} | {full_pct}% | {null_co}% |")

    lines.append("\n## Tồn kho Luồng 1 (`02_staging/track1_*.parquet`)\n")
    lines.append("| Bảng Luồng 1 | Số dòng |")
    lines.append("|---|---:|")
    for table_name, cnt in sorted(track1_counts.items()):
        lines.append(f"| `{table_name}` | {cnt} |")
    return "\n".join(lines) + "\n"


def _stage_track1(external_dir: Path, staging_dir: Path) -> dict[str, int]:
    """Load available Track 1 external datasets into ``02_staging/track1_*.parquet``.

    Args:
        external_dir: Directory ``01_raw/external``.
        staging_dir: Directory ``02_staging``.

    Returns:
        Mapping of staged Track 1 parquet filename to integer row count.
    """
    loaders = {
        "track1_github_developers.parquet": historical.load_github_developers,
        "track1_github_languages.parquet": historical.load_github_languages,
        "track1_indeed_software.parquet": historical.load_indeed_software_index,
        "track1_stackoverflow.parquet": historical.load_stackoverflow_surveys,
        "track1_layoffs.parquet": historical.load_layoffs_fyi,
        "track1_vn_history.parquet": historical.load_vn_history,
    }
    counts: dict[str, int] = {}
    for filename, loader_fn in loaders.items():
        df = loader_fn(external_dir)
        counts[filename] = len(df)
        if not df.empty:
            df.to_parquet(staging_dir / filename, index=False)
    return counts


def run_step(
    raw_crawl_dir: Path,
    raw_external_dir: Path,
    staging_dir: Path,
    audit_dir: Path,
) -> int:
    """Execute Step 01 staging end-to-end.

    Args:
        raw_crawl_dir: Path to immutable ``01_raw/crawl`` directory.
        raw_external_dir: Path to immutable ``01_raw/external`` directory.
        staging_dir: Output ``02_staging`` directory.
        audit_dir: Output ``outputs/audit_logs`` directory.

    Returns:
        Number of staged Track 2 rows written.
    """
    staging_dir.mkdir(parents=True, exist_ok=True)
    audit_dir.mkdir(parents=True, exist_ok=True)

    jobs_df = ingest_crawl_directory(raw_crawl_dir)
    validate_staging_contract(jobs_df, step_name="step01_ingest_and_stage")
    jobs_df.to_parquet(staging_dir / "jobs_staged.parquet", index=False)

    track1_counts = _stage_track1(raw_external_dir, staging_dir)
    summary_md = _build_staging_summary_md(jobs_df, track1_counts)
    (audit_dir / "01_staging_summary.md").write_text(summary_md, encoding="utf-8")
    return len(jobs_df)


def main() -> None:
    """CLI entrypoint for Pipeline Step 01.

    Returns:
        None.
    """
    parser = argparse.ArgumentParser(
        description="Step 01: Ingest raw Track 1 & Track 2 into staging"
    )
    parser.add_argument("--raw-crawl-dir", type=Path, default=Path("data/01_raw/crawl"))
    parser.add_argument("--raw-external-dir", type=Path, default=Path("data/01_raw/external"))
    parser.add_argument("--staging-dir", type=Path, default=Path("data/02_staging"))
    parser.add_argument("--audit-dir", type=Path, default=Path("outputs/audit_logs"))
    args = parser.parse_args()

    count = run_step(args.raw_crawl_dir, args.raw_external_dir, args.staging_dir, args.audit_dir)
    print(f"[step01] staged {count} Track 2 rows -> {args.staging_dir / 'jobs_staged.parquet'}")


if __name__ == "__main__":
    main()
