"""China (CN) open tech job crawler for V2EX Jobs and Eleduck public JSON APIs.

Both communities skew toward tech startups, indie builders, and remote-friendly
roles in China. Every emitted record carries ``sector_tag="niche_community"`` so
downstream audits and charts account for community scope transparently.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from crawlers import sources
from crawlers.places import city_norm_in

V2EX_JOBS_URL = "https://www.v2ex.com/api/topics/show.json"
ELEDUCK_JOBS_URL = "https://svc.eleduck.com/api/v1/posts"


def cn_boards_targets(selection: list[str] | None) -> tuple[list[str], dict[str, str]]:
    """Return ``['CN']`` when China is requested or all markets are selected.

    Args:
        selection: List of ISO-2 country codes, or ``None`` for all markets.

    Returns:
        Tuple of ``(targets, skipped_reasons)``.
    """
    if selection is None:
        return ["CN"], {}
    targets = [code for code in selection if code == "CN"]
    skipped = {code: "V2EX/Eleduck chỉ có Trung Quốc" for code in selection if code != "CN"}
    return targets, skipped


def _extract_cn_location(text: str) -> str:
    """Detect a Chinese tech city mentioned in a post title/body, else ``China``.

    Args:
        text: Combined title and body string.

    Returns:
        Matched location text suitable for ``places.countries_in`` and ``city_norm_in``.
    """
    city = city_norm_in(text, "CN")
    return f"{city}, China" if city else "China"


def _parse_v2ex_topic(item: dict[str, Any]) -> dict[str, Any]:
    """Convert one V2EX ``jobs`` node topic into a unified raw job dictionary.

    Args:
        item: Raw V2EX topic dictionary.

    Returns:
        Unified raw job dictionary.
    """
    title = str(item.get("title") or "")
    body = str(item.get("content") or "")
    combined = f"{title}\n{body}"
    wm = "Remote" if ("远程" in combined or "remote" in combined.casefold()) else None
    return sources.make_row(
        "cn_boards",
        item.get("url") or f"https://www.v2ex.com/t/{item.get('id')}",
        title,
        (item.get("member") or {}).get("username"),
        _extract_cn_location(combined),
        "CN",
        work_model=wm,
        date_posted=sources.iso_date(item.get("created")),
        description=body,
        role_type="v2ex",
        sector_tag="niche_community",
    )


def _parse_eleduck_post(item: dict[str, Any]) -> dict[str, Any]:
    """Convert one Eleduck job post into a unified raw job dictionary.

    Args:
        item: Raw Eleduck post dictionary.

    Returns:
        Unified raw job dictionary.
    """
    title = str(item.get("title") or "")
    body = sources.clean_html(item.get("raw_content") or item.get("summary") or "")
    combined = f"{title}\n{body}"
    post_id = str(item.get("id") or "")
    wm = "Remote" if ("远程" in combined or "remote" in combined.casefold()) else None
    return sources.make_row(
        "cn_boards",
        f"https://eleduck.com/posts/{post_id}" if post_id else "",
        title,
        (item.get("user") or {}).get("nickname"),
        _extract_cn_location(combined),
        "CN",
        work_model=wm,
        date_posted=item.get("published_at") or item.get("created_at"),
        description=body,
        description_truncated=not bool(body),
        role_type="eleduck",
        sector_tag="niche_community",
    )


def _iter_v2ex(keywords: list[str]) -> Iterator[dict[str, Any]]:
    """Yield matching Chinese job topics from V2EX ``jobs`` node.

    Args:
        keywords: Optional search keywords.

    Yields:
        Unified raw job posting dictionaries.
    """
    topics = sources.request_json("GET", V2EX_JOBS_URL, params={"node_name": "jobs"})
    if not isinstance(topics, list):
        return
    for topic in topics:
        title = str(topic.get("title") or "")
        if keywords and not sources.keyword_match(keywords, title):
            continue
        yield _parse_v2ex_topic(topic)


def _iter_eleduck(keywords: list[str]) -> Iterator[dict[str, Any]]:
    """Yield matching Chinese job posts from Eleduck category 5.

    Args:
        keywords: Optional search keywords.

    Yields:
        Unified raw job posting dictionaries.
    """
    payload = sources.request_json("GET", ELEDUCK_JOBS_URL, params={"category": 5, "page": 1})
    for post in payload.get("posts") or []:
        title = str(post.get("title") or "")
        if keywords and not sources.keyword_match(keywords, title):
            continue
        yield _parse_eleduck_post(post)


def cn_boards_fetch(
    target: str | None,
    keywords: list[str],
    limit: int,
) -> Iterator[dict[str, Any]]:
    """Yield Chinese tech postings from V2EX Jobs and Eleduck.

    Args:
        target: ISO-2 target country (expected ``"CN"``).
        keywords: Optional search keywords.
        limit: Maximum records to yield (``0`` = unlimited).

    Yields:
        Unified raw job posting dictionaries.
    """
    yielded = 0
    errors: list[str] = []
    for board_name, iterator_fn in (("v2ex", _iter_v2ex), ("eleduck", _iter_eleduck)):
        try:
            for row in iterator_fn(keywords):
                yield row
                yielded += 1
                if limit and yielded >= limit:
                    return
        except sources.SourceStop as exc:
            errors.append(f"{board_name}: {exc}")

    if not yielded and errors:
        raise sources.SourceStop("; ".join(errors), fatal=False)
