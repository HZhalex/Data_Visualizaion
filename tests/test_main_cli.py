"""End-to-end CLI tests for main.py (--dry-run) and dataset_manifest.json generation."""

import json

import main as cli


def test_main_dry_run_end_to_end_produces_manifest_and_all_artifacts(tmp_path):
    work_dir = tmp_path / "dry_run"
    manifest_path = tmp_path / "dataset_manifest.json"
    args = cli.build_parser().parse_args(
        ["--dry-run", "--work-dir", str(work_dir), "--manifest-path", str(manifest_path)]
    )
    manifest = cli.run_pipeline(args)

    assert manifest_path.exists()
    loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert loaded == manifest
    assert loaded["mode"] == "dry_run"
    assert loaded["version"] == "0.1.0"
    assert loaded["generated_at_utc"].endswith("Z")
    assert loaded["conservation"]["passed"] is True
    assert loaded["conservation"]["diff"] == 0
    assert loaded["row_counts"]["02_staging_jobs"] == 29
    assert loaded["row_counts"]["04_processed_jobs"] == 23

    # 9 CSV marts with valid 64-char SHA-256 hashes
    assert len(loaded["marts"]) == 9
    for meta in loaded["marts"].values():
        assert meta["rows"] > 0
        assert len(meta["sha256"]) == 64

    # 8 PNG + 8 SVG = 16 rendered figure artifacts
    assert len(loaded["figures"]) == 16
    assert (work_dir / "audit_logs" / "pipeline_audit_report.md").exists()
    report_text = (work_dir / "audit_logs" / "pipeline_audit_report.md").read_text(encoding="utf-8")
    assert "đạt **28/28**" in report_text
