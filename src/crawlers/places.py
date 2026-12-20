"""Config-driven geographic detection for 10 benchmark markets and global locations.

Loads benchmark countries, Tier 1/2 tech cities, native-script aliases
(Vietnamese, Chinese, Japanese, Korean, German), and disambiguation rules from
``configs/countries_benchmark.yaml``. Anything unrecognized stays unknown.
"""

from __future__ import annotations

import functools
import re
import unicodedata
from pathlib import Path
from typing import Any

import yaml

from crawlers import countries

_CONFIG_PATH = Path(__file__).resolve().parents[2] / "configs" / "countries_benchmark.yaml"
_CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]")


def _norm(text: str) -> str:
    """Normalize text with Unicode NFC, casefold, and collapsed whitespace.

    Args:
        text: Raw location string or alias.

    Returns:
        Normalized lowercase string.
    """
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


@functools.lru_cache(maxsize=1)
def _load_geo_tables() -> dict[str, Any]:
    """Load city, country, and disambiguation tables from YAML configuration.

    Returns:
        Dictionary of precomputed lookup mappings and compiled patterns.
    """
    raw = yaml.safe_load(_CONFIG_PATH.read_text(encoding="utf-8"))
    cities_to_country: dict[str, str] = {}
    city_alias_to_norm: dict[tuple[str, str], str] = {}
    global_city_alias_to_norm: dict[str, tuple[str, str]] = {}
    cjk_city_aliases: list[tuple[str, str, str]] = []
    cjk_country_aliases: list[tuple[str, str]] = []
    extra_country_aliases: dict[str, str] = {}

    for code, entry in raw.get("countries", {}).items():
        for alias in entry.get("country_aliases", []):
            norm_alias = _norm(alias)
            if _CJK_RE.search(norm_alias):
                cjk_country_aliases.append((norm_alias, code))
            elif len(norm_alias) > 2:
                extra_country_aliases[norm_alias] = code
        for city_key, city_spec in entry.get("cities", {}).items():
            for alias in city_spec.get("aliases", []):
                norm_alias = _norm(alias)
                if _CJK_RE.search(norm_alias):
                    cjk_city_aliases.append((norm_alias, code, city_key))
                cities_to_country[norm_alias] = code
                city_alias_to_norm[(code, norm_alias)] = city_key
                global_city_alias_to_norm[norm_alias] = (code, city_key)

    for code, names in raw.get("extra_known_cities", {}).items():
        for alias in names:
            cities_to_country.setdefault(_norm(alias), code)

    # Sort CJK aliases longest-first so specific districts match before shorter tokens.
    cjk_city_aliases.sort(key=lambda item: len(item[0]), reverse=True)
    cjk_country_aliases.sort(key=lambda item: len(item[0]), reverse=True)

    rules = raw.get("geo_rules", {})
    region_terms = [re.escape(term) for term in rules.get("region_terms", [])]
    region_pattern = re.compile("|".join(region_terms), re.IGNORECASE) if region_terms else None

    return {
        "cities": cities_to_country,
        "city_norm": city_alias_to_norm,
        "global_city_norm": global_city_alias_to_norm,
        "cjk_cities": cjk_city_aliases,
        "cjk_countries": cjk_country_aliases,
        "extra_countries": extra_country_aliases,
        "us_states": set(rules.get("us_states", [])),
        "us_state_names": {_norm(s) for s in rules.get("us_state_names", [])},
        "canada_provinces": {_norm(p) for p in rules.get("canada_provinces", [])},
        "short_codes": dict(rules.get("short_country_codes", {})),
        "long_aliases": {_norm(k): v for k, v in rules.get("long_country_aliases", {}).items()},
        "region": region_pattern,
    }


_TABLES = _load_geo_tables()
CITIES: dict[str, str] = _TABLES["cities"]
US_STATES: set[str] = _TABLES["us_states"]
US_STATE_NAMES: set[str] = _TABLES["us_state_names"]
CANADA: set[str] = _TABLES["canada_provinces"]
REGION: re.Pattern[str] = _TABLES["region"]


def _detect_cjk_countries(text: str) -> set[str]:
    """Detect country ISO-2 codes inside contiguous CJK/Hangul location text.

    Args:
        text: Normalized location segment.

    Returns:
        Set of matched ISO-2 country codes.
    """
    if not _CJK_RE.search(text):
        return set()
    found = {code for token, code in _TABLES["cjk_countries"] if token in text}
    found |= {code for token, code, _ in _TABLES["cjk_cities"] if token in text}
    return found


def _segment(parts: list[str], raw_segment: str) -> set[str]:
    """Resolve countries named by one location segment (e.g. ``["Dublin", "CA"]``).

    Args:
        parts: Delimiter-split location tokens.
        raw_segment: Original segment string prior to comma splitting.

    Returns:
        Set of detected ISO-2 country codes.
    """
    lowered = [_norm(p) for p in parts]
    short_codes: dict[str, str] = _TABLES["short_codes"]
    long_aliases: dict[str, str] = _TABLES["long_aliases"]
    extra_countries: dict[str, str] = _TABLES["extra_countries"]

    named = {short_codes[p] for p in parts if p in short_codes}
    named |= {long_aliases[p] for p in lowered if p in long_aliases}
    named |= {extra_countries[p] for p in lowered if p in extra_countries}
    named |= _detect_cjk_countries(_norm(raw_segment))
    for part in lowered:
        named |= countries.detect(part)
    named |= {"CA" for p in lowered if p in CANADA}

    cities = {CITIES[p] for p in lowered if p in CITIES}
    states = {p for p in parts if p in US_STATES}
    if "US" in cities:  # "Atlanta, Georgia" is not the country Georgia.
        named.discard("GE")
    if named:
        return named
    if cities:
        # "Cambridge, MA" is American; "Berlin, DE" and "Toronto, CA" are not.
        return {"US"} if states - cities else cities
    if states or any(p in US_STATE_NAMES for p in lowered):
        return {"US"}
    return set()


def countries_in(text: str | None) -> set[str]:
    """Extract all ISO-2 country codes referenced in a free-text location string.

    Args:
        text: Raw location string (may contain multiple cities or countries).

    Returns:
        Set of two-letter ISO country codes; empty when unrecognized or regional.
    """
    found: set[str] = set()
    for segment in re.split(r"[;|•/]| or ", text or ""):
        parts = [p.strip() for p in re.split(r"[,()\[\]:]| [-–—] |(?<=US)-|-(?=Remote)", segment)]
        found |= _segment([p for p in parts if p], segment)
    return found


def _match_city_in_segment(seg: str, code_filter: str | None) -> str | None:
    """Match a single normalized location segment against canonical city aliases.

    Args:
        seg: Normalized segment string.
        code_filter: Optional uppercase ISO-2 country filter.

    Returns:
        Canonical ``city_norm`` key or ``None``.
    """
    city_norm_map: dict[tuple[str, str], str] = _TABLES["city_norm"]
    global_map: dict[str, tuple[str, str]] = _TABLES["global_city_norm"]
    if code_filter and (code_filter, seg) in city_norm_map:
        return city_norm_map[(code_filter, seg)]
    parts = [p.strip() for p in re.split(r"[,()\[\]:]| [-–—] ", seg) if p.strip()]
    if code_filter:
        return next(
            (city_norm_map[(code_filter, p)] for p in parts if (code_filter, p) in city_norm_map),
            None,
        )
    return next((global_map[p][1] for p in parts if p in global_map), None)


def city_norm_in(text: str | None, country: str | None = None) -> str | None:
    """Normalize a raw location string into a canonical ``city_norm`` key.

    Args:
        text: Raw location string from a job posting.
        country: Optional ISO-2 country code to disambiguate shared city names
            (such as ``Cambridge`` in GB vs ``Cambridge, MA`` in US).

    Returns:
        Canonical city key from ``configs/countries_benchmark.yaml`` or ``None``.
    """
    if not text:
        return None
    norm_full = _norm(text)
    code_filter = country.upper() if country else None

    if _CJK_RE.search(norm_full):
        cjk_match = next(
            (
                city_key
                for token, code, city_key in _TABLES["cjk_cities"]
                if token in norm_full and (not code_filter or code == code_filter)
            ),
            None,
        )
        if cjk_match:
            return cjk_match

    for segment in re.split(r"[;|•/]| or ", norm_full):
        matched = _match_city_in_segment(segment.strip(), code_filter)
        if matched:
            return matched
    return None
