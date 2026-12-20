"""Pipeline Step 02: Technical cleaning, date parsing, ``city_norm`` extraction, and quarantine.

Reads ``02_staging/jobs_staged.parquet``, removes HTML, normalizes Unicode NFC,
parses relative dates against ``scraped_at``, extracts ``city_norm``, routes
invalid/expired/unknown-country records to ``03_quarantine/step02_technical.parquet``,
and verifies zero-deviation row conservation.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from processing.clean import clean_technical_frame
from validation.conservation import (
    assert_conservation,
    compute_stat_diff,
    validate_staging_contract,
)


def run_step(data_dir: Path) -> tuple[int, int]:
    """Execute Step 02 technical cleaning with strict conservation verification.

    Args:
        data_dir: Root data directory containing ``02_staging/`` and ``03_quarantine/``.

    Returns:
        Tuple of ``(kept_count, quarantined_count)``.
    """
    staging_dir = data_dir / "02_staging"
    quarantine_dir = data_dir / "03_quarantine"
    quarantine_dir.mkdir(parents=True, exist_ok=True)

    staged_df = pd.read_parquet(staging_dir / "jobs_staged.parquet")
    kept_df, quarantine_df = clean_technical_frame(staged_df)

    assert_conservation("step02_clean_technical", staged_df, kept_df, quarantine_df=quarantine_df)
    validate_staging_contract(kept_df, step_name="step02_clean_technical")
    diff = compute_stat_diff(staged_df, kept_df)

    kept_df.to_parquet(staging_dir / "jobs_cleaned.parquet", index=False)
    quarantine_df.to_parquet(quarantine_dir / "step02_technical.parquet", index=False)
    print(
        f"[step02] in={diff['rows_before']} kept={len(kept_df)} "
        f"quarantine={len(quarantine_df)} desc_p50={diff['desc_pct_after']['p50']}"
    )
    return len(kept_df), len(quarantine_df)


def main() -> None:
    """CLI entrypoint for Pipeline Step 02.

    Returns:
        None.
    """
    parser = argparse.ArgumentParser(description="Step 02: Technical clean & city normalization")
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    args = parser.parse_args()
    run_step(args.data_dir)


if __name__ == "__main__":
    main()
