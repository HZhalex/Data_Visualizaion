"""Vietnam (VN) & Singapore (SG) IT job crawler via Glints public GraphQL endpoint."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from crawlers import sources

GLINTS_GRAPHQL_URL = "https://glints.com/api/v2-alc/graphql"
SUPPORTED_COUNTRIES: tuple[str, ...] = ("VN", "SG")
PAGE_SIZE = 30

_SEARCH_QUERY = """
query searchJobs($data: JobSearchConditionInput!) {
  searchJobs(data: $data) {
    jobsInPage {
      id
      title
      workArrangementOption
      type
      createdAt
      minYearsOfExperience
      maxYearsOfExperience
      company { name }
      city { name }
      country { code name }
      skills { skill { name } }
      descriptionJsonString
    }
    hasMore
  }
}
"""


def glints_targets(selection: list[str] | None) -> tuple[list[str], dict[str, str]]:
    """Filter selection to Glints-supported benchmark markets (VN and SG).

    Args:
        selection: List of ISO-2 country codes, or ``None`` for all markets.

    Returns:
        Tuple of ``(targets, skipped_reasons)``.
    """
    if selection is None:
        return list(SUPPORTED_COUNTRIES), {}
    targets = [code for code in selection if code in SUPPORTED_COUNTRIES]
    skipped = {
        code: "Glints chỉ bật cho VN và SG" for code in selection if code not in SUPPORTED_COUNTRIES
    }
    return targets, skipped


def _format_experience(min_yrs: int | None, max_yrs: int | None) -> str | None:
    """Format Glints min/max years of experience into a concise string.

    Args:
        min_yrs: Minimum years of experience or ``None``.
        max_yrs: Maximum years of experience or ``None``.

    Returns:
        Human-readable experience range or ``None``.
    """
    if min_yrs is None and max_yrs is None:
        return None
    if max_yrs:
        return f"{min_yrs or 0}-{max_yrs} years"
    return f"{min_yrs}+ years"


def _parse_job(item: dict[str, Any], target: str) -> dict[str, Any]:
    """Convert one Glints GraphQL job node into a unified raw job record.

    Args:
        item: Raw node from ``searchJobs.jobsInPage``.
        target: Target ISO-2 country code (``"VN"`` or ``"SG"``).

    Returns:
        Unified raw job dictionary.
    """
    job_id = str(item.get("id") or "")
    country_prefix = target.lower()
    url = f"https://glints.com/{country_prefix}/opportunities/jobs/{job_id}" if job_id else ""
    city_name = (item.get("city") or {}).get("name") or ""
    country_name = (item.get("country") or {}).get("name") or target
    location = ", ".join(part for part in (city_name, country_name) if part)
    skills = [
        (s.get("skill") or {}).get("name")
        for s in item.get("skills") or []
        if (s.get("skill") or {}).get("name")
    ]
    desc = sources.clean_html(item.get("descriptionJsonString") or item.get("description") or "")
    return sources.make_row(
        "glints",
        url,
        item.get("title"),
        (item.get("company") or {}).get("name"),
        location,
        target,
        work_model=sources.work_model(item.get("workArrangementOption"), location),
        experience_level=_format_experience(
            item.get("minYearsOfExperience"), item.get("maxYearsOfExperience")
        ),
        employment_type=item.get("type"),
        skills=skills,
        date_posted=item.get("createdAt"),
        description=desc,
        description_truncated=not bool(desc),
        sector_tag="private_market",
    )


def glints_fetch(
    target: str | None,
    keywords: list[str],
    limit: int,
) -> Iterator[dict[str, Any]]:
    """Yield IT postings from Glints for Vietnam or Singapore.

    Args:
        target: Country ISO-2 code (``"VN"`` or ``"SG"``).
        keywords: Optional search keywords.
        limit: Maximum number of records to yield (``0`` = unlimited).

    Yields:
        Unified raw job posting dictionaries.
    """
    country_code = (target or "VN").upper()
    queries = keywords or ["software engineer", "developer", "data", "devops", "qa"]
    cap = sources.share(limit, queries)
    for query in queries:
        page, got = 0, 0
        while not cap or got < cap:
            variables = {
                "data": {
                    "SearchTerm": query,
                    "CountryCode": country_code,
                    "includeExternalJobs": True,
                    "pageSize": PAGE_SIZE,
                    "page": page,
                }
            }
            payload = sources.request_json(
                "POST",
                GLINTS_GRAPHQL_URL,
                json={
                    "operationName": "searchJobs",
                    "variables": variables,
                    "query": _SEARCH_QUERY,
                },
            )
            block = (payload.get("data") or {}).get("searchJobs") or {}
            items = block.get("jobsInPage") or []
            if not items:
                break
            for item in items[: cap - got if cap else None]:
                title = str(item.get("title") or "")
                if not keywords and not sources.IT_TITLE.search(title):
                    continue
                yield _parse_job(item, country_code)
                got += 1
            if not block.get("hasMore"):
                break
            page += 1
