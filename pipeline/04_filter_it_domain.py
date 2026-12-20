"""Pipeline Step 04: Multilingual IT domain filtering (``it_confirmed | non_it | ambiguous``).

Routes confirmed non-IT rows to ``03_quarantine/step04_non_it.parquet``, exports
review samples ``04_ambiguous_sample.csv`` and ``04_qc_sample_200.csv`` for
manual Precision/Recall grading (target >= 92%), and verifies row conservation.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from processing.it_filter import build_qc_samples, filter_it_domain
from validation.conservation import assert_conservation, validate_staging_contract


def run_step(data_dir: Path, audit_dir: Path) -> tuple[int, int]:
    """Execute Step 04 IT domain filtering and export QC CSV samples.

    Args:
        data_dir: Root data directory containing ``02_staging/`` and ``03_quarantine/``.
        audit_dir: Output ``outputs/audit_logs`` directory.

    Returns:
        Tuple of ``(kept_count, non_it_quarantine_count)``.
    """
    staging_dir = data_dir / "02_staging"
    quarantine_dir = data_dir / "03_quarantine"
    quarantine_dir.mkdir(parents=True, exist_ok=True)
    audit_dir.mkdir(parents=True, exist_ok=True)

    deduped_df = pd.read_parquet(staging_dir / "jobs_deduped.parquet")
    kept_df, non_it_df = filter_it_domain(deduped_df)

    assert_conservation("step04_filter_it_domain", deduped_df, kept_df, quarantine_df=non_it_df)
    validate_staging_contract(kept_df, step_name="step04_filter_it_domain")

    kept_df.to_parquet(staging_dir / "jobs_it.parquet", index=False)
    non_it_df.to_parquet(quarantine_dir / "step04_non_it.parquet", index=False)

    amb_sample, qc_200 = build_qc_samples(kept_df, non_it_df)
    amb_sample.to_csv(audit_dir / "04_ambiguous_sample.csv", index=False, encoding="utf-8-sig")
    qc_200.to_csv(audit_dir / "04_qc_sample_200.csv", index=False, encoding="utf-8-sig")

    amb_cnt = int((kept_df["it_status"] == "ambiguous").sum()) if not kept_df.empty else 0
    print(
        f"[step04] in={len(deduped_df)} it_kept={len(kept_df)} "
        f"(ambiguous={amb_cnt}) non_it={len(non_it_df)}"
    )
    return len(kept_df), len(non_it_df)


def main() -> None:
    """CLI entrypoint for Pipeline Step 04.

    Returns:
        None.
    """
    parser = argparse.ArgumentParser(description="Step 04: Filter IT vs Non-IT postings")
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--audit-dir", type=Path, default=Path("outputs/audit_logs"))
    args = parser.parse_args()
    run_step(args.data_dir, args.audit_dir)


if __name__ == "__main__":
    main()
