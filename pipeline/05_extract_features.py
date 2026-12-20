"""Pipeline Step 05: Multilingual feature extraction into ``04_processed/jobs_processed.parquet``.

Extracts ``technologies`` (ASCII lookaround CJK-safe regex), ``role_family``
(14 canonical families + ``software_other``), ``seniority``, and ``work_mode``
across 6 languages (EN/VI/ZH/JA/KO/DE) and verifies exact row conservation.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from processing.taxonomy import extract_features_frame
from validation.conservation import assert_conservation, validate_staging_contract


def run_step(data_dir: Path) -> int:
    """Execute Step 05 feature extraction and write ``jobs_processed.parquet``.

    Args:
        data_dir: Root data directory containing ``02_staging/`` and ``04_processed/``.

    Returns:
        Number of processed rows written.
    """
    staging_dir = data_dir / "02_staging"
    processed_dir = data_dir / "04_processed"
    processed_dir.mkdir(parents=True, exist_ok=True)

    it_df = pd.read_parquet(staging_dir / "jobs_it.parquet")
    processed_df = extract_features_frame(it_df)

    assert_conservation("step05_extract_features", it_df, processed_df)
    validate_staging_contract(processed_df, step_name="step05_extract_features")

    out_path = processed_dir / "jobs_processed.parquet"
    processed_df.to_parquet(out_path, index=False)
    print(f"[step05] processed {len(processed_df)} rows -> {out_path}")
    return len(processed_df)


def main() -> None:
    """CLI entrypoint for Pipeline Step 05.

    Returns:
        None.
    """
    parser = argparse.ArgumentParser(description="Step 05: Extract multilingual IT features")
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    args = parser.parse_args()
    run_step(args.data_dir)


if __name__ == "__main__":
    main()
