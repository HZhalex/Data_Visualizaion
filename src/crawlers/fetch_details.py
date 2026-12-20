"""Phase 2 detail fetcher for Vietnamese job boards lacking full descriptions.

Enriches Phase 1 listings from ``itviec``, ``topcv``, and ``topdev`` (VietnamWorks
already includes full descriptions via its search API). Uses a persistent URL
resume cache so interrupted runs never re-fetch already completed URLs, applies
polite randomized delays, and stops cleanly on Cloudflare/CAPTCHA/403/429 blocks
without ever attempting to bypass anti-bot protections.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup

from crawlers.base import (
    log_source_issue,
    make_run_id,
    read_jsonl,
    stamp_record,
    utc_now_iso,
)

SUPPORTED_SITES: tuple[str, ...] = ("itviec", "topcv", "topdev")

_BLOCK_MARKERS: tuple[str, ...] = (
    "just a moment...",
    "attention required! | cloudflare",
    "verify you are human",
    "cf-turnstile",
    "g-recaptcha",
    "hcaptcha",
    "access denied",
)


@dataclass(frozen=True)
class DetailFetchOptions:
    """Configuration bundle for detail enrichment runs."""

    cache_path: Path
    delay_range: tuple[float, float] = (2.0, 4.5)
    limit: int = 0
    run_id: str | None = None
    issues_path: Path | None = None


@dataclass(frozen=True)
class DetailFetchSummary:
    """Summary counters returned after running detail enrichment on one board."""

    site: str
    total_input: int
    skipped_cached: int
    skipped_already_full: int
    fetched_ok: int
    failed: int
    blocked: bool
    output_path: Path


def detect_anti_bot_block(html_text: str, status_code: int = 200) -> str | None:
    """Detect HTTP refusal or anti-bot / CAPTCHA pages without bypassing them.

    Args:
        html_text: Raw HTML body returned for a detail page.
        status_code: HTTP status code if available.

    Returns:
        Human-readable block reason string, or ``None`` if page looks normal.
    """
    if status_code in (401, 403, 429, 503):
        return f"HTTP {status_code}: blocked or rate-limited"
    lowered = (html_text or "").casefold()
    for marker in _BLOCK_MARKERS:
        if marker in lowered:
            return f"anti-bot/CAPTCHA gate detected ({marker})"
    return None


def _clean_block_text(elements: list[Any]) -> str:
    """Join text from multiple BeautifulSoup nodes cleanly with blank lines.

    Args:
        elements: Matched BeautifulSoup Tag elements.

    Returns:
        Cleaned plain-text description.
    """
    parts = [el.get_text("\n", strip=True) for el in elements if el]
    return "\n\n".join(part for part in parts if part).strip()


def parse_itviec_detail(soup: BeautifulSoup) -> dict[str, Any]:
    """Extract full description and metadata from an ITviec job detail page.

    Args:
        soup: Parsed HTML tree of an ITviec detail page.

    Returns:
        Dictionary with keys ``description``, ``work_model``, ``experience_level``,
        ``date_posted``, and ``skills``.
    """
    sections = soup.select(
        "section.job-content div.paragraph, "
        "div.job-details__paragraph, "
        "div[class*='job-description'], "
        "div.imy-5"
    )
    description = _clean_block_text(sections)
    if not description:
        main_el = soup.select_one("section.job-content, main")
        description = main_el.get_text("\n", strip=True) if main_el else ""

    wm_el = soup.select_one("span[class*='work-mode'], div[class*='working-model']")
    work_model = wm_el.get_text(" ", strip=True) if wm_el else None

    time_el = soup.select_one("time[datetime]")
    date_posted = str(time_el["datetime"])[:10] if time_el and time_el.get("datetime") else None

    skills = [
        tag.get_text(strip=True)
        for tag in soup.select("a.itag, a[data-responsive-tag-list-target='tag']")
        if tag.get_text(strip=True)
    ]
    return {
        "description": description or None,
        "work_model": work_model,
        "experience_level": None,
        "date_posted": date_posted,
        "skills": list(dict.fromkeys(skills)),
    }


def parse_topcv_detail(soup: BeautifulSoup) -> dict[str, Any]:
    """Extract full description and metadata from a TopCV job detail page.

    Args:
        soup: Parsed HTML tree of a TopCV detail page.

    Returns:
        Dictionary containing extracted description and optional metadata.
    """
    sections = soup.select(
        "div.job-description__item--content, "
        "div.job-detail__information-detail--content, "
        "div.content-tab"
    )
    description = _clean_block_text(sections)

    exp_el = soup.select_one(
        "div#job-detail-info-experience div.job-detail__info--section-content-value"
    )
    exp = exp_el.get_text(" ", strip=True) if exp_el else None

    text_lower = description.casefold()
    work_model = None
    if "hybrid" in text_lower:
        work_model = "Hybrid"
    elif "remote" in text_lower or "làm việc từ xa" in text_lower:
        work_model = "Remote"

    return {
        "description": description or None,
        "work_model": work_model,
        "experience_level": exp,
        "date_posted": None,
        "skills": [],
    }


def parse_topdev_detail(soup: BeautifulSoup) -> dict[str, Any]:
    """Extract full description and metadata from a TopDev job detail page.

    Args:
        soup: Parsed HTML tree of a TopDev detail page.

    Returns:
        Dictionary containing extracted description and optional metadata.
    """
    sections = soup.select(
        "div#JobDescription, "
        "div[class*='job-description'], "
        "div.prose, "
        "section[class*='description']"
    )
    description = _clean_block_text(sections)
    if not description:
        article = soup.select_one("article, main")
        description = article.get_text("\n", strip=True) if article else ""

    exp_match = re.search(r"(\d+\+?\s*(?:years?|năm))", description, re.IGNORECASE)
    exp = exp_match.group(1) if exp_match else None

    skills = [
        el.get_text(strip=True)
        for el in soup.select("a[href*='/jobs/search?'], span[class*='skill-tag']")
        if el.get_text(strip=True)
    ]
    return {
        "description": description or None,
        "work_model": None,
        "experience_level": exp,
        "date_posted": None,
        "skills": list(dict.fromkeys(skills)),
    }


DETAIL_PARSERS: dict[str, Callable[[BeautifulSoup], dict[str, Any]]] = {
    "itviec": parse_itviec_detail,
    "topcv": parse_topcv_detail,
    "topdev": parse_topdev_detail,
}


class DetailCache:
    """Append-only JSONL resume cache keyed by ``job_url``."""

    def __init__(self, cache_path: Path) -> None:
        """Load any prior cache entries from disk.

        Args:
            cache_path: File path used to persist fetched detail records.
        """
        self.path = cache_path
        self._entries: dict[str, dict[str, Any]] = {}
        for row in read_jsonl(cache_path):
            url = row.get("job_url")
            if url:
                self._entries[str(url)] = row

    def get(self, job_url: str) -> dict[str, Any] | None:
        """Retrieve a cached entry for ``job_url`` if previously succeeded.

        Args:
            job_url: Canonical URL of the job posting.

        Returns:
            Cached dictionary when ``status == "ok"``, otherwise ``None``.
        """
        entry = self._entries.get(job_url)
        if entry and entry.get("status") == "ok":
            return entry
        return None

    def put(self, job_url: str, status: str, payload: dict[str, Any]) -> None:
        """Persist a single fetch result immediately for crash/network resume.

        Args:
            job_url: Canonical URL of the job posting.
            status: Fetch status (``"ok"``, ``"blocked"``, or ``"error"``).
            payload: Extracted detail fields or error message.

        Returns:
            None.
        """
        record = {
            "job_url": job_url,
            "status": status,
            "fetched_at": utc_now_iso(),
            **payload,
        }
        self._entries[job_url] = record
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def _merge_detail(listing: dict[str, Any], detail: dict[str, Any]) -> dict[str, Any]:
    """Merge detail-page fields into a listing record without losing existing data.

    Args:
        listing: Phase 1 listing dictionary.
        detail: Extracted detail fields from Phase 2.

    Returns:
        New enriched dictionary.
    """
    merged = dict(listing)
    if detail.get("description"):
        merged["description"] = detail["description"]
        merged["description_truncated"] = False
    for key in ("work_model", "experience_level", "date_posted"):
        if detail.get(key) and not merged.get(key):
            merged[key] = detail[key]
    if detail.get("skills"):
        existing = list(merged.get("skills") or [])
        merged["skills"] = list(dict.fromkeys([*existing, *detail["skills"]]))
    return merged


def _fetch_one_url(
    site: str,
    url: str,
    fetcher: Callable[[str], tuple[int, str]],
    cache: DetailCache,
    issues_path: Path | None,
) -> tuple[str, dict[str, Any] | None]:
    """Fetch, validate, parse, and cache a single job detail URL.

    Args:
        site: Board identifier in ``DETAIL_PARSERS``.
        url: Target detail URL.
        fetcher: Page loader returning ``(status_code, html_text)``.
        cache: Persistent URL cache instance.
        issues_path: Optional markdown log path for anti-bot blocks.

    Returns:
        Tuple of ``(outcome, detail_dict_or_none)`` where outcome is one of
        ``"ok"``, ``"blocked"``, or ``"error"``.
    """
    try:
        status_code, html_text = fetcher(url)
    except Exception as exc:  # noqa: BLE001 - record failure and keep batch alive
        cache.put(url, "error", {"error": f"{type(exc).__name__}: {exc}"})
        return "error", None

    block_reason = detect_anti_bot_block(html_text, status_code)
    if block_reason:
        cache.put(url, "blocked", {"error": block_reason})
        if issues_path:
            log_source_issue(
                issues_path,
                source_id=site,
                status="blocked",
                detail=f"Detail fetch halted: {block_reason}",
                endpoint=url,
            )
        return "blocked", None

    detail = DETAIL_PARSERS[site](BeautifulSoup(html_text, "html.parser"))
    if detail.get("description"):
        cache.put(url, "ok", detail)
        return "ok", detail
    cache.put(url, "error", {"error": "empty description after parse"})
    return "error", None


def _write_atomic_jsonl(output_path: Path, rows: list[dict[str, Any]]) -> None:
    """Write rows to ``output_path`` atomically using a ``.part`` staging file.

    Args:
        output_path: Destination JSONL path.
        rows: Records to serialize.

    Returns:
        None.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    part = output_path.with_name(output_path.name + ".part")
    with part.open("w", encoding="utf-8") as fh:
        for record in rows:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    part.replace(output_path)


def enrich_listings(
    site: str,
    input_path: Path,
    output_path: Path,
    fetcher: Callable[[str], tuple[int, str]],
    options: DetailFetchOptions,
) -> DetailFetchSummary:
    """Enrich listing JSONL with full detail pages using a persistent resume cache.

    Never overwrites ``input_path``; writes enriched rows atomically to
    ``output_path``. Stops immediately on anti-bot/CAPTCHA detection.

    Args:
        site: One of ``"itviec"``, ``"topcv"``, or ``"topdev"``.
        input_path: Immutable Phase 1 listing JSONL path.
        output_path: Separate destination JSONL path for enriched records.
        fetcher: Callable taking ``job_url`` and returning ``(status_code, html)``.
        options: ``DetailFetchOptions`` specifying cache path, delays, and limits.

    Returns:
        ``DetailFetchSummary`` with success, cache-hit, failure, and block counts.

    Raises:
        ValueError: If ``site`` is not in ``SUPPORTED_SITES``.
    """
    if site not in DETAIL_PARSERS:
        raise ValueError(f"Unsupported site '{site}'. Expected one of {SUPPORTED_SITES}.")

    listings = read_jsonl(input_path)
    cache = DetailCache(options.cache_path)
    active_run_id = options.run_id or make_run_id()
    counts = {"cached": 0, "full": 0, "ok": 0, "failed": 0}
    blocked = False
    enriched_rows: list[dict[str, Any]] = []

    for row in listings:
        url = str(row.get("job_url") or "")
        if not url or (row.get("description") and not row.get("description_truncated")):
            if url:
                counts["full"] += 1
            enriched_rows.append(stamp_record(row, run_id=active_run_id))
            continue

        cached = cache.get(url)
        if cached is not None:
            counts["cached"] += 1
            enriched_rows.append(stamp_record(_merge_detail(row, cached), run_id=active_run_id))
            continue

        if blocked or (options.limit and counts["ok"] >= options.limit):
            enriched_rows.append(stamp_record(row, run_id=active_run_id))
            continue

        if options.delay_range[1] > 0:
            time.sleep(random.uniform(*options.delay_range))

        outcome, detail = _fetch_one_url(site, url, fetcher, cache, options.issues_path)
        if outcome == "ok" and detail:
            counts["ok"] += 1
            enriched_rows.append(stamp_record(_merge_detail(row, detail), run_id=active_run_id))
        else:
            counts["failed"] += 1
            blocked = blocked or (outcome == "blocked")
            enriched_rows.append(stamp_record(row, run_id=active_run_id))

    _write_atomic_jsonl(output_path, enriched_rows)
    return DetailFetchSummary(
        site=site,
        total_input=len(listings),
        skipped_cached=counts["cached"],
        skipped_already_full=counts["full"],
        fetched_ok=counts["ok"],
        failed=counts["failed"],
        blocked=blocked,
        output_path=output_path,
    )


def _playwright_fetcher(headless: bool) -> Callable[[str], tuple[int, str]]:
    """Build a Playwright page fetcher for JS-rendered Vietnamese job boards.

    Args:
        headless: Whether to launch Chrome headless.

    Returns:
        Callable accepting a URL and returning ``(status_code, html_content)``.
    """
    from crawlers.browser import browser

    def _fetch(url: str) -> tuple[int, str]:
        with browser(headless=headless) as ctx:
            page = ctx.new_page()
            resp = page.goto(url, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(2000)
            return (resp.status if resp else 200), page.content()

    return _fetch


def main() -> None:
    """CLI entrypoint to enrich Phase 1 VN listing files with full descriptions.

    Returns:
        None.
    """
    parser = argparse.ArgumentParser(description="Fetch full job descriptions for VN job boards")
    parser.add_argument("--site", required=True, choices=SUPPORTED_SITES)
    parser.add_argument("--input", required=True, type=Path, help="Phase 1 listing JSONL path")
    parser.add_argument("--output", required=True, type=Path, help="Separate enriched JSONL path")
    parser.add_argument(
        "--cache",
        type=Path,
        default=Path("outputs/audit_logs/detail_cache.jsonl"),
        help="Persistent resume cache JSONL path",
    )
    parser.add_argument("--limit", type=int, default=0, help="Max new URLs to fetch (0 = all)")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--run-id", default="")
    args = parser.parse_args()

    options = DetailFetchOptions(
        cache_path=args.cache,
        limit=args.limit,
        run_id=args.run_id or None,
        issues_path=Path("outputs/audit_logs/source_issues.md"),
    )
    summary = enrich_listings(
        site=args.site,
        input_path=args.input,
        output_path=args.output,
        fetcher=_playwright_fetcher(args.headless),
        options=options,
    )
    print(
        f"[{summary.site}] total={summary.total_input} ok={summary.fetched_ok} "
        f"cached={summary.skipped_cached} failed={summary.failed} blocked={summary.blocked} "
        f"-> {summary.output_path}"
    )


if __name__ == "__main__":
    main()
