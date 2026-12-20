"""Step 04 multilingual 3-class IT domain filter (``it_confirmed | non_it | ambiguous``).

Reads all rules and thresholds from ``configs/it_filter_rules.yaml`` and uses
``processing.taxonomy.extract_technologies`` to resolve ambiguous titles.
Routes confirmed non-IT rows to quarantine (``step04_non_it.parquet``) and builds
deterministic QC review samples for manual Precision/Recall grading.
"""

from __future__ import annotations

import functools
import re
from typing import Any

import pandas as pd

from processing.config_loader import load_yaml_config
from processing.taxonomy import extract_technologies


def _compile_list(patterns: list[str]) -> re.Pattern[str]:
    r"""Compile a mixed-language pattern list safely without CJK ``\b`` bugs.

    Args:
        patterns: List of regex/keyword strings.

    Returns:
        Compiled case-insensitive regex.
    """
    tokens: list[str] = []
    for raw in patterns:
        pat = str(raw).strip()
        if not pat:
            continue
        if pat.isascii() and "\\b" not in pat:
            tokens.append(f"(?<![A-Za-z0-9_])(?:{pat})(?![A-Za-z0-9_])")
        else:
            tokens.append(f"(?:{pat})")
    return re.compile("|".join(tokens), re.IGNORECASE)


@functools.lru_cache(maxsize=1)
def _compiled_filter_rules() -> dict[str, Any]:
    """Load and compile IT, Non-IT, and Ambiguous rules from YAML.

    Returns:
        Dictionary of compiled regexes and integer thresholds.
    """
    cfg = load_yaml_config("it_filter_rules.yaml")
    it_patterns = [p for group in (cfg.get("it_title_strong") or {}).values() for p in group]
    non_it_patterns = [
        p for group in (cfg.get("non_it_title_strong") or {}).values() for p in group
    ]
    amb_patterns = list(cfg.get("ambiguous_titles") or [])
    thresholds = cfg.get("thresholds") or {}
    return {
        "it_rx": _compile_list(it_patterns),
        "non_it_rx": _compile_list(non_it_patterns),
        "amb_rx": _compile_list(amb_patterns),
        "uppercase_it_rx": re.compile(r"(?<![A-Za-z0-9_])IT(?![A-Za-z0-9_])"),
        "min_tech_signals": int(thresholds.get("ambiguous_min_tech_signals", 2)),
        "qc_per_class": int(thresholds.get("qc_sample_per_class", 100)),
        "amb_sample": int(thresholds.get("ambiguous_review_sample", 100)),
    }


def classify_it_status(
    title: str | None,
    description: str | None = None,
    skills_raw: list[str] | None = None,
) -> str:
    """Classify one job posting as ``it_confirmed``, ``non_it``, or ``ambiguous``.

    Args:
        title: Job posting title.
        description: Plain-text job description.
        skills_raw: Optional list of pre-tagged skills from the source board.

    Returns:
        One of ``"it_confirmed"``, ``"non_it"``, or ``"ambiguous"``.
    """
    rules = _compiled_filter_rules()
    title_str = title or ""
    strong_it = bool(rules["it_rx"].search(title_str) or rules["uppercase_it_rx"].search(title_str))
    if strong_it:
        return "it_confirmed"

    if rules["non_it_rx"].search(title_str):
        return "non_it"

    tech_hits = extract_technologies(title_str, description, skills_raw)
    if len(tech_hits) >= rules["min_tech_signals"]:
        return "it_confirmed"

    if rules["amb_rx"].search(title_str) or len(tech_hits) == 1:
        return "ambiguous"
    return "non_it"


def filter_it_domain(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Apply Step 04 IT domain filtering while conserving 100% of input rows.

    Rows labeled ``it_confirmed`` or ``ambiguous`` stay in ``kept_df`` (so
    ambiguous rows remain auditable), while ``non_it`` rows move to
    ``quarantine_df`` with ``drop_reason="non_it"``.

    Args:
        df: Deduplicated DataFrame from Step 03.

    Returns:
        Tuple of ``(kept_df, non_it_quarantine_df)``.
    """
    kept_rows: list[dict[str, Any]] = []
    non_it_rows: list[dict[str, Any]] = []

    for orig in df.to_dict(orient="records"):
        row = dict(orig)
        raw_skills = row.get("skills_raw")
        if isinstance(raw_skills, (list, tuple)):
            skills_list = [str(s) for s in raw_skills]
        elif hasattr(raw_skills, "tolist") and not isinstance(raw_skills, (str, bytes)):
            skills_list = [str(s) for s in raw_skills.tolist()]
        else:
            skills_list = []
        title = (
            ""
            if (
                row.get("title") is None
                or (isinstance(row.get("title"), float) and pd.isna(row.get("title")))
            )
            else str(row.get("title"))
        )
        desc = (
            ""
            if (
                row.get("description") is None
                or (isinstance(row.get("description"), float) and pd.isna(row.get("description")))
            )
            else str(row.get("description"))
        )
        status = classify_it_status(title, desc, skills_list)
        row["it_status"] = status
        if status == "non_it":
            row["drop_reason"] = "non_it"
            non_it_rows.append(row)
        else:
            kept_rows.append(row)

    base_cols = [*list(df.columns), "it_status"]
    kept_df = pd.DataFrame(kept_rows, columns=base_cols)
    non_it_df = pd.DataFrame(non_it_rows, columns=[*base_cols, "drop_reason"])
    return kept_df, non_it_df


def build_qc_samples(
    kept_df: pd.DataFrame,
    non_it_df: pd.DataFrame,
    *,
    random_state: int = 42,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Generate deterministic review CSVs for ambiguous cases and 200-row Precision/Recall QC.

    Args:
        kept_df: Rows retained by Step 04 (``it_confirmed`` and ``ambiguous``).
        non_it_df: Quarantined ``non_it`` rows from Step 04.
        random_state: Seed for reproducible sampling.

    Returns:
        Tuple of ``(ambiguous_sample_df, qc_sample_200_df)``.
    """
    rules = _compiled_filter_rules()
    cols = ["record_id", "source_id", "country", "title", "company", "it_status", "description_len"]

    def _project(frame: pd.DataFrame) -> pd.DataFrame:
        present = [c for c in cols if c in frame.columns]
        return frame[present].copy()

    amb_pool = kept_df[kept_df["it_status"] == "ambiguous"] if not kept_df.empty else kept_df
    amb_n = min(len(amb_pool), rules["amb_sample"])
    amb_sample = (
        _project(amb_pool.sample(n=amb_n, random_state=random_state))
        if amb_n
        else _project(amb_pool)
    )

    it_pool = kept_df[kept_df["it_status"] == "it_confirmed"] if not kept_df.empty else kept_df
    it_n = min(len(it_pool), rules["qc_per_class"])
    non_n = min(len(non_it_df), rules["qc_per_class"])

    qc_parts = []
    if it_n:
        qc_parts.append(_project(it_pool.sample(n=it_n, random_state=random_state)))
    if non_n:
        qc_parts.append(_project(non_it_df.sample(n=non_n, random_state=random_state)))
    qc_200 = pd.concat(qc_parts, ignore_index=True) if qc_parts else pd.DataFrame(columns=cols)
    qc_200["manual_label"] = ""
    return amb_sample, qc_200
