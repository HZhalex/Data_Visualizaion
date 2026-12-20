"""Step 03 two-tier deduplication (exact canonical URL + cross-platform SHA-256 fingerprint).

Uses deterministic ``hashlib.sha256`` hashing (never Python's randomized
``hash()``) so repeated runs are 100% idempotent. Tier 1 exact URL duplicates
are quarantined to ``step03_url_dups.parquet`` while Tier 2 cross-platform
duplicates remain flagged via ``is_fp_dup=True`` for source-overlap auditing.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from itertools import combinations
from typing import Any

import pandas as pd

from processing.clean import canonicalize_url

_PUNCT_SPACE_RE = re.compile(r"[^\w]+", re.UNICODE)


def _norm_key_token(value: Any) -> str:
    """Normalize a text field for deterministic cross-platform fingerprint matching.

    Args:
        value: Raw string field (company, title, city, or year-month).

    Returns:
        Lowercase Unicode-NFC alphanumeric token joined by single spaces.
    """
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    text = unicodedata.normalize("NFC", str(value)).casefold()
    return _PUNCT_SPACE_RE.sub(" ", text).strip()


def make_fp_key(
    company: str | None,
    title: str | None,
    country: str | None,
    city_norm: str | None,
    date_posted: str | None,
    scraped_at: str | None,
) -> str:
    """Compute a deterministic 16-hex SHA-256 cross-platform fingerprint key.

    Args:
        company: Company name.
        title: Job title.
        country: ISO-2 country code.
        city_norm: Canonical city key normalized in Step 02.
        date_posted: ``YYYY-MM-DD`` posting date (falls back to ``scraped_at``).
        scraped_at: ISO-8601 UTC crawl timestamp.

    Returns:
        16-character lowercase hex digest.
    """
    anchor = str(date_posted or scraped_at or "")
    year_month = anchor[:7] if len(anchor) >= 7 else ""
    parts = [
        _norm_key_token(company),
        _norm_key_token(title),
        _norm_key_token(country),
        _norm_key_token(city_norm),
        year_month,
    ]
    payload = "|".join(parts)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _quality_rank_key(row: dict[str, Any]) -> tuple[int, int, str, str]:
    """Build deterministic ranking key selecting the highest-quality duplicate copy.

    Prefers ``has_full_description=True``, then longest ``description_len``, then
    latest ``scraped_at``, then deterministic ``record_id`` tie-breaker.

    Args:
        row: Record dictionary.

    Returns:
        Comparable tuple where larger values win.
    """
    return (
        1 if row.get("has_full_description") else 0,
        int(row.get("description_len") or 0),
        str(row.get("scraped_at") or ""),
        str(row.get("record_id") or ""),
    )


def _split_url_duplicates(
    records: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Partition records into canonical URL winners and quarantined exact URL duplicates.

    Args:
        records: List of row dictionaries with canonicalized ``job_url``.

    Returns:
        Tuple of ``(kept_records, url_dup_records)``.
    """
    best_idx_by_url: dict[str, int] = {}
    for idx, row in enumerate(records):
        url = str(row.get("job_url") or "")
        if url not in best_idx_by_url or _quality_rank_key(row) > _quality_rank_key(
            records[best_idx_by_url[url]]
        ):
            best_idx_by_url[url] = idx

    kept_records: list[dict[str, Any]] = []
    url_dup_records: list[dict[str, Any]] = []
    for idx, orig in enumerate(records):
        row = dict(orig)
        url = str(row.get("job_url") or "")
        row["fp_key"] = make_fp_key(
            row.get("company"),
            row.get("title"),
            row.get("country"),
            row.get("city_norm"),
            row.get("date_posted"),
            row.get("scraped_at"),
        )
        if best_idx_by_url[url] == idx:
            row["is_url_dup"] = False
            row["is_fp_dup"] = False
            kept_records.append(row)
        else:
            row["is_url_dup"] = True
            row["is_fp_dup"] = False
            row["drop_reason"] = "url_duplicate"
            url_dup_records.append(row)
    return kept_records, url_dup_records


def _flag_cross_platform_duplicates(kept_records: list[dict[str, Any]]) -> pd.DataFrame:
    """Flag Tier 2 cross-platform duplicates in place and build the overlap matrix.

    Args:
        kept_records: Canonical URL records retained after Tier 1.

    Returns:
        DataFrame with columns ``source_a``, ``source_b``, and ``shared_fps``.
    """
    best_kept_by_fp: dict[str, int] = {}
    sources_by_fp: dict[str, set[str]] = {}
    for idx, row in enumerate(kept_records):
        fp = str(row["fp_key"])
        sources_by_fp.setdefault(fp, set()).add(str(row.get("source_id") or ""))
        if fp not in best_kept_by_fp or _quality_rank_key(row) > _quality_rank_key(
            kept_records[best_kept_by_fp[fp]]
        ):
            best_kept_by_fp[fp] = idx

    for idx, row in enumerate(kept_records):
        if best_kept_by_fp[str(row["fp_key"])] != idx:
            row["is_fp_dup"] = True

    overlap_counts: dict[tuple[str, str], int] = {}
    for src_set in sources_by_fp.values():
        for src_a, src_b in combinations(sorted(src_set), 2):
            overlap_counts[(src_a, src_b)] = overlap_counts.get((src_a, src_b), 0) + 1

    return pd.DataFrame(
        [
            {"source_a": src_a, "source_b": src_b, "shared_fps": count}
            for (src_a, src_b), count in sorted(
                overlap_counts.items(), key=lambda item: (-item[1], item[0])
            )
        ],
        columns=["source_a", "source_b", "shared_fps"],
    )


def dedupe_two_tier(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Apply Tier 1 exact-URL dedup and Tier 2 cross-platform fingerprinting.

    Conservation guarantee:
    ``len(df) == len(kept_df) + len(url_dups_df)``.
    Within ``kept_df``, Tier 2 cross-platform duplicates are flagged with
    ``is_fp_dup = True`` (not dropped) so downstream audits can compute source
    overlap while marts filter ``is_fp_dup == False``.

    Args:
        df: Cleaned DataFrame from Step 02.

    Returns:
        Tuple of ``(kept_df, url_dups_quarantine_df, cross_source_overlap_df)``.
    """
    if df.empty:
        empty_kept = df.copy()
        for col in ("is_url_dup", "is_fp_dup", "fp_key"):
            empty_kept[col] = pd.Series(dtype="object")
        empty_q = empty_kept.copy()
        empty_q["drop_reason"] = pd.Series(dtype="object")
        return empty_kept, empty_q, pd.DataFrame(columns=["source_a", "source_b", "shared_fps"])

    work = df.copy()
    work["job_url"] = work["job_url"].map(canonicalize_url)
    kept_records, url_dup_records = _split_url_duplicates(work.to_dict(orient="records"))
    overlap_df = _flag_cross_platform_duplicates(kept_records)

    kept_cols = [*list(work.columns), "is_url_dup", "is_fp_dup", "fp_key"]
    kept_df = pd.DataFrame(kept_records, columns=kept_cols)
    url_dups_df = pd.DataFrame(url_dup_records, columns=[*kept_cols, "drop_reason"])
    return kept_df, url_dups_df, overlap_df
