"""Germany (DE) IT job crawler via Bundesagentur für Arbeit public Jobsuche REST API.

Uses the public ``X-API-Key: jobboerse-jobsuche`` header on ``pc/v6/jobs`` with
``berufsfeld=Informatik``, and enriches each listing with full German job
descriptions via ``pc/v4/jobdetails/{base64(referenznummer)}``.
"""

from __future__ import annotations

import base64
from collections.abc import Iterator
from typing import Any

from crawlers import sources

BASE_URL = "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service"
SEARCH_URL = f"{BASE_URL}/pc/v6/jobs"
DETAIL_URL = f"{BASE_URL}/pc/v4/jobdetails/{{encoded_ref}}"
PUBLIC_HEADERS: dict[str, str] = {
    "User-Agent": sources.HEADERS["User-Agent"],
    "X-API-Key": "jobboerse-jobsuche",
}
PAGE_SIZE = 50


def arbeitsagentur_targets(
    selection: list[str] | None,
) -> tuple[list[str], dict[str, str]]:
    """Return ``['DE']`` when Germany is selected or all markets are requested.

    Args:
        selection: List of ISO-2 country codes, or ``None`` for all markets.

    Returns:
        Tuple of ``(targets, skipped_reasons)``.
    """
    if selection is None:
        return ["DE"], {}
    targets = [code for code in selection if code == "DE"]
    skipped = {code: "Arbeitsagentur chỉ có Đức" for code in selection if code != "DE"}
    return targets, skipped


def encode_refnr(refnr: str) -> str:
    """Base64-encode a Bundesagentur reference number for the v4 details URL.

    Args:
        refnr: Reference number string (``referenznummer`` or ``refnr``).

    Returns:
        UTF-8 Base64 string.
    """
    return base64.b64encode(refnr.encode("utf-8")).decode("ascii")


def _fetch_detail(refnr: str) -> dict[str, Any]:
    """Fetch full job details for a single reference number if available.

    Args:
        refnr: Job reference identifier.

    Returns:
        Detail JSON dictionary, or empty dictionary if the detail call fails.
    """
    if not refnr:
        return {}
    url = DETAIL_URL.format(encoded_ref=encode_refnr(refnr))
    try:
        data = sources.request_json("GET", url, headers=PUBLIC_HEADERS)
        return data if isinstance(data, dict) else {}
    except sources.SourceStop:
        return {}


def _format_location(job: dict[str, Any]) -> str:
    """Extract a readable German location string from v6 or legacy fields.

    Args:
        job: Raw posting dictionary.

    Returns:
        Comma-joined city, federal state, and country string.
    """
    locations = job.get("stellenlokationen") or []
    if isinstance(locations, list) and locations:
        cities: list[str] = []
        for entry in locations:
            addr = (entry or {}).get("adresse") or {}
            ort = addr.get("ort")
            if ort and str(ort) not in cities:
                cities.append(str(ort))
        if cities:
            return ", ".join([*cities[:3], "Deutschland"])
    loc = job.get("arbeitsort") or {}
    parts = [loc.get("ort"), loc.get("region"), loc.get("land")]
    return ", ".join(str(p) for p in parts if p) or "Deutschland"


def _extract_work_model(
    item: dict[str, Any],
    detail: dict[str, Any],
    text: str,
) -> str | None:
    """Determine remote/hybrid/onsite mode from Bundesagentur structured flags or text.

    Args:
        item: Search-result dictionary from ``pc/v6/jobs``.
        detail: Optional detail payload from ``pc/v4/jobdetails``.
        text: Combined title and description text.

    Returns:
        Work model string (``Remote``, ``Hybrid``, ``On-site``) or ``None``.
    """
    pct = detail.get("homeofficeprozent") or item.get("homeofficeprozent")
    if isinstance(pct, (int, float)):
        if pct >= 100:
            return "Remote"
        if pct > 0:
            return "Hybrid"
    if (
        detail.get("homeoffice") is True
        or detail.get("homeofficemoeglich") is True
        or item.get("homeofficemoeglich") is True
    ):
        return "Hybrid" if "hybrid" in text.casefold() else "Remote"
    lowered = text.casefold()
    if "hybrid" in lowered or "teilweise homeoffice" in lowered:
        return "Hybrid"
    if "homeoffice" in lowered or "mobiles arbeiten" in lowered or "remote" in lowered:
        return "Remote"
    return None


def _parse_job(item: dict[str, Any], detail: dict[str, Any]) -> dict[str, Any]:
    """Convert Bundesagentur search + detail payloads into a unified raw record.

    Supports both the current ``pc/v6/jobs`` schema (``ergebnisliste``,
    ``stellenangebotsTitel``, ``referenznummer``, ``stellenangebotsBeschreibung``)
    and legacy keys.

    Args:
        item: Raw entry from search results.
        detail: Optional detail response from v4 ``jobdetails``.

    Returns:
        Unified raw job posting dictionary.
    """
    refnr = str(item.get("referenznummer") or item.get("refnr") or "")
    title = str(
        item.get("stellenangebotsTitel")
        or item.get("titel")
        or item.get("hauptberuf")
        or item.get("beruf")
        or ""
    )
    company = item.get("firma") or item.get("arbeitgeber")
    raw_desc = detail.get("stellenangebotsBeschreibung") or detail.get("stellenbeschreibung") or ""
    description = sources.clean_html(str(raw_desc))
    url = (
        detail.get("allianzpartnerUrl")
        or item.get("externeUrl")
        or detail.get("externeUrl")
        or f"https://www.arbeitsagentur.de/jobsuche/jobdetail/{refnr}"
    )
    location = _format_location(item)
    date_posted = (
        item.get("datumErsteVeroeffentlichung")
        or item.get("aktuelleVeroeffentlichungsdatum")
        or (item.get("veroeffentlichungszeitraum") or {}).get("von")
        or item.get("eintrittsdatum")
    )
    emp_type = (
        "Vollzeit"
        if item.get("arbeitszeitVollzeit") is True
        else (", ".join(detail.get("arbeitszeitmodelle") or []) or None)
    )
    return sources.make_row(
        "de_arbeitsagentur",
        url,
        title,
        company,
        location,
        "DE",
        work_model=_extract_work_model(item, detail, f"{title} {description}"),
        employment_type=emp_type,
        date_posted=date_posted,
        description=description,
        description_truncated=not bool(description),
        sector_tag="private_market",
    )


def arbeitsagentur_fetch(
    target: str | None,
    keywords: list[str],
    limit: int,
    *,
    fetch_details: bool = True,
) -> Iterator[dict[str, Any]]:
    """Yield IT postings in Germany from Bundesagentur für Arbeit.

    Args:
        target: ISO-2 target country (expected ``"DE"``).
        keywords: Optional list of search keywords.
        limit: Maximum number of records to yield (``0`` = unlimited).
        fetch_details: Whether to query the v4 detail endpoint for full JD text.

    Yields:
        Unified raw job posting dictionaries.
    """
    queries = keywords or [""]
    cap = sources.share(limit, queries)
    for query in queries:
        page, got = 1, 0
        while not cap or got < cap:
            params: dict[str, Any] = {
                "berufsfeld": "Informatik",
                "page": page,
                "size": PAGE_SIZE,
            }
            if query:
                params["was"] = query
            payload = sources.request_json("GET", SEARCH_URL, params=params, headers=PUBLIC_HEADERS)
            items = payload.get("ergebnisliste") or payload.get("stellenangebote") or []
            if not items:
                break
            for item in items[: cap - got if cap else None]:
                refnr = str(item.get("referenznummer") or item.get("refnr") or "")
                detail = _fetch_detail(refnr) if fetch_details else {}
                yield _parse_job(item, detail)
                got += 1
            if len(items) < PAGE_SIZE:
                break
            page += 1
