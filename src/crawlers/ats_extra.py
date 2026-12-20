"""Keyless public ATS crawlers for SmartRecruiters, Workable, and Recruitee.

Loads curated company board slugs from ``configs/ats_extra_boards.yaml`` and
yields unified raw records with full job descriptions and geographic detection
powered by ``crawlers.places``.
"""

from __future__ import annotations

import functools
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import yaml

from crawlers import sources
from crawlers.places import REGION, countries_in

_BOARDS_CONFIG = Path(__file__).resolve().parents[2] / "configs" / "ats_extra_boards.yaml"

SMARTRECRUITERS_URL = "https://api.smartrecruiters.com/v1/companies/{slug}/postings"
SMARTRECRUITERS_DETAIL_URL = "https://api.smartrecruiters.com/v1/companies/{slug}/postings/{ref_id}"
WORKABLE_URL = "https://apply.workable.com/api/v1/widget/accounts/{slug}?details=true"
RECRUITEE_URL = "https://{slug}.recruitee.com/api/offers/"


@functools.lru_cache(maxsize=1)
def load_extra_boards() -> dict[str, list[str]]:
    """Load SmartRecruiters, Workable, and Recruitee board slugs from YAML.

    Returns:
        Dictionary mapping ATS platform name to list of board slugs.
    """
    if not _BOARDS_CONFIG.exists():
        return {"smartrecruiters": [], "workable": [], "recruitee": []}
    raw = yaml.safe_load(_BOARDS_CONFIG.read_text(encoding="utf-8")) or {}
    return {
        platform: [str(slug).strip() for slug in raw.get(platform, []) if str(slug).strip()]
        for platform in ("smartrecruiters", "workable", "recruitee")
    }


def _matches_query(title: str, keywords: list[str]) -> bool:
    """Check whether a posting title matches user keywords or IT title rules.

    Args:
        title: Job title string.
        keywords: Optional list of user search keywords.

    Returns:
        ``True`` if the posting passes the crawl-time title check.
    """
    if keywords:
        return sources.keyword_match(keywords, title)
    return bool(sources.IT_TITLE.search(title))


def _resolve_country(
    location_text: str, explicit_code: str | None, target: str | None
) -> tuple[bool, str | None]:
    """Resolve country ISO-2 code from location text and optional API country code.

    Args:
        location_text: Free-text location from the ATS payload.
        explicit_code: Optional two-letter ISO code provided by the ATS.
        target: Requested target ISO-2 code or ``None`` for worldwide.

    Returns:
        Tuple ``(keep_row, resolved_country_code)``.
    """
    found = set(countries_in(location_text))
    if explicit_code and len(explicit_code.strip()) == 2:
        found.add(explicit_code.strip().upper())
    if target:
        return target in found, target
    if not found and REGION.search(location_text or ""):
        return True, None
    return True, next(iter(found)) if len(found) == 1 else None


def _fetch_smartrecruiters_description(slug: str, ref_id: str) -> str:
    """Fetch full HTML-cleaned description for one SmartRecruiters posting.

    Args:
        slug: Company identifier slug.
        ref_id: Posting identifier returned in the summary list.

    Returns:
        Combined plain-text sections or empty string on error.
    """
    if not ref_id:
        return ""
    url = SMARTRECRUITERS_DETAIL_URL.format(slug=slug, ref_id=ref_id)
    try:
        detail = sources.request_json("GET", url)
    except sources.SourceStop:
        return ""
    sections = (
        ((detail.get("jobAd") or {}).get("sections") or {}) if isinstance(detail, dict) else {}
    )
    ordered_keys = (
        "companyDescription",
        "jobDescription",
        "qualifications",
        "additionalInformation",
    )
    parts = [
        sources.clean_html((sections.get(key) or {}).get("text") or "")
        for key in ordered_keys
        if isinstance(sections.get(key), dict)
    ]
    return "\n\n".join(part for part in parts if part).strip()


def _parse_smartrecruiters_item(
    slug: str,
    item: dict[str, Any],
    target: str | None,
    *,
    fetch_details: bool = True,
) -> dict[str, Any] | None:
    """Convert one SmartRecruiters posting summary into a unified raw row.

    Args:
        slug: Company identifier slug.
        item: Raw posting dictionary from SmartRecruiters API.
        target: Optional country ISO-2 filter.
        fetch_details: Whether to call the posting detail endpoint for full JD text.

    Returns:
        Unified raw job dictionary or ``None`` when filtered out.
    """
    loc = item.get("location") or {}
    parts = [loc.get("city"), loc.get("region"), loc.get("country")]
    location_text = ", ".join(str(p) for p in parts if p)
    explicit = str(loc.get("country") or "").upper() or None
    keep, country = _resolve_country(location_text, explicit, target)
    if not keep:
        return None
    company = (item.get("company") or {}).get("name") or slug
    ref_id = str(item.get("id") or "")
    url = f"https://jobs.smartrecruiters.com/{slug}/{ref_id}" if ref_id else item.get("ref")
    wm = "Remote" if loc.get("remote") else ("Hybrid" if loc.get("hybrid") else None)
    desc = sources.clean_html(item.get("jobAdDescription") or "")
    if not desc and fetch_details and ref_id:
        desc = _fetch_smartrecruiters_description(slug, ref_id)
    return sources.make_row(
        "smartrecruiters",
        url,
        item.get("name"),
        company,
        location_text,
        country,
        work_model=wm or sources.work_model(location_text),
        experience_level=(item.get("experienceLevel") or {}).get("label"),
        employment_type=(item.get("typeOfEmployment") or {}).get("label"),
        date_posted=item.get("releasedDate"),
        description=desc,
        description_truncated=not bool(desc),
        sector_tag="private_market",
    )


def smartrecruiters_fetch(
    target: str | None,
    keywords: list[str],
    limit: int,
    *,
    fetch_details: bool = True,
) -> Iterator[dict[str, Any]]:
    """Yield IT postings from public SmartRecruiters company boards.

    Args:
        target: Optional two-letter ISO country code filter.
        keywords: Optional keyword filters.
        limit: Maximum rows to yield (``0`` for unlimited).
        fetch_details: Whether to fetch full job description per matched posting.

    Yields:
        Unified raw job posting dictionaries.
    """
    yielded = 0
    for slug in load_extra_boards()["smartrecruiters"]:
        try:
            payload = sources.request_json(
                "GET", SMARTRECRUITERS_URL.format(slug=slug), params={"limit": 100}
            )
        except sources.SourceStop:
            continue
        for item in payload.get("content") or []:
            title = str(item.get("name") or "")
            if not _matches_query(title, keywords):
                continue
            row = _parse_smartrecruiters_item(slug, item, target, fetch_details=fetch_details)
            if not row:
                continue
            yield row
            yielded += 1
            if limit and yielded >= limit:
                return


def workable_fetch(
    target: str | None,
    keywords: list[str],
    limit: int,
) -> Iterator[dict[str, Any]]:
    """Yield IT postings from public Workable widget endpoints.

    Args:
        target: Optional two-letter ISO country code filter.
        keywords: Optional keyword filters.
        limit: Maximum rows to yield (``0`` for unlimited).

    Yields:
        Unified raw job posting dictionaries.
    """
    yielded = 0
    for slug in load_extra_boards()["workable"]:
        try:
            payload = sources.request_json("GET", WORKABLE_URL.format(slug=slug))
        except sources.SourceStop:
            continue
        company_name = payload.get("name") or slug.replace("-", " ").title()
        for job in payload.get("jobs") or []:
            title = str(job.get("title") or "")
            if not _matches_query(title, keywords):
                continue
            loc_parts = [job.get("city"), job.get("state"), job.get("country")]
            location_text = ", ".join(str(p) for p in loc_parts if p)
            keep, country = _resolve_country(location_text, None, target)
            if not keep:
                continue
            wm = sources.work_model(
                job.get("workplace"),
                "remote" if job.get("telecommuting") else "",
                location_text,
            )
            yield sources.make_row(
                "workable",
                job.get("url") or job.get("shortlink"),
                title,
                company_name,
                location_text,
                country,
                work_model=wm,
                employment_type=job.get("employment_type"),
                date_posted=job.get("published_on"),
                description=sources.clean_html(job.get("description") or ""),
                sector_tag="private_market",
            )
            yielded += 1
            if limit and yielded >= limit:
                return


def recruitee_fetch(
    target: str | None,
    keywords: list[str],
    limit: int,
) -> Iterator[dict[str, Any]]:
    """Yield IT postings from public Recruitee careers endpoints.

    Args:
        target: Optional two-letter ISO country code filter.
        keywords: Optional keyword filters.
        limit: Maximum rows to yield (``0`` for unlimited).

    Yields:
        Unified raw job posting dictionaries.
    """
    yielded = 0
    for slug in load_extra_boards()["recruitee"]:
        try:
            payload = sources.request_json("GET", RECRUITEE_URL.format(slug=slug))
        except sources.SourceStop:
            continue
        for offer in payload.get("offers") or []:
            title = str(offer.get("title") or "")
            if not _matches_query(title, keywords):
                continue
            location_text = str(offer.get("location") or offer.get("city") or "")
            explicit = offer.get("country_code")
            keep, country = _resolve_country(location_text, explicit, target)
            if not keep:
                continue
            wm = (
                "Hybrid"
                if offer.get("hybrid")
                else ("Remote" if offer.get("remote") else sources.work_model(location_text))
            )
            desc = "\n\n".join(
                part
                for part in (
                    sources.clean_html(offer.get("description")),
                    sources.clean_html(offer.get("requirements")),
                )
                if part
            )
            yield sources.make_row(
                "recruitee",
                offer.get("careers_url"),
                title,
                offer.get("company_name") or slug.title(),
                location_text,
                country,
                work_model=wm,
                employment_type=offer.get("employment_type_code"),
                date_posted=offer.get("published_at"),
                description=desc,
                skills=list(offer.get("tags") or []),
                sector_tag="private_market",
            )
            yielded += 1
            if limit and yielded >= limit:
                return
