"""Multi-market keyless IT job crawler via The Muse Public Jobs API.

Covers US primarily along with GB, DE, AU, SG, and IN postings, providing clean
experience levels (Entry/Mid/Senior/Management) and full HTML descriptions.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from crawlers import sources
from crawlers.places import countries_in

THEMUSE_URL = "https://www.themuse.com/api/public/jobs"
IT_CATEGORIES: tuple[str, ...] = (
    "Software Engineer",
    "Data and Analytics",
    "Data Science",
    "IT",
    "Computer and IT",
)
MAX_PAGES = 25


def themuse_targets(selection: list[str] | None) -> tuple[list[str], dict[str, str]]:
    """Accept any country selection or worldwide fetch for The Muse.

    Args:
        selection: List of ISO-2 country codes, or ``None`` for all markets.

    Returns:
        Tuple of ``(targets, skipped_reasons)``.
    """
    return ([None] if selection is None else selection), {}


def _parse_job(item: dict[str, Any], target: str | None) -> dict[str, Any] | None:
    """Convert a single Muse job dictionary into a unified raw record.

    Args:
        item: Raw job dictionary from The Muse ``results``.
        target: Optional ISO-2 country code filter.

    Returns:
        Unified raw job dictionary or ``None`` if country does not match.
    """
    loc_names = [loc.get("name") for loc in item.get("locations") or [] if loc.get("name")]
    location_text = "; ".join(loc_names)
    found = countries_in(location_text)
    if target and target not in found:
        return None
    country = target or (next(iter(found)) if len(found) == 1 else None)
    levels = [lv.get("name") for lv in item.get("levels") or [] if lv.get("name")]
    refs = item.get("refs") or {}
    return sources.make_row(
        "us_themuse",
        refs.get("landing_page"),
        item.get("name"),
        (item.get("company") or {}).get("name"),
        location_text,
        country,
        work_model=sources.work_model(location_text),
        experience_level=", ".join(levels) or None,
        date_posted=item.get("publication_date"),
        description=sources.clean_html(item.get("contents") or ""),
        sector_tag="private_market",
    )


def themuse_fetch(
    target: str | None,
    keywords: list[str],
    limit: int,
) -> Iterator[dict[str, Any]]:
    """Yield IT job postings from The Muse Public Jobs API.

    Args:
        target: Optional ISO-2 country filter.
        keywords: Optional keyword filters.
        limit: Maximum records to yield (``0`` = unlimited).

    Yields:
        Unified raw job posting dictionaries.
    """
    yielded = 0
    for category in IT_CATEGORIES:
        for page in range(1, MAX_PAGES + 1):
            payload = sources.request_json(
                "GET", THEMUSE_URL, params={"category": category, "page": page}
            )
            results = payload.get("results") or []
            if not results:
                break
            for item in results:
                title = str(item.get("name") or "")
                if keywords and not sources.keyword_match(keywords, title):
                    continue
                row = _parse_job(item, target)
                if not row:
                    continue
                yield row
                yielded += 1
                if limit and yielded >= limit:
                    return
            page_count = int(payload.get("page_count") or 0)
            if page_count and page >= page_count:
                break
