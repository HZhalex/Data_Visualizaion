"""Step 01 ingestion (Unified Schema staging) and Step 02 technical cleaning.

Converts immutable raw JSONL crawl runs into the Unified Schema Contract
(``data/README.md``), strips HTML, normalizes Unicode NFC, resolves 6-language
relative dates against ``scraped_at``, normalizes ``city_norm`` before Step 03
fingerprinting, and routes technical rejects to quarantine with ``drop_reason``.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import pandas as pd
from bs4 import BeautifulSoup

from crawlers.places import city_norm_in, countries_in
from processing.config_loader import load_yaml_config

_TRACKING_PARAM_PREFIXES: tuple[str, ...] = ("utm_", "fbclid", "gclid", "mc_", "ref", "trk")
_HTML_TAG_RE = re.compile(r"<[a-zA-Z!/][^>]*>")
_MOJIBAKE_RE = re.compile(r"\ufffd{3,}")
_CJK_CHAR_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff]")

_RELATIVE_DATE_RULES: list[tuple[re.Pattern[str], int]] = [
    (
        re.compile(r"(?:today|just now|hôm nay|vừa đăng|vừa xong|今天|刚刚|今日|오늘|heute)", re.I),
        0,
    ),
    (re.compile(r"(?:yesterday|hôm qua|昨天|昨日|어제|gestern)", re.I), 1),
    (re.compile(r"(\d+)\s*(?:hour|hr|giờ|小时|時間|시간|stunde)", re.I), 0),
    (re.compile(r"(\d+)\s*(?:day|ngày|天|日|일|tag)", re.I), 1),
    (re.compile(r"(\d+)\s*(?:week|tuần|周|週間|주|woche)", re.I), 7),
    (re.compile(r"(\d+)\s*(?:month|tháng|个月|か月|ヶ月|개월|monat)", re.I), 30),
]

UNIFIED_STAGING_COLUMNS: tuple[str, ...] = (
    "record_id",
    "canary_id",
    "source_id",
    "source_layer",
    "run_id",
    "scraped_at",
    "job_url",
    "title",
    "company",
    "country",
    "date_posted",
    "posted_at_raw",
    "expires",
    "location_raw",
    "city_norm",
    "work_model_raw",
    "employment_type",
    "description",
    "description_len",
    "description_truncated",
    "skills_raw",
    "role_type_raw",
    "experience_level_raw",
    "is_remote_only_source",
    "has_full_description",
    "sector_tag",
)


def _is_missing(value: Any) -> bool:
    """Return ``True`` if ``value`` is ``None`` or a pandas/float NA sentinel.

    Args:
        value: Arbitrary scalar value.

    Returns:
        ``True`` when missing, else ``False``.
    """
    if value is None:
        return True
    if isinstance(value, (list, tuple, dict, set)) or hasattr(value, "tolist"):
        return False
    return bool(pd.isna(value))


def canonicalize_url(url: Any) -> str:
    """Strip tracking query parameters and trailing whitespace from a job URL.

    Args:
        url: Raw job URL string.

    Returns:
        Normalized canonical URL string (empty string if missing).
    """
    raw = "" if _is_missing(url) else str(url).strip()
    if not raw:
        return ""
    parts = urlsplit(raw)
    kept_params = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=False)
        if not k.lower().startswith(_TRACKING_PARAM_PREFIXES)
    ]
    clean_query = urlencode(sorted(kept_params))
    clean_path = parts.path.rstrip("/") or parts.path
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), clean_path, clean_query, ""))


def normalize_text(value: Any, *, strip_html: bool = False) -> str | None:
    """Normalize text with Unicode NFC, optional HTML stripping, and trimmed whitespace.

    Args:
        value: Arbitrary input cell value.
        strip_html: Whether to parse and strip HTML tags first.

    Returns:
        Cleaned string or ``None`` if blank/null.
    """
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value)
    if strip_html and _HTML_TAG_RE.search(text):
        text = BeautifulSoup(text, "html.parser").get_text("\n", strip=True)
    text = unicodedata.normalize("NFC", text).strip()
    return text or None


def make_record_id(source_id: str, country: str, run_id: str, unique_seed: str) -> str:
    """Build deterministic ``record_id`` matching ``{source_id}__{country}__{run_id}__{sha256_8}``.

    Args:
        source_id: Canonical source identifier.
        country: ISO-2 country code or ``"UNKNOWN"``.
        run_id: Crawl run identifier.
        unique_seed: Canonical URL or original ID string.

    Returns:
        Deterministic record identifier string.
    """
    digest = hashlib.sha256(unique_seed.encode("utf-8")).hexdigest()[:8]
    return f"{source_id}__{country}__{run_id}__{digest}"


def _parse_iso_date(raw: Any) -> str | None:
    """Parse an absolute ISO/common date string into ``YYYY-MM-DD``.

    Args:
        raw: Candidate date string.

    Returns:
        ISO date string ``YYYY-MM-DD`` or ``None``.
    """
    if _is_missing(raw):
        return None
    text = str(raw).strip()
    if not text:
        return None
    if re.match(r"^\d{4}-\d{2}-\d{2}", text):
        return text[:10]
    parsed = pd.to_datetime(text, errors="coerce", utc=True)
    if pd.isna(parsed):
        return None
    return parsed.date().isoformat()


def parse_posted_date(
    date_posted: Any,
    posted_at_raw: Any,
    scraped_at: str,
) -> str | None:
    """Resolve ``date_posted`` (``YYYY-MM-DD``) from absolute or 6-language relative text.

    Args:
        date_posted: Existing date string if present.
        posted_at_raw: Relative posting text (e.g. ``"3 ngày trước"``, ``"2 weeks ago"``).
        scraped_at: ISO-8601 UTC crawl timestamp serving as anchor date.

    Returns:
        Resolved ``YYYY-MM-DD`` string or ``None``.
    """
    direct = _parse_iso_date(date_posted)
    if direct:
        return direct
    if _is_missing(posted_at_raw):
        return None
    posted_str = str(posted_at_raw).strip()
    if not posted_str:
        return None
    anchor_str = _parse_iso_date(scraped_at)
    anchor = (
        datetime.fromisoformat(anchor_str).replace(tzinfo=UTC).date()
        if anchor_str
        else datetime.now(UTC).date()
    )
    direct_raw = _parse_iso_date(posted_str)
    if direct_raw:
        return direct_raw
    for rx, multiplier in _RELATIVE_DATE_RULES:
        match = rx.search(posted_str)
        if match:
            qty = int(match.group(1)) if match.lastindex else 1
            days = qty * multiplier
            return (anchor - timedelta(days=days)).isoformat()
    return None


def _is_full_description(
    description: str | None,
    desc_truncated: bool,
    min_chars: int,
    min_chars_cjk: int,
) -> bool:
    """Determine record-level ``has_full_description`` accounting for CJK character density.

    Chinese/Japanese characters carry whole-word semantics, so a lower character
    threshold (``min_chars_cjk``) prevents unfairly excluding complete ZH/JA JDs.

    Args:
        description: Plain-text description string.
        desc_truncated: Whether source flagged snippet truncation.
        min_chars: Character threshold for Latin/Vietnamese/Korean text.
        min_chars_cjk: Character threshold when >= 30% characters are Hanzi/Kana.

    Returns:
        ``True`` if the record has a complete, non-truncated description.
    """
    if desc_truncated or not description:
        return False
    length = len(description)
    cjk_count = len(_CJK_CHAR_RE.findall(description))
    threshold = min_chars_cjk if (cjk_count / max(length, 1)) >= 0.30 else min_chars
    return length >= threshold


def _source_metadata(source_id: str) -> tuple[bool, bool, str, int, int]:
    """Read source flags and full-description char thresholds from ``sources_registry.yaml``.

    Args:
        source_id: Raw source identifier.

    Returns:
        Tuple of ``(is_remote_only, default_full_desc, default_sector_tag, min_chars, min_cjk)``.
    """
    reg = load_yaml_config("sources_registry.yaml")
    thresholds = reg.get("quality_thresholds") or {}
    min_chars = int(thresholds.get("min_full_description_chars", 250))
    min_cjk = int(thresholds.get("min_full_description_chars_cjk", 120))
    t2 = reg.get("track2_job_postings") or {}
    meta = t2.get(source_id) or {}
    return (
        bool(meta.get("is_remote_only_source", False)),
        bool(meta.get("default_has_full_description", True)),
        str(meta.get("sector_tag") or "private_market"),
        min_chars,
        min_cjk,
    )


def _normalize_raw_record(
    raw: dict[str, Any],
    *,
    fallback_run_id: str,
    fallback_source: str,
) -> dict[str, Any]:
    """Convert one raw JSONL dictionary to the Unified Schema Contract row.

    Args:
        raw: Decoded JSONL object from ``01_raw/crawl/``.
        fallback_run_id: Run ID inferred from parent directory when missing.
        fallback_source: Source ID inferred from filename when missing.

    Returns:
        Normalized record dictionary conforming to ``UNIFIED_STAGING_COLUMNS``.
    """
    source_id = str(raw.get("site") or raw.get("source_id") or fallback_source).strip().lower()
    run_id = str(raw.get("run_id") or fallback_run_id).strip()
    scraped_at = str(raw.get("scraped_at") or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"))
    job_url = canonicalize_url(raw.get("job_url"))
    country_raw = str(raw.get("country") or "").strip().upper()
    country = country_raw if len(country_raw) == 2 and country_raw.isalpha() else "UNKNOWN"
    title = normalize_text(raw.get("title"), strip_html=True) or ""
    description = normalize_text(raw.get("description"), strip_html=True)
    desc_len = len(description) if description else 0
    desc_trunc = bool(raw.get("description_truncated", False))

    is_remote_only, _default_full, default_sector, min_chars, min_cjk = _source_metadata(source_id)
    # Record-level evaluation: never hardcode has_full_description solely by source.
    has_full_desc = _is_full_description(description, desc_trunc, min_chars, min_cjk)

    raw_skills = raw.get("skills") or raw.get("skills_raw") or []
    skills_list = (
        [str(s).strip() for s in raw_skills if str(s).strip()]
        if isinstance(raw_skills, list)
        else []
    )

    seed = job_url or str(raw.get("canary_id") or f"{title}|{raw.get('company') or ''}")
    return {
        "record_id": make_record_id(source_id, country, run_id, seed),
        "canary_id": normalize_text(raw.get("canary_id")),
        "source_id": source_id,
        "source_layer": str(raw.get("source_layer") or "crawl_live"),
        "run_id": run_id,
        "scraped_at": scraped_at,
        "job_url": job_url,
        "title": title,
        "company": normalize_text(raw.get("company"), strip_html=True),
        "country": country,
        "date_posted": _parse_iso_date(raw.get("date_posted")),
        "posted_at_raw": normalize_text(raw.get("posted_at") or raw.get("posted_at_raw")),
        "expires": _parse_iso_date(raw.get("expires")),
        "location_raw": normalize_text(raw.get("location") or raw.get("location_raw")),
        "city_norm": None,
        "work_model_raw": normalize_text(raw.get("work_model") or raw.get("work_model_raw")),
        "employment_type": normalize_text(raw.get("employment_type")),
        "description": description,
        "description_len": desc_len,
        "description_truncated": desc_trunc,
        "skills_raw": skills_list,
        "role_type_raw": normalize_text(raw.get("role_type") or raw.get("role_type_raw")),
        "experience_level_raw": normalize_text(
            raw.get("experience_level") or raw.get("experience_level_raw")
        ),
        "is_remote_only_source": is_remote_only,
        "has_full_description": has_full_desc,
        "sector_tag": str(raw.get("sector_tag") or default_sector),
    }


def ingest_crawl_directory(crawl_root: Path) -> pd.DataFrame:
    """Ingest all immutable ``*.jsonl`` files under ``crawl_root`` into a staged DataFrame.

    Args:
        crawl_root: Directory containing ``{run_id}/*.jsonl`` crawl runs.

    Returns:
        DataFrame conforming to ``UNIFIED_STAGING_COLUMNS``.
    """
    records: list[dict[str, Any]] = []
    if not crawl_root.exists():
        return pd.DataFrame(columns=list(UNIFIED_STAGING_COLUMNS))

    for jsonl_path in sorted(crawl_root.rglob("*.jsonl")):
        if jsonl_path.name.startswith("."):
            continue
        fallback_run_id = jsonl_path.parent.name
        fallback_source = jsonl_path.stem.split("-")[0]
        with jsonl_path.open(encoding="utf-8") as fh:
            for raw_line in fh:
                line = raw_line.strip()
                if not line:
                    continue
                row = json.loads(line)
                records.append(
                    _normalize_raw_record(
                        row,
                        fallback_run_id=fallback_run_id,
                        fallback_source=fallback_source,
                    )
                )
    if not records:
        return pd.DataFrame(columns=list(UNIFIED_STAGING_COLUMNS))
    return pd.DataFrame(records, columns=list(UNIFIED_STAGING_COLUMNS))


def _evaluate_technical_drop(row: dict[str, Any]) -> str | None:
    """Return a non-null ``drop_reason`` if a row fails technical quality checks.

    Args:
        row: Partially cleaned staging row dictionary.

    Returns:
        Reason string (``missing_url``, ``missing_title``, ``encoding_error``,
        ``expired``, ``unknown_country``) or ``None`` if valid.
    """
    if not row.get("job_url"):
        return "missing_url"
    title = str(row.get("title") or "").strip()
    if not title:
        return "missing_title"
    combined = f"{title} {row.get('description') or ''}"
    if _MOJIBAKE_RE.search(combined):
        return "encoding_error"
    expires = _parse_iso_date(row.get("expires"))
    scraped_date = _parse_iso_date(row.get("scraped_at"))
    if expires and scraped_date and expires < scraped_date:
        return "expired"
    if row.get("country") == "UNKNOWN":
        return "unknown_country"
    return None


def clean_technical_frame(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Run Step 02 technical cleaning, date resolution, and ``city_norm`` extraction.

    Strictly preserves row conservation: every input row appears in either
    ``kept`` or ``quarantine`` (never both, never dropped silently).

    Args:
        df: Staged DataFrame from Step 01.

    Returns:
        Tuple of ``(kept_df, quarantine_df)`` where ``quarantine_df`` carries a
        ``drop_reason`` column.
    """
    kept_rows: list[dict[str, Any]] = []
    quarantined_rows: list[dict[str, Any]] = []

    reg = load_yaml_config("sources_registry.yaml")
    thresholds = reg.get("quality_thresholds") or {}
    min_chars = int(thresholds.get("min_full_description_chars", 250))
    min_cjk = int(thresholds.get("min_full_description_chars_cjk", 120))

    for orig in df.to_dict(orient="records"):
        row = dict(orig)
        row["title"] = normalize_text(row.get("title"), strip_html=True) or ""
        row["description"] = normalize_text(row.get("description"), strip_html=True)
        row["description_len"] = len(row["description"]) if row["description"] else 0
        row["has_full_description"] = _is_full_description(
            row["description"], bool(row.get("description_truncated")), min_chars, min_cjk
        )
        row["date_posted"] = parse_posted_date(
            row.get("date_posted"), row.get("posted_at_raw"), str(row.get("scraped_at") or "")
        )

        loc_raw = normalize_text(row.get("location_raw"))
        row["location_raw"] = loc_raw
        # Re-detect country using upgraded config-driven places.py if UNKNOWN.
        if row.get("country") == "UNKNOWN":
            detected = countries_in(loc_raw)
            if len(detected) == 1:
                row["country"] = next(iter(detected))

        # Normalize city_norm right here in Step 02 so Step 03 fingerprint can use it.
        if row.get("country") != "UNKNOWN":
            row["city_norm"] = city_norm_in(loc_raw, row.get("country"))

        reason = _evaluate_technical_drop(row)
        if reason:
            row["drop_reason"] = reason
            quarantined_rows.append(row)
        else:
            kept_rows.append(row)

    base_cols = list(df.columns) if len(df.columns) else list(UNIFIED_STAGING_COLUMNS)
    kept_df = pd.DataFrame(kept_rows, columns=base_cols)
    quarantine_df = pd.DataFrame(quarantined_rows, columns=[*base_cols, "drop_reason"])
    return kept_df, quarantine_df
