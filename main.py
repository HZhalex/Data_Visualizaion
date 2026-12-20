"""Unified CLI orchestrator for the IT Workforce Data Visualization pipeline.

Examples:
    python main.py --dry-run
    python main.py --step all
    python main.py --step clean
    python main.py --step audit
    python main.py --step marts
    python main.py --step viz
    python main.py --step crawl --country VN DE SG --limit 50
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from validation.manifest import build_dataset_manifest

REPO_ROOT: Path = Path(__file__).resolve().parent
VALID_STEPS: tuple[str, ...] = ("all", "crawl", "clean", "audit", "marts", "viz")


@dataclass(frozen=True)
class RunContext:
    """Resolved directories and execution mode for a single CLI invocation."""

    mode: str
    raw_crawl_dir: Path
    raw_external_dir: Path
    data_dir: Path
    audit_dir: Path
    figures_dir: Path
    manifest_path: Path


def _resolve_context(
    dry_run: bool,
    work_dir: Path | None,
    manifest_path: Path | None = None,
) -> RunContext:
    """Resolve input/output paths, isolating ``--dry-run`` from live ``data/``.

    Args:
        dry_run: Whether to run on synthetic multilingual ``tests/fixtures/``.
        work_dir: Optional custom directory overriding ``outputs/dry_run`` in dry-run mode.
        manifest_path: Optional custom path for ``dataset_manifest.json``.

    Returns:
        Immutable ``RunContext`` with all directory paths.
    """
    target_manifest = manifest_path or (REPO_ROOT / "outputs" / "dataset_manifest.json")
    if dry_run:
        base = work_dir or (REPO_ROOT / "outputs" / "dry_run")
        return RunContext(
            mode="dry_run",
            raw_crawl_dir=REPO_ROOT / "tests" / "fixtures" / "crawl_sample",
            raw_external_dir=REPO_ROOT / "tests" / "fixtures" / "external_sample",
            data_dir=base / "data",
            audit_dir=base / "audit_logs",
            figures_dir=base / "figures",
            manifest_path=target_manifest,
        )
    data_root = work_dir or (REPO_ROOT / "data")
    return RunContext(
        mode="live",
        raw_crawl_dir=data_root / "01_raw" / "crawl",
        raw_external_dir=data_root / "01_raw" / "external",
        data_dir=data_root,
        audit_dir=REPO_ROOT / "outputs" / "audit_logs",
        figures_dir=REPO_ROOT / "outputs" / "figures",
        manifest_path=target_manifest,
    )


def _run_script(script_rel: str, extra_args: list[str]) -> None:
    """Run one standalone pipeline or crawler script via ``sys.executable``.

    Args:
        script_rel: Script path relative to ``REPO_ROOT``.
        extra_args: CLI arguments passed to the script.

    Returns:
        None.

    Raises:
        RuntimeError: If the subprocess exits with a non-zero status code.
    """
    cmd = [sys.executable, str(REPO_ROOT / script_rel), *extra_args]
    proc = subprocess.run(cmd, cwd=REPO_ROOT, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"Step failed ({proc.returncode}): {' '.join(cmd)}")


def _run_crawl_step(args: argparse.Namespace, ctx: RunContext) -> None:
    """Run live Track 1 open-data download and Track 2 job crawling.

    Args:
        args: Parsed CLI arguments.
        ctx: Active ``RunContext``.

    Returns:
        None.
    """
    if ctx.mode == "dry_run":
        print("[main] --dry-run active: skipping live network crawl, using tests/fixtures/")
        return
    if not args.skip_track1:
        _run_script(
            "src/crawlers/historical.py",
            ["--source", "all", "--out-dir", str(ctx.raw_external_dir)],
        )
    crawl_args = ["--limit", str(args.limit)]
    if args.country:
        crawl_args.extend(["--country", *args.country])
    else:
        crawl_args.extend(["--country", "VN", "SG", "CN", "JP", "KR", "IN", "AU", "US", "DE", "GB"])
    if args.sources:
        crawl_args.extend(["--sources", args.sources])
    _run_script("src/crawl.py", crawl_args)


def _run_clean_steps(ctx: RunContext) -> None:
    """Run Pipeline Steps 01 through 05 sequentially.

    Args:
        ctx: Active ``RunContext``.

    Returns:
        None.
    """
    _run_script(
        "pipeline/01_ingest_and_stage.py",
        [
            "--raw-crawl-dir",
            str(ctx.raw_crawl_dir),
            "--raw-external-dir",
            str(ctx.raw_external_dir),
            "--staging-dir",
            str(ctx.data_dir / "02_staging"),
            "--audit-dir",
            str(ctx.audit_dir),
        ],
    )
    _run_script("pipeline/02_clean_technical.py", ["--data-dir", str(ctx.data_dir)])
    _run_script(
        "pipeline/03_dedupe_and_fingerprint.py",
        ["--data-dir", str(ctx.data_dir), "--audit-dir", str(ctx.audit_dir)],
    )
    _run_script(
        "pipeline/04_filter_it_domain.py",
        ["--data-dir", str(ctx.data_dir), "--audit-dir", str(ctx.audit_dir)],
    )
    _run_script("pipeline/05_extract_features.py", ["--data-dir", str(ctx.data_dir)])


def run_pipeline(args: argparse.Namespace) -> dict[str, Any]:
    """Execute the requested pipeline stage(s) and refresh ``dataset_manifest.json``.

    Args:
        args: Parsed CLI arguments.

    Returns:
        Generated manifest dictionary.
    """
    ctx = _resolve_context(args.dry_run, args.work_dir, args.manifest_path)
    step = args.step

    if step == "crawl":
        _run_crawl_step(args, ctx)
    if step in ("all", "clean"):
        _run_clean_steps(ctx)
    if step in ("all", "audit"):
        _run_script(
            "pipeline/06_audit_and_validate.py",
            ["--data-dir", str(ctx.data_dir), "--audit-dir", str(ctx.audit_dir)],
        )
    if step in ("all", "marts"):
        _run_script("pipeline/07_build_marts.py", ["--data-dir", str(ctx.data_dir)])
    if step in ("all", "viz"):
        _run_script(
            "pipeline/08_render_charts.py",
            ["--marts-dir", str(ctx.data_dir / "05_marts"), "--figures-dir", str(ctx.figures_dir)],
        )

    manifest = build_dataset_manifest(
        repo_root=REPO_ROOT,
        raw_crawl_dir=ctx.raw_crawl_dir,
        data_dir=ctx.data_dir,
        figures_dir=ctx.figures_dir,
        manifest_path=ctx.manifest_path,
        mode=ctx.mode,
    )
    print(
        f"[main] finished step={step} mode={ctx.mode} "
        f"conservation_passed={manifest['conservation']['passed']} "
        f"marts={len(manifest['marts'])} figures={len(manifest['figures'])} "
        f"manifest={ctx.manifest_path}"
    )
    return manifest


def build_parser() -> argparse.ArgumentParser:
    """Create the argument parser for ``main.py``.

    Returns:
        Configured ``argparse.ArgumentParser`` instance.
    """
    parser = argparse.ArgumentParser(
        description="Unified CLI for Vietnam & Global IT Workforce Analysis (2021-2026)"
    )
    parser.add_argument(
        "--step",
        choices=VALID_STEPS,
        default="all",
        help="Pipeline stage to execute (default: all = Steps 01..08 + manifest)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run Steps 01..08 on synthetic 28-canary multilingual tests/fixtures/",
    )
    parser.add_argument(
        "--work-dir",
        type=Path,
        default=None,
        help="Optional working directory override (defaults to outputs/dry_run for --dry-run)",
    )
    parser.add_argument(
        "--manifest-path",
        type=Path,
        default=None,
        help="Optional custom output path for dataset_manifest.json",
    )
    parser.add_argument("--country", nargs="+", default=None, help="Country codes for --step crawl")
    parser.add_argument("--sources", default="", help="Comma-separated sources for --step crawl")
    parser.add_argument("--limit", type=int, default=100, help="Per-source limit for --step crawl")
    parser.add_argument(
        "--skip-track1",
        action="store_true",
        help="Skip Track 1 open-data download during --step crawl",
    )
    return parser


def main() -> None:
    """CLI entrypoint for ``main.py``.

    Returns:
        None.
    """
    parser = build_parser()
    args = parser.parse_args()
    run_pipeline(args)


if __name__ == "__main__":
    main()
