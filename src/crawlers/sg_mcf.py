"""Singapore (SG) IT job crawler via MyCareersFuture public JSON API."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from crawlers import sources

MCF_URL = "https://api.mycareersfuture.gov.sg/v2/jobs"
IT_CATEGORY = "Information Technology"
PAGE_SIZE = 50


def sg_mcf_targets(selection: list[str] | None) -> tuple[list[str], dict[str, str]]:
    """Return ``['SG']`` when Singapore is requested or all markets are selected.

    Args:
        selection: List of ISO-2 country codes, or ``None`` for all markets.

    Returns:
        Tuple of ``(targets, skipped_reasons)``.
    """
    if selection is None:
        return ["SG"], {}
    targets = [code for code in selection if code == "SG"]
    skipped = {code: "MyCareersFuture chỉ có Singapore" for code in selection if code != "SG"}
    return targets, skipped


def _parse_job(item: dict[str, Any]) -> dict[str, Any]:
    """Convert one MyCareersFuture JSON item into a unified raw job record.

    Args:
        item: Raw job dictionary from MyCareersFuture ``results``.

    Returns:
        Unified raw job dictionary.
    """
    uuid = str(item.get("uuid") or "")
    url = item.get("metadata", {}).get("jobDetailsUrl") or (
        f"https://www.mycareersfuture.gov.sg/job/{uuid}" if uuid else ""
    )
    address = item.get("address") or {}
    districts = [d.get("location") for d in address.get("districts") or [] if d.get("location")]
    location = ", ".join(districts) if districts else "Singapore"
    skills = [s.get("skill") for s in item.get("skills") or [] if s.get("skill")]
    levels = [lv.get("position") for lv in item.get("positionLevels") or [] if lv.get("position")]
    emp_types = [
        et.get("employmentType")
        for et in item.get("employmentTypes") or []
        if et.get("employmentType")
    ]
    meta = item.get("metadata") or {}
    desc = sources.clean_html(item.get("description") or "")
    return sources.make_row(
        "sg_mcf",
        url,
        item.get("title"),
        (item.get("postedCompany") or {}).get("name"),
        location,
        "SG",
        work_model=sources.work_model(item.get("flexibleWorkArrangements"), desc),
        experience_level=", ".join(levels) or None,
        employment_type=", ".join(emp_types) or None,
        skills=skills,
        date_posted=meta.get("originalPostingDate") or meta.get("newPostingDate"),
        expires=meta.get("expiryDate"),
        description=desc,
        sector_tag="private_market",
    )


def sg_mcf_fetch(
    target: str | None,
    keywords: list[str],
    limit: int,
) -> Iterator[dict[str, Any]]:
    """Yield IT job postings from MyCareersFuture Singapore.

    Args:
        target: ISO-2 target country (expected ``"SG"``).
        keywords: Optional list of search keywords.
        limit: Maximum number of records to yield (``0`` = unlimited).

    Yields:
        Unified raw job posting dictionaries.
    """
    queries = keywords or [""]
    cap = sources.share(limit, queries)
    for query in queries:
        page, got = 0, 0
        while not cap or got < cap:
            params: dict[str, Any] = {
                "limit": PAGE_SIZE,
                "page": page,
                "categories": IT_CATEGORY,
            }
            if query:
                params["search"] = query
            payload = sources.request_json("GET", MCF_URL, params=params)
            items = payload.get("results") or []
            if not items:
                break
            for item in items[: cap - got if cap else None]:
                yield _parse_job(item)
                got += 1
            if len(items) < PAGE_SIZE:
                break
            page += 1
