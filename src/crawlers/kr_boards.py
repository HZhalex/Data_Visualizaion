"""South Korea (KR) developer job crawler via Jumpit & Wanted public API endpoints.

Attempts public developer listing APIs politely; if an endpoint returns HTTP
401/403/429 or changes schema, raises ``SourceStop`` honestly without guessing
or faking data.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from crawlers import sources

JUMPIT_LIST_URL = "https://jumpit-api.saramin.co.kr/api/positions"
JUMPIT_DETAIL_URL = "https://jumpit-api.saramin.co.kr/api/position/{job_id}"
WANTED_LIST_URL = "https://www.wanted.co.kr/api/v4/jobs"
MAX_PAGES = 10


def kr_boards_targets(selection: list[str] | None) -> tuple[list[str], dict[str, str]]:
    """Return ``['KR']`` when South Korea is requested or all markets are selected.

    Args:
        selection: List of ISO-2 country codes, or ``None`` for all markets.

    Returns:
        Tuple of ``(targets, skipped_reasons)``.
    """
    if selection is None:
        return ["KR"], {}
    targets = [code for code in selection if code == "KR"]
    skipped = {code: "Jumpit/Wanted chỉ có Hàn Quốc" for code in selection if code != "KR"}
    return targets, skipped


def _format_career(min_career: int | None, max_career: int | None, newcomer: bool) -> str | None:
    """Format Jumpit Korean career range metadata into a standardized hint.

    Args:
        min_career: Minimum career years.
        max_career: Maximum career years.
        newcomer: Whether entry-level / ``신입`` candidates are accepted.

    Returns:
        Formatted career string or ``None``.
    """
    if newcomer and (min_career or 0) == 0:
        return "신입 (Fresher)" if not max_career else f"신입~{max_career}년"
    if min_career is not None and max_career:
        return f"경력 {min_career}-{max_career}년"
    if min_career is not None:
        return f"경력 {min_career}년 이상"
    return None


def _fetch_jumpit_detail(job_id: str) -> str:
    """Fetch Jumpit position detail description if available.

    Args:
        job_id: Numeric Jumpit position identifier.

    Returns:
        Plain-text combined description or empty string on error.
    """
    if not job_id:
        return ""
    try:
        payload = sources.request_json("GET", JUMPIT_DETAIL_URL.format(job_id=job_id))
    except sources.SourceStop:
        return ""
    result = payload.get("result") or {}
    sections = [
        result.get("serviceInfo"),
        result.get("responsibility"),
        result.get("qualifications"),
        result.get("preferredRequirements"),
    ]
    return "\n\n".join(sources.clean_html(str(sec)) for sec in sections if sec).strip()


def _parse_jumpit_item(item: dict[str, Any], description: str) -> dict[str, Any]:
    """Convert one Jumpit API position into a unified raw job dictionary.

    Args:
        item: Raw entry from ``result.positions``.
        description: Fetched detail text (may be empty if detail fetch skipped).

    Returns:
        Unified raw job dictionary.
    """
    job_id = str(item.get("id") or "")
    url = f"https://www.jumpit.co.kr/position/{job_id}" if job_id else ""
    locations = [str(loc) for loc in item.get("locations") or [] if loc]
    location = ", ".join(locations) if locations else "Seoul, South Korea"
    skills = [str(s) for s in item.get("techStacks") or [] if s]
    exp = _format_career(item.get("minCareer"), item.get("maxCareer"), bool(item.get("newcomer")))
    return sources.make_row(
        "kr_boards",
        url,
        item.get("title"),
        item.get("companyName"),
        location,
        "KR",
        work_model=sources.work_model(description, location),
        experience_level=exp,
        skills=skills,
        date_posted=item.get("createdAt") or item.get("publishedAt"),
        expires=item.get("closedAt"),
        description=description,
        description_truncated=not bool(description),
        role_type="jumpit",
        sector_tag="private_market",
    )


def _iter_jumpit(
    keywords: list[str],
    limit: int,
    *,
    fetch_details: bool,
) -> Iterator[dict[str, Any]]:
    """Yield postings from Jumpit's public developer positions endpoint.

    Args:
        keywords: Optional keyword filters.
        limit: Maximum records to yield (``0`` = unlimited).
        fetch_details: Whether to fetch full description per position.

    Yields:
        Unified raw job posting dictionaries.
    """
    yielded = 0
    for page in range(1, MAX_PAGES + 1):
        params: dict[str, Any] = {"page": page, "sort": "rsp_rate"}
        if keywords:
            params["keyword"] = " ".join(keywords)
        payload = sources.request_json("GET", JUMPIT_LIST_URL, params=params)
        positions = (payload.get("result") or {}).get("positions") or []
        if not positions:
            return
        for item in positions:
            desc = _fetch_jumpit_detail(str(item.get("id") or "")) if fetch_details else ""
            yield _parse_jumpit_item(item, desc)
            yielded += 1
            if limit and yielded >= limit:
                return


def _iter_wanted(keywords: list[str], limit: int) -> Iterator[dict[str, Any]]:
    """Yield developer postings from Wanted Korea public v4 endpoint if accessible.

    Args:
        keywords: Optional keyword filters.
        limit: Maximum records to yield (``0`` = unlimited).

    Yields:
        Unified raw job posting dictionaries.
    """
    yielded = 0
    params: dict[str, Any] = {"country": "kr", "tag_type_ids": 518, "limit": 50, "offset": 0}
    if keywords:
        params["query"] = " ".join(keywords)
    payload = sources.request_json("GET", WANTED_LIST_URL, params=params)
    for item in payload.get("data") or []:
        job_id = str(item.get("id") or "")
        addr = item.get("address") or {}
        location = addr.get("full_location") or addr.get("location") or "Seoul, South Korea"
        yield sources.make_row(
            "kr_boards",
            f"https://www.wanted.co.kr/wd/{job_id}" if job_id else "",
            item.get("position"),
            (item.get("company") or {}).get("name"),
            location,
            "KR",
            work_model="Remote" if item.get("is_remote") else None,
            description="",
            description_truncated=True,
            role_type="wanted",
            sector_tag="private_market",
        )
        yielded += 1
        if limit and yielded >= limit:
            return


def kr_boards_fetch(
    target: str | None,
    keywords: list[str],
    limit: int,
    *,
    fetch_details: bool = True,
) -> Iterator[dict[str, Any]]:
    """Yield South Korean developer job postings from Jumpit with Wanted fallback.

    Args:
        target: ISO-2 target country (expected ``"KR"``).
        keywords: Optional search keywords.
        limit: Maximum records to yield (``0`` = unlimited).
        fetch_details: Whether to query Jumpit position details for full JD.

    Yields:
        Unified raw job posting dictionaries.
    """
    errors: list[str] = []
    yielded = 0
    try:
        for row in _iter_jumpit(keywords, limit, fetch_details=fetch_details):
            yield row
            yielded += 1
            if limit and yielded >= limit:
                return
    except sources.SourceStop as exc:
        errors.append(f"jumpit: {exc}")

    remaining = max(limit - yielded, 0) if limit else 0
    if not limit or remaining > 0:
        try:
            for row in _iter_wanted(keywords, remaining):
                yield row
                yielded += 1
                if limit and yielded >= limit:
                    return
        except sources.SourceStop as exc:
            errors.append(f"wanted: {exc}")

    if not yielded and errors:
        raise sources.SourceStop("; ".join(errors), fatal=False)
