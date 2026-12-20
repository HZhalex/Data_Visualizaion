r"""Multilingual feature extraction for technologies, role families, seniority, and work mode.

Implements strict ASCII lookaround regex matching for Latin technology tokens
(never ``\b``, which breaks on contiguous CJK strings such as ``熟悉Python开发``
or ``React経験者``) and reads all rules from ``configs/taxonomy_*.yaml``.
"""

from __future__ import annotations

import functools
import re
from typing import Any

import pandas as pd

from processing.config_loader import load_yaml_config

_YEARS_EXP_RE = re.compile(
    r"(?:(\d{1,2})\s*(?:[-–~tođến]+)\s*(\d{1,2})\s*(?:\+?\s*)?(?:years?|yrs?|năm|年|년|jahre?)"
    r"|(\d{1,2})\+?\s*(?:years?|yrs?|năm|年(?:以上)?|년(?:\s*이상)?|jahre?)"
    r"|경력\s*(\d{1,2})(?:\s*[-~]\s*(\d{1,2}))?\s*년)",
    re.IGNORECASE,
)


@functools.lru_cache(maxsize=1)
def _compiled_skill_patterns() -> list[tuple[str, re.Pattern[str]]]:
    """Compile canonical skill patterns wrapped in strict ASCII lookarounds.

    Returns:
        List of ``(canonical_tech_name, compiled_regex)`` tuples.
    """
    cfg = load_yaml_config("taxonomy_skills.yaml")
    rules = cfg.get("matching_rules") or {}
    left = str(rules.get("ascii_left_boundary") or "(?<![A-Za-z0-9_+#.])")
    right = str(rules.get("ascii_right_boundary") or "(?![A-Za-z0-9_+#.])")
    flags = re.IGNORECASE if rules.get("case_insensitive", True) else 0

    compiled: list[tuple[str, re.Pattern[str]]] = []
    for tech_name, spec in (cfg.get("technologies") or {}).items():
        patterns = [str(p).strip() for p in spec.get("patterns") or [] if str(p).strip()]
        if not patterns:
            continue
        joined = "|".join(f"(?:{p})" for p in patterns)
        compiled.append((str(tech_name), re.compile(f"{left}(?:{joined}){right}", flags)))
    return compiled


def _compile_multilingual_pattern(patterns: list[str]) -> re.Pattern[str]:
    r"""Compile a mixed Latin + CJK/Vietnamese pattern list safely.

    Pure ASCII terms without explicit ``\b`` are wrapped in ASCII lookarounds so
    substrings inside longer English words do not false-match while CJK tokens
    match cleanly inside contiguous text.

    Args:
        patterns: List of regex/literal pattern strings from YAML.

    Returns:
        Compiled case-insensitive regular expression.
    """
    wrapped: list[str] = []
    for raw in patterns:
        pat = str(raw).strip()
        if not pat:
            continue
        if pat.isascii() and "\\b" not in pat:
            wrapped.append(f"(?<![A-Za-z0-9_])(?:{pat})(?![A-Za-z0-9_])")
        else:
            wrapped.append(f"(?:{pat})")
    return re.compile("|".join(wrapped), re.IGNORECASE)


@functools.lru_cache(maxsize=1)
def _compiled_role_rules() -> tuple[str, list[tuple[str, re.Pattern[str]]]]:
    """Compile ordered 14 role-family patterns from ``configs/taxonomy_roles.yaml``.

    Returns:
        Tuple of ``(default_role, [(role_key, compiled_regex), ...])``.
    """
    cfg = load_yaml_config("taxonomy_roles.yaml")
    default_role = str(cfg.get("default_role") or "software_other")
    roles_map = cfg.get("roles") or {}
    order = cfg.get("evaluation_order") or list(roles_map)
    compiled = [
        (str(role_key), _compile_multilingual_pattern(roles_map[role_key]["patterns"]))
        for role_key in order
        if role_key in roles_map
    ]
    return default_role, compiled


@functools.lru_cache(maxsize=1)
def _compiled_seniority_rules() -> tuple[
    str, list[tuple[str, re.Pattern[str]]], list[dict[str, Any]]
]:
    """Compile seniority patterns and years-of-experience fallback brackets.

    Returns:
        Tuple of ``(default_level, ordered_patterns, years_fallback_brackets)``.
    """
    cfg = load_yaml_config("taxonomy_seniority.yaml")["seniority"]
    default_level = str(cfg.get("default") or "unspecified")
    levels = cfg.get("levels") or {}
    order = cfg.get("evaluation_order") or list(levels)
    compiled = [
        (str(key), _compile_multilingual_pattern(levels[key]["patterns"]))
        for key in order
        if key in levels
    ]
    brackets = list(cfg.get("years_experience_fallback") or [])
    return default_level, compiled, brackets


@functools.lru_cache(maxsize=1)
def _compiled_workmode_rules() -> tuple[str, list[tuple[str, re.Pattern[str]]]]:
    """Compile ordered 6-language work-mode patterns from YAML.

    Returns:
        Tuple of ``(default_mode, [(mode_key, compiled_regex), ...])``.
    """
    cfg = load_yaml_config("taxonomy_seniority.yaml")["work_mode"]
    default_mode = str(cfg.get("default") or "unspecified")
    modes = cfg.get("modes") or {}
    order = cfg.get("evaluation_order") or list(modes)
    compiled = [
        (str(key), _compile_multilingual_pattern(modes[key]["patterns"]))
        for key in order
        if key in modes
    ]
    return default_mode, compiled


def extract_technologies(
    title: str | None,
    description: str | None,
    skills_raw: list[str] | None = None,
) -> list[str]:
    """Extract deduplicated canonical technology codes using ASCII lookaround regex.

    Args:
        title: Job title string.
        description: Plain-text job description.
        skills_raw: Optional list of pre-tagged skills from the source board.

    Returns:
        Sorted list of unique canonical technology names.
    """
    parts = [title or "", description or "", " ".join(skills_raw or [])]
    text = "\n".join(p for p in parts if p)
    if not text:
        return []
    found = [name for name, rx in _compiled_skill_patterns() if rx.search(text)]
    return sorted(dict.fromkeys(found))


def classify_role_family(
    title: str | None,
    role_type_raw: str | None = None,
    description: str | None = None,
) -> str:
    """Classify an IT job posting into one of 14 canonical role families or ``software_other``.

    Evaluates ``title`` first in priority order, then falls back to ``role_type_raw``
    and the opening section of ``description`` if the title is generic.

    Args:
        title: Job posting title.
        role_type_raw: Optional role category provided by the source board.
        description: Optional plain-text job description.

    Returns:
        Canonical role family key.
    """
    default_role, rules = _compiled_role_rules()
    title_text = title or ""
    for role_key, rx in rules:
        if rx.search(title_text):
            return role_key

    secondary = f"{role_type_raw or ''}\n{(description or '')[:600]}"
    if secondary.strip():
        for role_key, rx in rules:
            if rx.search(secondary):
                return role_key
    return default_role


def _seniority_from_years(text: str, brackets: list[dict[str, Any]]) -> str | None:
    """Infer seniority bracket from explicit years-of-experience mentions.

    Args:
        text: Combined experience field and description text.
        brackets: Ordered min/max year brackets from YAML.

    Returns:
        Matched seniority key or ``None``.
    """
    match = _YEARS_EXP_RE.search(text)
    if not match:
        return None
    raw_num = match.group(1) or match.group(3) or match.group(4)
    if not raw_num:
        return None
    years = float(raw_num)
    for bracket in brackets:
        if float(bracket["min_years"]) <= years <= float(bracket["max_years"]):
            return str(bracket["level"])
    return None


def classify_seniority(
    title: str | None,
    experience_level_raw: str | None = None,
    description: str | None = None,
) -> str:
    """Classify a job posting's seniority level across 6 languages.

    Checks ``title`` and ``experience_level_raw`` first, then inspects years of
    experience in ``experience_level_raw`` / ``description`` before returning
    ``"unspecified"``.

    Args:
        title: Job posting title.
        experience_level_raw: Optional experience/level field from the board.
        description: Optional plain-text job description.

    Returns:
        Canonical seniority key.
    """
    default_level, rules, brackets = _compiled_seniority_rules()
    primary = f"{title or ''}\n{experience_level_raw or ''}"
    for level_key, rx in rules:
        if rx.search(primary):
            return level_key

    years_text = f"{experience_level_raw or ''}\n{(description or '')[:1500]}"
    inferred = _seniority_from_years(years_text, brackets)
    return inferred or default_level


def classify_work_mode(
    work_model_raw: str | None,
    title: str | None = None,
    location_raw: str | None = None,
    description: str | None = None,
) -> str:
    """Classify work arrangement into ``remote``, ``hybrid``, ``onsite``, or ``unspecified``.

    Checks structured ``work_model_raw``, ``title``, and ``location_raw`` first
    in priority order (``hybrid`` before ``remote`` and ``onsite``), then falls
    back to ``description``. If both remote and onsite appear in the same text,
    resolves to ``hybrid``.

    Args:
        work_model_raw: Structured work-model label from the source board.
        title: Job title string.
        location_raw: Raw location text.
        description: Plain-text job description.

    Returns:
        Canonical work mode key.
    """
    default_mode, rules = _compiled_workmode_rules()
    primary = "\n".join(p for p in (work_model_raw, title, location_raw) if p)
    for mode_key, rx in rules:
        if primary and rx.search(primary):
            return mode_key

    desc = (description or "")[:2000]
    if not desc:
        return default_mode
    hits = {mode_key for mode_key, rx in rules if rx.search(desc)}
    if "hybrid" in hits or ({"remote", "onsite"}.issubset(hits)):
        return "hybrid"
    for mode_key, _ in rules:
        if mode_key in hits:
            return mode_key
    return default_mode


def _safe_str(value: Any) -> str:
    """Convert optional/pandas-NA value into a clean string (empty when missing).

    Args:
        value: Arbitrary cell value.

    Returns:
        String value or empty string.
    """
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return str(value)


def extract_features_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Populate ``technologies``, ``role_family``, ``seniority``, and ``work_mode`` on a DataFrame.

    Args:
        df: Staged/filtered job postings DataFrame.

    Returns:
        Copy of ``df`` with standardized feature columns populated.
    """
    out = df.copy()
    techs: list[list[str]] = []
    roles: list[str] = []
    seniorities: list[str] = []
    work_modes: list[str] = []

    for row in out.to_dict(orient="records"):
        raw_skills = row.get("skills_raw")
        if isinstance(raw_skills, (list, tuple)):
            skill_list = [str(s) for s in raw_skills]
        elif hasattr(raw_skills, "tolist") and not isinstance(raw_skills, (str, bytes)):
            skill_list = [str(s) for s in raw_skills.tolist()]
        else:
            skill_list = []
        title = _safe_str(row.get("title"))
        desc = _safe_str(row.get("description"))
        role_raw = _safe_str(row.get("role_type_raw"))
        exp_raw = _safe_str(row.get("experience_level_raw"))
        wm_raw = _safe_str(row.get("work_model_raw"))
        loc_raw = _safe_str(row.get("location_raw"))
        techs.append(extract_technologies(title, desc, skill_list))
        roles.append(classify_role_family(title, role_raw, desc))
        seniorities.append(classify_seniority(title, exp_raw, desc))
        work_modes.append(classify_work_mode(wm_raw, title, loc_raw, desc))

    out["technologies"] = techs
    out["role_family"] = roles
    out["seniority"] = seniorities
    out["work_mode"] = work_modes
    return out
