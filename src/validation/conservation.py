"""Row conservation, statistical diff, provenance, and Data Contract validators.

Every pipeline transformation step (01 through 06) invokes these checks so any
silent row loss, provenance gap, or schema drift raises immediately.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd

REQUIRED_PROVENANCE_COLS: tuple[str, ...] = (
    "record_id",
    "source_id",
    "run_id",
    "scraped_at",
    "country",
)

REQUIRED_STAGING_COLS: tuple[str, ...] = (
    *REQUIRED_PROVENANCE_COLS,
    "source_layer",
    "job_url",
    "title",
    "description_len",
    "description_truncated",
    "is_remote_only_source",
    "has_full_description",
)


class ConservationError(RuntimeError):
    """Raised when ``Input != Kept + Quarantine + Dup`` globally or per source."""


class ContractViolationError(RuntimeError):
    """Raised when a DataFrame violates the Unified Schema or Provenance contract."""


@dataclass(frozen=True)
class StepConservationReport:
    """Conservation verification snapshot for a single pipeline step."""

    step_name: str
    input_count: int
    kept_count: int
    quarantine_count: int
    dup_count: int
    diff: int
    per_source_diffs: dict[str, int]
    passed: bool


def _counts_by_source(df: pd.DataFrame | None) -> dict[str, int]:
    """Count rows grouped by ``source_id`` (empty dict if frame is None/empty).

    Args:
        df: Optional DataFrame with a ``source_id`` column.

    Returns:
        Mapping of ``source_id`` to integer row count.
    """
    if df is None or df.empty or "source_id" not in df.columns:
        return {}
    counts = df["source_id"].astype(str).value_counts()
    return {str(k): int(v) for k, v in counts.items()}


def assert_conservation(
    step_name: str,
    input_df: pd.DataFrame,
    kept_df: pd.DataFrame,
    quarantine_df: pd.DataFrame | None = None,
    dup_df: pd.DataFrame | None = None,
) -> StepConservationReport:
    """Verify ``Input == Kept + Quarantine + Dup`` both globally and per ``source_id``.

    Args:
        step_name: Identifier of the pipeline step (e.g. ``"step02_clean_technical"``).
        input_df: DataFrame entering the step.
        kept_df: DataFrame retained after the step.
        quarantine_df: Optional DataFrame of quarantined rows.
        dup_df: Optional DataFrame of dropped duplicate rows.

    Returns:
        ``StepConservationReport`` when conservation passes with zero deviation.

    Raises:
        ConservationError: If total or per-source deviation is non-zero.
    """
    in_n = len(input_df)
    kept_n = len(kept_df)
    q_n = len(quarantine_df) if quarantine_df is not None else 0
    d_n = len(dup_df) if dup_df is not None else 0
    total_diff = in_n - (kept_n + q_n + d_n)

    in_src = _counts_by_source(input_df)
    kept_src = _counts_by_source(kept_df)
    q_src = _counts_by_source(quarantine_df)
    d_src = _counts_by_source(dup_df)
    all_sources = sorted(set(in_src) | set(kept_src) | set(q_src) | set(d_src))
    per_source_diffs = {
        src: in_src.get(src, 0) - (kept_src.get(src, 0) + q_src.get(src, 0) + d_src.get(src, 0))
        for src in all_sources
    }
    bad_sources = {s: diff for s, diff in per_source_diffs.items() if diff != 0}
    passed = total_diff == 0 and not bad_sources

    report = StepConservationReport(
        step_name=step_name,
        input_count=in_n,
        kept_count=kept_n,
        quarantine_count=q_n,
        dup_count=d_n,
        diff=total_diff,
        per_source_diffs=per_source_diffs,
        passed=passed,
    )
    if not passed:
        raise ConservationError(
            f"Conservation violated at {step_name}: total_diff={total_diff}, "
            f"per_source_bad={bad_sources}"
        )
    return report


def validate_staging_contract(df: pd.DataFrame, *, step_name: str = "staging") -> None:
    """Validate required Unified Schema columns and 100% non-null provenance fields.

    Args:
        df: DataFrame to validate.
        step_name: Step label for contextual error reporting.

    Returns:
        None.

    Raises:
        ContractViolationError: If any required column is missing or provenance has nulls.
    """
    missing = [col for col in REQUIRED_STAGING_COLS if col not in df.columns]
    if missing:
        raise ContractViolationError(f"[{step_name}] Missing required schema columns: {missing}")
    if df.empty:
        return
    for col in REQUIRED_PROVENANCE_COLS:
        null_cnt = int(df[col].isna().sum() + (df[col].astype(str).str.strip() == "").sum())
        if null_cnt > 0:
            raise ContractViolationError(
                f"[{step_name}] Provenance violation: column '{col}' has {null_cnt} null/blank rows"
            )


def description_percentiles(df: pd.DataFrame) -> dict[str, float]:
    """Compute ``p10``, ``p50``, and ``p90`` percentiles of ``description_len``.

    Args:
        df: DataFrame containing a ``description_len`` column.

    Returns:
        Dictionary with keys ``p10``, ``p50``, ``p90`` (all ``0.0`` when empty).
    """
    if df.empty or "description_len" not in df.columns:
        return {"p10": 0.0, "p50": 0.0, "p90": 0.0}
    series = pd.to_numeric(df["description_len"], errors="coerce").fillna(0)
    return {
        "p10": round(float(series.quantile(0.10)), 1),
        "p50": round(float(series.quantile(0.50)), 1),
        "p90": round(float(series.quantile(0.90)), 1),
    }


def compute_stat_diff(before_df: pd.DataFrame, after_df: pd.DataFrame) -> dict[str, Any]:
    """Compute before-vs-after statistical summary of nulls, description length, and counts.

    Args:
        before_df: Input DataFrame prior to transformation.
        after_df: Kept DataFrame after transformation.

    Returns:
        Dictionary containing ``rows_before``, ``rows_after``, ``null_pct_before``,
        ``null_pct_after``, ``desc_pct_before``, and ``desc_pct_after``.
    """
    tracked_cols = ("company", "date_posted", "city_norm", "description")

    def _null_pct(frame: pd.DataFrame) -> dict[str, float]:
        if frame.empty:
            return {col: 0.0 for col in tracked_cols if col in frame.columns}
        return {
            col: round(float(frame[col].isna().mean() * 100.0), 2)
            for col in tracked_cols
            if col in frame.columns
        }

    return {
        "rows_before": len(before_df),
        "rows_after": len(after_df),
        "null_pct_before": _null_pct(before_df),
        "null_pct_after": _null_pct(after_df),
        "desc_pct_before": description_percentiles(before_df),
        "desc_pct_after": description_percentiles(after_df),
    }
