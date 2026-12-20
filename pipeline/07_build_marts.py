"""Pipeline Step 07: Build all 9 Vietnamese-labeled CSV marts in ``data/05_marts/``.

Reads staged Track 1 Parquet files and processed Track 2 ``jobs_processed.parquet``,
enforces 2-Track separation, excludes ``REMOTE_ONLY`` sources from work-mode marts
and snippet rows from skill co-occurrence marts, and writes 9 lightweight CSVs.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from processing.marts import build_all_marts


def run_step(data_dir: Path) -> dict[str, int]:
    """Execute Step 07 mart generation cleanly and idempotently.

    Args:
        data_dir: Root data directory containing staging, processed, and ``05_marts/``.

    Returns:
        Mapping of generated CSV filename to integer row count.
    """
    counts = build_all_marts(data_dir)
    for name, cnt in counts.items():
        print(f"[step07] {name}: {cnt} rows")
    return counts


def main() -> None:
    """CLI entrypoint for Pipeline Step 07.

    Returns:
        None.
    """
    parser = argparse.ArgumentParser(description="Step 07: Build 9 Vietnamese-labeled CSV marts")
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    args = parser.parse_args()
    run_step(args.data_dir)


if __name__ == "__main__":
    main()
