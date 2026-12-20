"""Automatic dataset manifest generator with layer row counts and SHA-256 checksums.

Produces ``outputs/dataset_manifest.json`` capturing version, UTC timestamp,
git commit hash, per-layer row counts, end-to-end conservation proof, mart CSV
SHA-256 digests, and rendered figure inventory.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

PACKAGE_VERSION: str = "0.1.0"


def _sha256_file(path: Path) -> str:
    """Compute hex SHA-256 digest of a file using chunked reads.

    Args:
        path: File path to hash.

    Returns:
        Lowercase 64-character SHA-256 hex digest.
    """
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _git_commit_hash(repo_root: Path) -> str:
    """Return current HEAD commit SHA, or ``"unknown"`` when Git is unavailable.

    Args:
        repo_root: Repository root directory.

    Returns:
        Full 40-character Git commit hash or ``"unknown"``.
    """
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        )
        return proc.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def _parquet_row_count(path: Path) -> int:
    """Return row count of a Parquet file, or ``0`` if missing.

    Args:
        path: Parquet file path.

    Returns:
        Integer row count.
    """
    if not path.exists():
        return 0
    return len(pd.read_parquet(path))


def _count_raw_jsonl_rows(crawl_dir: Path) -> int:
    """Count total non-empty JSONL lines across all crawl runs under ``crawl_dir``.

    Args:
        crawl_dir: Directory containing ``{run_id}/*.jsonl`` files.

    Returns:
        Integer line count.
    """
    if not crawl_dir.exists():
        return 0
    total = 0
    for jsonl_path in sorted(crawl_dir.rglob("*.jsonl")):
        if jsonl_path.name.startswith("."):
            continue
        with jsonl_path.open(encoding="utf-8") as fh:
            total += sum(1 for raw in fh if raw.strip())
    return total


def _marts_inventory(marts_dir: Path) -> dict[str, dict[str, Any]]:
    """Compute row count, file size, and SHA-256 hash for every CSV in ``marts_dir``.

    Args:
        marts_dir: Directory containing ``mart_*.csv`` outputs.

    Returns:
        Mapping of CSV filename to metadata dictionary.
    """
    inventory: dict[str, dict[str, Any]] = {}
    if not marts_dir.exists():
        return inventory
    for csv_path in sorted(marts_dir.glob("*.csv")):
        rows = len(pd.read_csv(csv_path)) if csv_path.stat().st_size > 0 else 0
        inventory[csv_path.name] = {
            "rows": rows,
            "bytes": csv_path.stat().st_size,
            "sha256": _sha256_file(csv_path),
        }
    return inventory


def _figures_inventory(figures_dir: Path) -> dict[str, dict[str, Any]]:
    """List rendered PNG and SVG figure artifacts with sizes and SHA-256 digests.

    Args:
        figures_dir: Directory containing exported charts.

    Returns:
        Mapping of figure filename to metadata dictionary.
    """
    inventory: dict[str, dict[str, Any]] = {}
    if not figures_dir.exists():
        return inventory
    for path in sorted(figures_dir.iterdir()):
        if path.is_file() and path.suffix.lower() in (".png", ".svg"):
            inventory[path.name] = {
                "bytes": path.stat().st_size,
                "sha256": _sha256_file(path),
            }
    return inventory


def build_dataset_manifest(
    *,
    repo_root: Path,
    raw_crawl_dir: Path,
    data_dir: Path,
    figures_dir: Path,
    manifest_path: Path,
    mode: str = "live",
) -> dict[str, Any]:
    """Build and atomically write ``dataset_manifest.json``.

    Args:
        repo_root: Repository root path for Git commit detection.
        raw_crawl_dir: Input crawl directory (``data/01_raw/crawl`` or fixture path).
        data_dir: Working data root containing ``02_staging`` through ``05_marts``.
        figures_dir: Output directory holding rendered PNG/SVG figures.
        manifest_path: Destination JSON file path (``outputs/dataset_manifest.json``).
        mode: Execution mode label (``"live"`` or ``"dry_run"``).

    Returns:
        Manifest dictionary written to ``manifest_path``.
    """
    staging_dir = data_dir / "02_staging"
    quarantine_dir = data_dir / "03_quarantine"
    processed_dir = data_dir / "04_processed"
    marts_dir = data_dir / "05_marts"

    raw_rows = _count_raw_jsonl_rows(raw_crawl_dir)
    staged_jobs = _parquet_row_count(staging_dir / "jobs_staged.parquet")
    cleaned_jobs = _parquet_row_count(staging_dir / "jobs_cleaned.parquet")
    deduped_jobs = _parquet_row_count(staging_dir / "jobs_deduped.parquet")
    it_jobs = _parquet_row_count(staging_dir / "jobs_it.parquet")
    processed_jobs = _parquet_row_count(processed_dir / "jobs_processed.parquet")

    q_step02 = _parquet_row_count(quarantine_dir / "step02_technical.parquet")
    q_step03 = _parquet_row_count(quarantine_dir / "step03_url_dups.parquet")
    q_step04 = _parquet_row_count(quarantine_dir / "step04_non_it.parquet")
    quarantine_total = q_step02 + q_step03 + q_step04
    e2e_diff = staged_jobs - (processed_jobs + quarantine_total)

    track1_counts = {
        p.name: _parquet_row_count(p)
        for p in sorted(staging_dir.glob("track1_*.parquet"))
        if staging_dir.exists()
    }

    manifest: dict[str, Any] = {
        "version": PACKAGE_VERSION,
        "mode": mode,
        "generated_at_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "git_commit": _git_commit_hash(repo_root),
        "row_counts": {
            "01_raw_crawl_jsonl": raw_rows,
            "02_staging_jobs": staged_jobs,
            "02_staging_cleaned": cleaned_jobs,
            "02_staging_deduped": deduped_jobs,
            "02_staging_it": it_jobs,
            "03_quarantine_step02_technical": q_step02,
            "03_quarantine_step03_url_dups": q_step03,
            "03_quarantine_step04_non_it": q_step04,
            "04_processed_jobs": processed_jobs,
            "track1_staging_tables": track1_counts,
        },
        "conservation": {
            "staged_input": staged_jobs,
            "processed_kept": processed_jobs,
            "quarantine_and_dups": quarantine_total,
            "diff": e2e_diff,
            "passed": e2e_diff == 0,
        },
        "marts": _marts_inventory(marts_dir),
        "figures": _figures_inventory(figures_dir),
    }

    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    part = manifest_path.with_name(manifest_path.name + ".part")
    part.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    part.replace(manifest_path)
    return manifest
