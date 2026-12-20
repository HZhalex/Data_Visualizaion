"""Pipeline Step 06: Comprehensive audit report, Canary verification, and Control-Source checks.

Verifies end-to-end conservation (``diff == 0``), evaluates the 28 Canary Samples,
checks minimum sample sizes (``n >= 200``, tagging ``[WARN: LOW_N]``), runs
Track 1 vs. Track 2 control checks, and writes ``outputs/audit_logs/pipeline_audit_report.md``.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from validation.audit import run_full_pipeline_audit


def run_step(data_dir: Path, audit_dir: Path) -> dict[str, Any]:
    """Execute Step 06 comprehensive pipeline audit.

    Args:
        data_dir: Root data directory containing staging, quarantine, and processed layers.
        audit_dir: Output directory for ``pipeline_audit_report.md``.

    Returns:
        Audit summary dictionary returned by ``run_full_pipeline_audit``.
    """
    report_path = audit_dir / "pipeline_audit_report.md"
    summary = run_full_pipeline_audit(data_dir, report_path)
    print(
        f"[step06] audit complete: staged={summary['staged_count']} "
        f"processed={summary['processed_count']} quarantine={summary['quarantine_total']} "
        f"canaries={summary['canaries_passed']}/{summary['canaries_found']} -> {report_path}"
    )
    return summary


def main() -> None:
    """CLI entrypoint for Pipeline Step 06.

    Returns:
        None.
    """
    parser = argparse.ArgumentParser(
        description="Step 06: Audit conservation, canaries & control sources"
    )
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--audit-dir", type=Path, default=Path("outputs/audit_logs"))
    args = parser.parse_args()
    run_step(args.data_dir, args.audit_dir)


if __name__ == "__main__":
    main()
