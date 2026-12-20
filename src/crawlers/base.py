"""Shared helpers for job-board crawlers, run metadata, and issue logging."""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup


def make_run_id(moment: datetime | None = None) -> str:
    """Create a UTC run identifier in ``YYYYMMDD_HHMMSS`` format.

    Args:
        moment: Optional timestamp to format; defaults to current UTC time.

    Returns:
        Formatted run identifier string.
    """
    ts = moment.astimezone(UTC) if moment else datetime.now(UTC)
    return ts.strftime("%Y%m%d_%H%M%S")


def utc_now_iso(moment: datetime | None = None) -> str:
    """Return an ISO-8601 UTC timestamp string (``YYYY-MM-DDTHH:MM:SSZ``).

    Args:
        moment: Optional timestamp to format; defaults to current UTC time.

    Returns:
        ISO-8601 UTC timestamp string.
    """
    ts = moment.astimezone(UTC) if moment else datetime.now(UTC)
    return ts.strftime("%Y-%m-%dT%H:%M:%SZ")


def stamp_record(
    row: dict[str, Any],
    *,
    run_id: str | None = None,
    scraped_at: str | None = None,
) -> dict[str, Any]:
    """Return a copy of a raw crawler record guaranteed to include run metadata.

    Args:
        row: Raw dictionary produced by a crawler.
        run_id: Run identifier to attach if absent.
        scraped_at: ISO-8601 UTC timestamp to attach if absent.

    Returns:
        New dictionary containing ``run_id`` and ``scraped_at``.
    """
    stamped = dict(row)
    if not stamped.get("run_id"):
        stamped["run_id"] = run_id or make_run_id()
    if not stamped.get("scraped_at"):
        stamped["scraped_at"] = scraped_at or utc_now_iso()
    return stamped


def write_jsonl(
    path: Path | str,
    rows: Iterable[dict[str, Any]],
    *,
    run_id: str | None = None,
    scraped_at: str | None = None,
) -> int:
    """Append stamped rows as UTF-8 JSON lines, creating parent directories.

    Args:
        path: Output JSONL file path.
        rows: Iterable of record dictionaries to serialize.
        run_id: Optional run identifier stamped onto records lacking one.
        scraped_at: Optional ISO-8601 UTC timestamp stamped onto records.

    Returns:
        Number of lines written.
    """
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    effective_run_id = run_id or make_run_id()
    effective_scraped = scraped_at or utc_now_iso()
    written = 0
    with out.open("a", encoding="utf-8") as fh:
        for row in rows:
            stamped = stamp_record(row, run_id=effective_run_id, scraped_at=effective_scraped)
            fh.write(json.dumps(stamped, ensure_ascii=False) + "\n")
            written += 1
    return written


def read_jsonl(path: Path | str) -> list[dict[str, Any]]:
    """Read all JSON-line records from a file (empty list if missing).

    Args:
        path: Input JSONL file path.

    Returns:
        List of decoded record dictionaries.
    """
    target = Path(path)
    if not target.exists():
        return []
    rows: list[dict[str, Any]] = []
    with target.open(encoding="utf-8") as fh:
        for raw_line in fh:
            line = raw_line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def write_run_meta(run_dir: Path, meta: dict[str, Any]) -> Path:
    """Atomically write ``run_meta.json`` inside a crawl run directory.

    Args:
        run_dir: Directory holding one crawl run's JSONL outputs.
        meta: JSON-serializable metadata dictionary.

    Returns:
        Path to the written ``run_meta.json`` file.
    """
    run_dir.mkdir(parents=True, exist_ok=True)
    meta_path = run_dir / "run_meta.json"
    part = run_dir / "run_meta.json.part"
    part.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    part.replace(meta_path)
    return meta_path


def log_source_issue(
    issues_path: Path,
    *,
    source_id: str,
    status: str,
    detail: str,
    endpoint: str = "",
) -> Path:
    """Append a structured source failure/block record to ``source_issues.md``.

    Args:
        issues_path: Path to ``outputs/audit_logs/source_issues.md``.
        source_id: Canonical source key from ``configs/sources_registry.yaml``.
        status: Observed status label (e.g. ``blocked``, ``degraded``, ``error``).
        detail: Honest technical reason (HTTP status, timeout, CAPTCHA, DOM change).
        endpoint: Optional URL or endpoint without secret tokens.

    Returns:
        Path to the updated markdown log file.
    """
    issues_path.parent.mkdir(parents=True, exist_ok=True)
    if not issues_path.exists():
        header = (
            "# Source Issues & Blocked Endpoints Audit Log\n\n"
            "| Timestamp (UTC) | Source ID | Status | Endpoint | Detail |\n"
            "|---|---|---|---|---|\n"
        )
        issues_path.write_text(header, encoding="utf-8")
    safe_detail = detail.replace("|", "/").replace("\n", " ").strip()
    safe_endpoint = endpoint.replace("|", "/").strip()
    line = f"| {utc_now_iso()} | `{source_id}` | `{status}` | `{safe_endpoint}` | {safe_detail} |\n"
    with issues_path.open("a", encoding="utf-8") as fh:
        fh.write(line)
    return issues_path


def interactive_scrape(
    page: Any,
    parse_fn: Callable[[BeautifulSoup], list[dict[str, Any]]],
    out_path: Path | str,
    *,
    interval: float = 2.0,
    label: str = "",
    run_id: str | None = None,
) -> dict[str, dict[str, Any]]:
    """Continuously scrape a page the user is manually navigating.

    The user logs in / scrolls / clicks "next page" in the visible browser while
    this loop re-reads the DOM every ``interval`` seconds, dedups by ``job_url``,
    stamps ``run_id`` and ``scraped_at``, and rewrites ``out_path`` atomically.

    Args:
        page: Active Playwright Page object.
        parse_fn: Callable turning a ``BeautifulSoup`` tree into raw job dicts.
        out_path: Destination JSONL path.
        interval: Polling interval in seconds.
        label: Log prefix identifying the site.
        run_id: Optional run identifier shared across the session.

    Returns:
        Mapping of ``job_url`` to collected raw record dictionaries.
    """
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    active_run_id = run_id or make_run_id()
    collected: dict[str, dict[str, Any]] = {}
    if out.exists():
        for row in read_jsonl(out):
            if row.get("job_url"):
                collected[row["job_url"]] = row
    try:
        while not page.is_closed():
            try:
                soup = BeautifulSoup(page.content(), "html.parser")
                now_iso = utc_now_iso()
                for row in parse_fn(soup):
                    url = row.get("job_url")
                    if url and url not in collected:
                        collected[url] = stamp_record(row, run_id=active_run_id, scraped_at=now_iso)
                part = out.with_name(out.name + ".part")
                with part.open("w", encoding="utf-8") as fh:
                    for row in collected.values():
                        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
                part.replace(out)
                print(f"[{label}] {len(collected)} unique jobs", flush=True)
            except Exception as exc:  # noqa: BLE001 - navigation in progress, keep scraping
                print(f"[{label}] scrape err: {str(exc)[:60]}", flush=True)
            time.sleep(interval)
    except KeyboardInterrupt:
        pass
    print(f"[{label}] done: {len(collected)} jobs -> {out}")
    return collected
