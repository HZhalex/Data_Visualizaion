"""Unit & end-to-end tests for row conservation, 2-tier dedup, contracts, and 28 Canaries."""

import importlib.util
from pathlib import Path

import pandas as pd
import pytest

from processing.clean import canonicalize_url
from processing.dedupe import make_fp_key
from validation.canary import evaluate_canaries
from validation.conservation import (
    ConservationError,
    ContractViolationError,
    assert_conservation,
    validate_staging_contract,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = REPO_ROOT / "tests" / "fixtures"


def _load_pipeline_module(script_name: str):
    path = REPO_ROOT / "pipeline" / script_name
    spec = importlib.util.spec_from_file_location(script_name.replace(".py", ""), path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_conservation_passes_and_raises_on_any_missing_row():
    in_df = pd.DataFrame({"source_id": ["a", "a", "b"], "id": [1, 2, 3]})
    kept = pd.DataFrame({"source_id": ["a"], "id": [1]})
    quarantine = pd.DataFrame({"source_id": ["b"], "id": [3]})
    dups = pd.DataFrame({"source_id": ["a"], "id": [2]})

    rep = assert_conservation("test_ok", in_df, kept, quarantine_df=quarantine, dup_df=dups)
    assert rep.passed is True
    assert rep.diff == 0
    assert rep.per_source_diffs == {"a": 0, "b": 0}

    # Drop 1 row silently -> must raise ConservationError immediately
    with pytest.raises(ConservationError):
        assert_conservation("test_missing", in_df, kept, quarantine_df=quarantine)

    # Same total count (3 == 3) but swapped source_id -> per-source check MUST fail!
    bad_q = pd.DataFrame({"source_id": ["a"], "id": [3]})
    with pytest.raises(ConservationError):
        assert_conservation("test_source_mismatch", in_df, kept, quarantine_df=bad_q, dup_df=dups)


def test_staging_contract_rejects_missing_cols_and_null_provenance():
    with pytest.raises(ContractViolationError):
        validate_staging_contract(pd.DataFrame({"record_id": ["1"]}), step_name="bad_schema")

    valid_row = {
        "record_id": "src__VN__20261218_000000__12345678",
        "source_id": "itviec",
        "source_layer": "crawl_live",
        "run_id": "20261218_000000",
        "scraped_at": "2026-12-18T00:00:00Z",
        "job_url": "https://itviec.com/1",
        "title": "Backend Engineer",
        "country": "VN",
        "description_len": 300,
        "description_truncated": False,
        "is_remote_only_source": False,
        "has_full_description": True,
    }
    validate_staging_contract(pd.DataFrame([valid_row]))

    bad_prov = dict(valid_row, run_id="")
    with pytest.raises(ContractViolationError):
        validate_staging_contract(pd.DataFrame([bad_prov]))


def test_canonical_url_and_sha256_fp_key_are_deterministic():
    u1 = canonicalize_url("https://VietnamWorks.com/job/123/?utm_source=fb&ref=home&id=9")
    u2 = canonicalize_url("https://vietnamworks.com/job/123?id=9")
    assert u1 == u2 == "https://vietnamworks.com/job/123?id=9"

    k1 = make_fp_key("Acme JSC", "Senior Backend!", "VN", "ho_chi_minh", "2026-12-10", None)
    k2 = make_fp_key("acme jsc", "senior backend", "vn", "ho_chi_minh", "2026-12-18", None)
    assert k1 == k2 and len(k1) == 16


def test_end_to_end_steps_01_to_06_on_28_canary_fixtures(tmp_path):
    data_dir = tmp_path / "data"
    audit_dir = tmp_path / "audit_logs"

    s01 = _load_pipeline_module("01_ingest_and_stage.py")
    s02 = _load_pipeline_module("02_clean_technical.py")
    s03 = _load_pipeline_module("03_dedupe_and_fingerprint.py")
    s04 = _load_pipeline_module("04_filter_it_domain.py")
    s05 = _load_pipeline_module("05_extract_features.py")
    s06 = _load_pipeline_module("06_audit_and_validate.py")

    # Run twice to confirm full idempotency
    for _ in range(2):
        staged_n = s01.run_step(
            FIXTURES_DIR / "crawl_sample",
            FIXTURES_DIR / "external_sample",
            data_dir / "02_staging",
            audit_dir,
        )
        kept2, q2 = s02.run_step(data_dir)
        kept3, dup3 = s03.run_step(data_dir, audit_dir)
        kept4, q4 = s04.run_step(data_dir, audit_dir)
        proc5 = s05.run_step(data_dir)
        summary = s06.run_step(data_dir, audit_dir)

    # Exact global conservation check: 29 total input rows (28 canaries + 1 URL partner)
    assert staged_n == 29
    assert staged_n == proc5 + q2 + dup3 + q4
    assert summary["conservation_all_passed"] is True

    # ALL 28/28 Canary Samples MUST pass 100%!
    processed = pd.read_parquet(data_dir / "04_processed" / "jobs_processed.parquet")
    q_step02 = pd.read_parquet(data_dir / "03_quarantine" / "step02_technical.parquet")
    q_step03 = pd.read_parquet(data_dir / "03_quarantine" / "step03_url_dups.parquet")
    q_step04 = pd.read_parquet(data_dir / "03_quarantine" / "step04_non_it.parquet")
    results = evaluate_canaries(
        processed,
        quarantine_step02=q_step02,
        quarantine_step03=q_step03,
        quarantine_step04=q_step04,
    )
    failures = [(r.canary_id, r.mismatches) for r in results if not r.passed]
    assert failures == [], f"Canary mismatches: {failures}"
    assert summary["canaries_found"] == 28
    assert summary["canaries_passed"] == 28

    # Audit artifacts must all exist
    for expected_file in (
        "01_staging_summary.md",
        "03_dedupe_report.md",
        "04_ambiguous_sample.csv",
        "04_qc_sample_200.csv",
        "pipeline_audit_report.md",
    ):
        assert (audit_dir / expected_file).exists(), f"Missing audit output: {expected_file}"

    # Verify cross-source overlap matrix detected the VN ITViec x TopCV duplicate pair
    assert "itviec" in (audit_dir / "03_dedupe_report.md").read_text(encoding="utf-8")
    assert "topcv" in (audit_dir / "03_dedupe_report.md").read_text(encoding="utf-8")
