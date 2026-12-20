"""Canary sample evaluator tracking 28 fixed multilingual records across Steps 01-05.

Loads expectations from ``configs/canary_ids.yaml``, locates each canary across
processed and quarantine tables, checks all expected attributes, and renders a
Markdown comparison table for ``outputs/audit_logs/pipeline_audit_report.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd

from processing.config_loader import load_yaml_config


@dataclass(frozen=True)
class CanaryCheckResult:
    """Comparison result for a single canary sample."""

    canary_id: str
    found: bool
    actual_stage_outcome: str
    country: str
    city_norm: str | None
    it_status: str | None
    role_family: str | None
    seniority: str | None
    work_mode: str | None
    technologies: list[str]
    passed: bool
    mismatches: list[str]


def _index_by_canary(df: pd.DataFrame | None) -> dict[str, dict[str, Any]]:
    """Index rows carrying a non-null ``canary_id`` into a dictionary.

    Args:
        df: Optional DataFrame with a ``canary_id`` column.

    Returns:
        Mapping of ``canary_id`` to row dictionary.
    """
    if df is None or df.empty or "canary_id" not in df.columns:
        return {}
    indexed: dict[str, dict[str, Any]] = {}
    for row in df.to_dict(orient="records"):
        cid = row.get("canary_id")
        if cid and not (isinstance(cid, float) and pd.isna(cid)):
            indexed[str(cid)] = row
    return indexed


def _actual_outcome(
    cid: str,
    processed_idx: dict[str, dict[str, Any]],
    q_step02: dict[str, dict[str, Any]],
    q_step03: dict[str, dict[str, Any]],
    q_step04: dict[str, dict[str, Any]],
) -> tuple[str, dict[str, Any] | None]:
    """Determine which pipeline bucket holds ``cid`` and return its row dict.

    Args:
        cid: Canary identifier string.
        processed_idx: Indexed ``04_processed`` rows.
        q_step02: Indexed Step 02 technical quarantine rows.
        q_step03: Indexed Step 03 URL duplicate quarantine rows.
        q_step04: Indexed Step 04 non-IT quarantine rows.

    Returns:
        Tuple of ``(stage_outcome_label, row_dict_or_none)``.
    """
    if cid in q_step02:
        return "quarantine_step02_technical", q_step02[cid]
    if cid in q_step03:
        return "quarantine_step03_url_dup", q_step03[cid]
    if cid in q_step04:
        return "quarantine_step04_non_it", q_step04[cid]
    if cid not in processed_idx:
        return "missing", None
    row = processed_idx[cid]
    if bool(row.get("is_fp_dup")):
        return "fp_duplicate", row
    if row.get("it_status") == "ambiguous":
        return "kept_ambiguous", row
    if bool(row.get("is_remote_only_source")):
        return "kept_exclude_workmode_mart", row
    if not bool(row.get("has_full_description")):
        return "kept_exclude_cooccurrence_mart", row
    return "kept", row


def _check_fields(spec: dict[str, Any], outcome: str, row: dict[str, Any]) -> list[str]:
    """Compare one canary's actual extracted values against YAML expectations.

    Args:
        spec: Canary expectation entry from ``configs/canary_ids.yaml``.
        outcome: Observed stage outcome label.
        row: Actual row dictionary located in processed or quarantine table.

    Returns:
        List of human-readable mismatch strings (empty if 100% matched).
    """
    mismatches: list[str] = []
    if spec.get("expected_stage_outcome") and outcome != spec["expected_stage_outcome"]:
        mismatches.append(f"outcome={outcome}!={spec['expected_stage_outcome']}")

    scalar_checks = (
        ("expected_country", "country"),
        ("expected_city_norm", "city_norm"),
        ("expected_it_status", "it_status"),
        ("expected_role_family", "role_family"),
        ("expected_seniority", "seniority"),
        ("expected_work_mode", "work_mode"),
    )
    for exp_key, col in scalar_checks:
        if exp_key not in spec or spec[exp_key] is None:
            continue
        actual = row.get(col)
        if isinstance(actual, float) and pd.isna(actual):
            actual = None
        if actual != spec[exp_key]:
            mismatches.append(f"{col}={actual}!={spec[exp_key]}")

    if "expected_technologies" in spec and spec["expected_technologies"] is not None:
        raw_tech = row.get("technologies")
        if isinstance(raw_tech, (list, tuple)):
            actual_set = set(raw_tech)
        elif hasattr(raw_tech, "tolist") and not isinstance(raw_tech, (str, bytes)):
            actual_set = set(raw_tech.tolist())
        else:
            actual_set = set()
        expected_set = set(spec["expected_technologies"])
        if actual_set != expected_set:
            mismatches.append(f"tech={sorted(actual_set)}!={sorted(expected_set)}")
    return mismatches


def evaluate_canaries(
    processed_df: pd.DataFrame,
    *,
    quarantine_step02: pd.DataFrame | None = None,
    quarantine_step03: pd.DataFrame | None = None,
    quarantine_step04: pd.DataFrame | None = None,
) -> list[CanaryCheckResult]:
    """Evaluate all configured Canary Samples against pipeline outputs.

    Args:
        processed_df: Final Step 05 ``jobs_processed`` DataFrame.
        quarantine_step02: Optional Step 02 technical quarantine DataFrame.
        quarantine_step03: Optional Step 03 URL duplicate quarantine DataFrame.
        quarantine_step04: Optional Step 04 non-IT quarantine DataFrame.

    Returns:
        List of ``CanaryCheckResult`` objects ordered as in ``canary_ids.yaml``.
    """
    cfg = load_yaml_config("canary_ids.yaml")
    p_idx = _index_by_canary(processed_df)
    q2_idx = _index_by_canary(quarantine_step02)
    q3_idx = _index_by_canary(quarantine_step03)
    q4_idx = _index_by_canary(quarantine_step04)

    results: list[CanaryCheckResult] = []
    for spec in cfg.get("canaries") or []:
        cid = str(spec["canary_id"])
        outcome, row = _actual_outcome(cid, p_idx, q2_idx, q3_idx, q4_idx)
        if row is None:
            results.append(
                CanaryCheckResult(
                    canary_id=cid,
                    found=False,
                    actual_stage_outcome="missing",
                    country="",
                    city_norm=None,
                    it_status=None,
                    role_family=None,
                    seniority=None,
                    work_mode=None,
                    technologies=[],
                    passed=False,
                    mismatches=["canary_id not found in dataset"],
                )
            )
            continue
        mismatches = _check_fields(spec, outcome, row)
        raw_tech = row.get("technologies")
        if isinstance(raw_tech, (list, tuple)):
            techs = [str(t) for t in raw_tech]
        elif hasattr(raw_tech, "tolist") and not isinstance(raw_tech, (str, bytes)):
            techs = [str(t) for t in raw_tech.tolist()]
        else:
            techs = []
        results.append(
            CanaryCheckResult(
                canary_id=cid,
                found=True,
                actual_stage_outcome=outcome,
                country=str(row.get("country") or ""),
                city_norm=None if pd.isna(row.get("city_norm")) else str(row.get("city_norm")),
                it_status=None if pd.isna(row.get("it_status")) else str(row.get("it_status")),
                role_family=None
                if pd.isna(row.get("role_family"))
                else str(row.get("role_family")),
                seniority=None if pd.isna(row.get("seniority")) else str(row.get("seniority")),
                work_mode=None if pd.isna(row.get("work_mode")) else str(row.get("work_mode")),
                technologies=techs,
                passed=not mismatches,
                mismatches=mismatches,
            )
        )
    return results


def render_canary_markdown(results: list[CanaryCheckResult]) -> str:
    """Format Canary evaluation results into a Markdown table for audit logs.

    Args:
        results: List of ``CanaryCheckResult`` instances.

    Returns:
        Markdown string summarizing present/passed canaries and per-row details.
    """
    present = [r for r in results if r.found]
    if not present:
        return (
            "_Không tìm thấy bản ghi Canary synthetic trong bộ dữ liệu thực này "
            "(chế độ live data)._\n"
        )

    passed = sum(1 for r in present if r.passed)
    header = (
        "| canary_id | country | outcome | it_status | role_family | "
        "seniority | work_mode | technologies | pass |"
    )
    lines = [
        f"Tìm thấy **{len(present)}/{len(results)}** Canary; đạt **{passed}/{len(present)}**.\n",
        header,
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in present:
        tech_str = ", ".join(r.technologies) if r.technologies else "-"
        status_str = "PASS" if r.passed else f"FAIL ({'; '.join(r.mismatches)})"
        lines.append(
            f"| `{r.canary_id}` | `{r.country}` | `{r.actual_stage_outcome}` | "
            f"`{r.it_status or '-'}` | `{r.role_family or '-'}` | `{r.seniority or '-'}` | "
            f"`{r.work_mode or '-'}` | {tech_str} | {status_str} |"
        )
    return "\n".join(lines) + "\n"
