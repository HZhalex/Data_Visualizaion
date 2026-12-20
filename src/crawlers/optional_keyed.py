"""Optional free-key official job APIs: Reed.co.uk (GB) and USAJOBS (US public sector).

Both sources stay inactive unless API keys are configured in ``data/.env.local``
(see ``.env.example``). USAJOBS records are explicitly tagged
``sector_tag="public_sector"`` so downstream analyses keep federal IT roles
separate from private-sector US tech demand.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from crawlers import sources

REED_SEARCH_URL = "https://www.reed.co.uk/api/1.0/search"
REED_DETAIL_URL = "https://www.reed.co.uk/api/1.0/jobs/{job_id}"
USAJOBS_SEARCH_URL = "https://data.usajobs.gov/api/search"


def gb_reed_targets(selection: list[str] | None) -> tuple[list[str], dict[str | None, str]]:
    """Return ``['GB']`` when ``REED_API_KEY`` is configured and UK is requested.

    Args:
        selection: List of ISO-2 country codes, or ``None`` for all markets.

    Returns:
        Tuple of ``(targets, skipped_reasons)``.
    """
    if not sources.get_key("REED_API_KEY"):
        return [], {None: "chưa có REED_API_KEY"}
    if selection is None:
        return ["GB"], {}
    targets = [code for code in selection if code == "GB"]
    skipped: dict[str | None, str] = {
        code: "Reed chỉ có Anh (GB)" for code in selection if code != "GB"
    }
    return targets, skipped


def gb_reed_fetch(
    target: str | None,
    keywords: list[str],
    limit: int,
    *,
    fetch_details: bool = True,
) -> Iterator[dict[str, Any]]:
    """Yield IT postings in the UK from Reed.co.uk Official REST API.

    Args:
        target: ISO-2 target country (expected ``"GB"``).
        keywords: Optional search keywords.
        limit: Maximum records to yield (``0`` = unlimited).
        fetch_details: Whether to fetch full job descriptions via ``/jobs/{id}``.

    Yields:
        Unified raw job posting dictionaries.
    """
    api_key = sources.get_key("REED_API_KEY")
    auth = (api_key, "")
    queries = keywords or ["software engineer", "data engineer", "devops", "qa engineer"]
    cap = sources.share(limit, queries)
    for query in queries:
        got, skip = 0, 0
        while not cap or got < cap:
            params = {"keywords": query, "resultsToTake": 100, "resultsToSkip": skip}
            payload = sources.request_json("GET", REED_SEARCH_URL, params=params, auth=auth)
            items = payload.get("results") or []
            if not items:
                break
            for item in items[: cap - got if cap else None]:
                job_id = item.get("jobId")
                desc = sources.clean_html(item.get("jobDescription") or "")
                truncated = True
                if fetch_details and job_id:
                    try:
                        detail = sources.request_json(
                            "GET", REED_DETAIL_URL.format(job_id=job_id), auth=auth
                        )
                        if detail.get("jobDescription"):
                            desc = sources.clean_html(detail["jobDescription"])
                            truncated = False
                    except sources.SourceStop:
                        pass
                yield sources.make_row(
                    "gb_reed",
                    item.get("jobUrl"),
                    item.get("jobTitle"),
                    item.get("employerName"),
                    item.get("locationName"),
                    "GB",
                    work_model=sources.work_model(item.get("locationName"), desc),
                    date_posted=item.get("date"),
                    expires=item.get("expirationDate"),
                    description=desc,
                    description_truncated=truncated,
                    sector_tag="private_market",
                )
                got += 1
            if len(items) < 100:
                break
            skip += 100


def us_usajobs_targets(selection: list[str] | None) -> tuple[list[str], dict[str | None, str]]:
    """Return ``['US']`` when USAJOBS credentials are set and US is requested.

    Args:
        selection: List of ISO-2 country codes, or ``None`` for all markets.

    Returns:
        Tuple of ``(targets, skipped_reasons)``.
    """
    if not (sources.get_key("USAJOBS_API_KEY") and sources.get_key("USAJOBS_USER_AGENT")):
        return [], {None: "chưa có USAJOBS_API_KEY / USAJOBS_USER_AGENT"}
    if selection is None:
        return ["US"], {}
    targets = [code for code in selection if code == "US"]
    skipped: dict[str | None, str] = {
        code: "USAJOBS chỉ có Mỹ (khu vực công)" for code in selection if code != "US"
    }
    return targets, skipped


def us_usajobs_fetch(
    target: str | None,
    keywords: list[str],
    limit: int,
) -> Iterator[dict[str, Any]]:
    """Yield US Federal IT Management (series 2210) postings from USAJOBS API.

    Args:
        target: ISO-2 target country (expected ``"US"``).
        keywords: Optional search keywords.
        limit: Maximum records to yield (``0`` = unlimited).

    Yields:
        Unified raw job posting dictionaries tagged ``sector_tag="public_sector"``.
    """
    headers = {
        "User-Agent": sources.get_key("USAJOBS_USER_AGENT"),
        "Authorization-Key": sources.get_key("USAJOBS_API_KEY"),
    }
    page, got = 1, 0
    while not limit or got < limit:
        params: dict[str, Any] = {
            "JobCategoryCode": "2210",
            "ResultsPerPage": 50,
            "Page": page,
        }
        if keywords:
            params["Keyword"] = " ".join(keywords)
        payload = sources.request_json("GET", USAJOBS_SEARCH_URL, params=params, headers=headers)
        items = (payload.get("SearchResult") or {}).get("SearchResultItems") or []
        if not items:
            break
        for entry in items[: limit - got if limit else None]:
            desc_obj = entry.get("MatchedObjectDescriptor") or {}
            details = (desc_obj.get("UserArea") or {}).get("Details") or {}
            body = "\n\n".join(
                str(part)
                for part in (
                    details.get("JobSummary"),
                    " ".join(details.get("MajorDuties") or []),
                    desc_obj.get("QualificationSummary"),
                )
                if part
            )
            wm = (
                "Remote"
                if details.get("RemoteIndicator")
                else ("Hybrid" if details.get("TeleworkEligible") else "On-site")
            )
            yield sources.make_row(
                "us_usajobs",
                desc_obj.get("PositionURI"),
                desc_obj.get("PositionTitle"),
                desc_obj.get("OrganizationName"),
                desc_obj.get("PositionLocationDisplay"),
                "US",
                work_model=wm,
                date_posted=desc_obj.get("PublicationStartDate"),
                expires=desc_obj.get("ApplicationCloseDate"),
                description=sources.clean_html(body),
                sector_tag="public_sector",
            )
            got += 1
        if len(items) < 50:
            break
        page += 1
