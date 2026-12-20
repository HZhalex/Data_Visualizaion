"""Japan (JP) tech job crawler for JapanDev and TokyoDev via JSON-LD / HTML.

Both boards primarily list international / English-friendly engineering roles in
Japan. Every emitted record carries ``sector_tag="english_expats_tech"`` so the
selection bias is preserved transparently through staging, auditing, and charts.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from crawlers import sources

JAPANDEV_URL = "https://japan-dev.com/jobs"
TOKYODEV_URL = "https://www.tokyodev.com/jobs"


def jp_boards_targets(selection: list[str] | None) -> tuple[list[str], dict[str, str]]:
    """Return ``['JP']`` when Japan is requested or all markets are selected.

    Args:
        selection: List of ISO-2 country codes, or ``None`` for all markets.

    Returns:
        Tuple of ``(targets, skipped_reasons)``.
    """
    if selection is None:
        return ["JP"], {}
    targets = [code for code in selection if code == "JP"]
    skipped = {code: "JapanDev/TokyoDev chỉ có Nhật Bản" for code in selection if code != "JP"}
    return targets, skipped


def _iter_jsonld_postings(soup: BeautifulSoup) -> Iterator[dict[str, Any]]:
    """Extract schema.org ``JobPosting`` JSON-LD objects embedded in a page.

    Args:
        soup: Parsed HTML document.

    Yields:
        Raw ``JobPosting`` dictionaries.
    """
    for script in soup.select("script[type='application/ld+json']"):
        raw = script.string or script.get_text()
        if not raw or not raw.strip():
            continue
        try:
            parsed = json.loads(raw)
        except ValueError:
            continue
        items = parsed if isinstance(parsed, list) else parsed.get("@graph", [parsed])
        for entry in items:
            if isinstance(entry, dict) and entry.get("@type") == "JobPosting":
                yield entry


def _jsonld_location(posting: dict[str, Any]) -> str:
    """Format ``jobLocation`` from a schema.org ``JobPosting`` object.

    Args:
        posting: JSON-LD ``JobPosting`` dictionary.

    Returns:
        Readable location string (defaults to ``"Tokyo, Japan"``).
    """
    loc = posting.get("jobLocation")
    if isinstance(loc, list) and loc:
        loc = loc[0]
    if isinstance(loc, dict):
        addr = loc.get("address") or {}
        if isinstance(addr, dict):
            parts = [addr.get("addressLocality"), addr.get("addressRegion"), "Japan"]
            joined = ", ".join(str(p) for p in parts if p)
            if joined:
                return joined
    return "Japan"


def parse_jsonld_jobs(html_text: str, *, base_url: str, board_name: str) -> list[dict[str, Any]]:
    """Parse ``JobPosting`` JSON-LD entries from JapanDev or TokyoDev HTML.

    Args:
        html_text: Raw HTML response body.
        base_url: Canonical base URL for relative link resolution.
        board_name: Human-readable board identifier stored in metadata.

    Returns:
        List of unified raw job dictionaries tagged ``english_expats_tech``.
    """
    soup = BeautifulSoup(html_text, "html.parser")
    rows: list[dict[str, Any]] = []
    for posting in _iter_jsonld_postings(soup):
        org = posting.get("hiringOrganization") or {}
        company = org.get("name") if isinstance(org, dict) else str(org or "")
        url = urljoin(base_url, str(posting.get("url") or ""))
        location = _jsonld_location(posting)
        wm = (
            "Remote"
            if str(posting.get("jobLocationType") or "").upper() == "TELECOMMUTE"
            else sources.work_model(location, posting.get("description"))
        )
        rows.append(
            sources.make_row(
                "jp_boards",
                url,
                posting.get("title"),
                company or None,
                location,
                "JP",
                work_model=wm,
                employment_type=posting.get("employmentType"),
                date_posted=posting.get("datePosted"),
                expires=posting.get("validThrough"),
                description=sources.clean_html(posting.get("description") or ""),
                role_type=board_name,
                sector_tag="english_expats_tech",
            )
        )
    return rows


def parse_tokyodev_html_cards(html_text: str) -> list[dict[str, Any]]:
    """Fallback HTML parser for TokyoDev job listing cards when JSON-LD is absent.

    Args:
        html_text: Raw HTML body of ``https://www.tokyodev.com/jobs``.

    Returns:
        List of unified raw job dictionaries.
    """
    soup = BeautifulSoup(html_text, "html.parser")
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for link in soup.select("a[href*='/companies/'][href*='/jobs/']"):
        url = urljoin(TOKYODEV_URL, str(link.get("href") or "")).split("?")[0]
        title = link.get_text(" ", strip=True)
        if not url or not title or url in seen:
            continue
        seen.add(url)
        card = link.find_parent(["li", "article", "div"])
        card_text = card.get_text(" ", strip=True) if card else ""
        tags = [t.get_text(strip=True) for t in (card.select("a.tag, span.tag") if card else [])]
        rows.append(
            sources.make_row(
                "jp_boards",
                url,
                title,
                None,
                "Tokyo, Japan",
                "JP",
                work_model=sources.work_model(card_text),
                skills=tags,
                description="",
                description_truncated=True,
                role_type="tokyodev",
                sector_tag="english_expats_tech",
            )
        )
    return rows


def jp_boards_fetch(
    target: str | None,
    keywords: list[str],
    limit: int,
) -> Iterator[dict[str, Any]]:
    """Yield IT postings in Japan from JapanDev and TokyoDev.

    Args:
        target: ISO-2 target country (expected ``"JP"``).
        keywords: Optional search keyword filters.
        limit: Maximum records to yield (``0`` = unlimited).

    Yields:
        Unified raw job posting dictionaries.
    """
    yielded = 0
    sources_to_read = (("japandev", JAPANDEV_URL), ("tokyodev", TOKYODEV_URL))
    errors: list[str] = []
    for board_name, url in sources_to_read:
        try:
            html_text = sources.request_text("GET", url)
        except sources.SourceStop as exc:
            errors.append(f"{board_name}: {exc}")
            continue
        rows = parse_jsonld_jobs(html_text, base_url=url, board_name=board_name)
        if not rows and board_name == "tokyodev":
            rows = parse_tokyodev_html_cards(html_text)
        for row in rows:
            title = str(row.get("title") or "")
            if keywords and not sources.keyword_match(keywords, title):
                continue
            yield row
            yielded += 1
            if limit and yielded >= limit:
                return
    if not yielded and errors:
        raise sources.SourceStop("; ".join(errors), fatal=False)
