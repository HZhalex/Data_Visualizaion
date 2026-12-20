"""Track 1 (longitudinal 2021-2026) open-data downloader and standardized loaders.

Downloads public CSV/JSON datasets into ``data/01_raw/external/{source}/`` while
respecting raw immutability (never overwriting existing files unless explicitly
forced), and normalizes multi-year sources including Stack Overflow Schema Drift
via ``configs/so_schema_map.yaml`` while strictly excluding salary and AI
adoption columns.
"""

from __future__ import annotations

import argparse
import functools
import json
import re
from pathlib import Path
from typing import Any

import pandas as pd
import requests
import yaml

from crawlers.base import log_source_issue, utc_now_iso

_CONFIG_DIR = Path(__file__).resolve().parents[2] / "configs"
_HEADERS = {"User-Agent": "job-trends-crawler/2.0 (academic data-visualization project)"}

GITHUB_RAW_BASE = "https://raw.githubusercontent.com/github/innovationgraph/main/data"
GITHUB_FILES: tuple[str, ...] = (
    "developers.csv",
    "git_pushes.csv",
    "repositories.csv",
    "languages.csv",
    "topics.csv",
    "economy_collaborators.csv",
)

INDEED_RAW_BASE = "https://raw.githubusercontent.com/hiring-lab/job_postings_tracker/master"
INDEED_SECTOR_FILES: dict[str, str] = {
    "US": "US/job_postings_by_sector_US.csv",
    "GB": "GB/job_postings_by_sector_GB.csv",
    "DE": "DE/job_postings_by_sector_DE.csv",
    "AU": "AU/job_postings_by_sector_AU.csv",
}

EUROSTAT_SDMX_URL = (
    "https://ec.europa.eu/eurostat/api/dissemination/sdmx/2.1/data/{dataset}/"
    "?format=SDMX-CSV&compressed=false"
)
EUROSTAT_DATASETS: tuple[str, ...] = (
    "isoc_sks_itspt",
    "isoc_ske_itrcrs",
    "isoc_ske_itspe",
)

WORLDBANK_URL = (
    "https://api.worldbank.org/v2/country/{countries}/indicator/{indicator}"
    "?format=json&date=2020:2026&per_page=1000"
)
WORLDBANK_INDICATORS: dict[str, str] = {
    "labor_force_total": "SL.TLF.TOTL.IN",
    "ict_service_exports_pct": "BX.GSR.CCIS.ZS",
}

VN_HISTORY_REQUIRED_COLS: tuple[str, ...] = (
    "year",
    "metric",
    "value",
    "unit",
    "source_name",
    "source_url",
    "accessed_at",
)


@functools.lru_cache(maxsize=1)
def load_benchmark_countries() -> tuple[str, ...]:
    """Read the canonical 10 ISO-2 benchmark country codes from YAML.

    Returns:
        Sorted tuple of benchmark ISO-2 codes.
    """
    cfg = yaml.safe_load((_CONFIG_DIR / "countries_benchmark.yaml").read_text(encoding="utf-8"))
    return tuple(cfg.get("countries", {}).keys())


@functools.lru_cache(maxsize=1)
def load_so_schema_map() -> dict[str, Any]:
    """Load the Stack Overflow 2021-2026 Schema Drift mapping YAML.

    Returns:
        Parsed dictionary from ``configs/so_schema_map.yaml``.
    """
    return yaml.safe_load((_CONFIG_DIR / "so_schema_map.yaml").read_text(encoding="utf-8"))


def _download_file(
    url: str,
    dest: Path,
    *,
    source_id: str,
    issues_path: Path | None = None,
    timeout: int = 60,
) -> tuple[bool, str]:
    """Download one remote file atomically without overwriting existing raw files.

    Args:
        url: Remote HTTP/HTTPS URL.
        dest: Local file destination inside ``data/01_raw/external/``.
        source_id: Canonical Track 1 source identifier for issue logging.
        issues_path: Optional markdown audit log for failures/blocks.
        timeout: HTTP timeout in seconds.

    Returns:
        Tuple of ``(succeeded_or_exists, status_message)``.
    """
    if dest.exists() and dest.stat().st_size > 0:
        return True, "exists"
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        resp = requests.get(url, headers=_HEADERS, timeout=timeout)
    except requests.RequestException as exc:
        msg = f"network error: {type(exc).__name__}"
        if issues_path:
            log_source_issue(
                issues_path, source_id=source_id, status="error", detail=msg, endpoint=url
            )
        return False, msg
    if resp.status_code >= 400:
        msg = f"HTTP {resp.status_code}"
        if issues_path:
            status = "blocked" if resp.status_code in (401, 403, 429) else "error"
            log_source_issue(
                issues_path, source_id=source_id, status=status, detail=msg, endpoint=url
            )
        return False, msg
    part = dest.with_name(dest.name + ".part")
    part.write_bytes(resp.content)
    part.replace(dest)
    return True, f"downloaded ({len(resp.content)} bytes)"


def _record_download_meta(folder: Path, source_id: str, results: dict[str, str]) -> Path:
    """Write download provenance metadata alongside external raw files.

    Args:
        folder: Target external source directory.
        source_id: Canonical source key.
        results: Mapping of filename to download status string.

    Returns:
        Path to ``download_meta.json``.
    """
    folder.mkdir(parents=True, exist_ok=True)
    meta_path = folder / "download_meta.json"
    payload = {
        "source_id": source_id,
        "downloaded_at_utc": utc_now_iso(),
        "files": results,
    }
    meta_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return meta_path


def download_github_innovation_graph(
    external_root: Path,
    *,
    issues_path: Path | None = None,
) -> dict[str, str]:
    """Download all GitHub Innovation Graph CSVs into ``external_root``.

    Args:
        external_root: Root directory (typically ``data/01_raw/external``).
        issues_path: Optional path to ``outputs/audit_logs/source_issues.md``.

    Returns:
        Mapping of CSV filename to download status message.
    """
    folder = external_root / "github_innovation_graph"
    results: dict[str, str] = {}
    for filename in GITHUB_FILES:
        url = f"{GITHUB_RAW_BASE}/{filename}"
        _, status = _download_file(
            url, folder / filename, source_id="github_innovation_graph", issues_path=issues_path
        )
        results[filename] = status
    _record_download_meta(folder, "github_innovation_graph", results)
    return results


def download_indeed_hiring_lab(
    external_root: Path,
    *,
    issues_path: Path | None = None,
) -> dict[str, str]:
    """Download Indeed Hiring Lab sector job-posting tracker CSVs (US/GB/DE/AU).

    Args:
        external_root: Root directory (typically ``data/01_raw/external``).
        issues_path: Optional path to ``outputs/audit_logs/source_issues.md``.

    Returns:
        Mapping of country file key to download status message.
    """
    folder = external_root / "indeed_hiring_lab"
    results: dict[str, str] = {}
    for code, rel_path in INDEED_SECTOR_FILES.items():
        url = f"{INDEED_RAW_BASE}/{rel_path}"
        dest = folder / f"job_postings_by_sector_{code}.csv"
        _, status = _download_file(
            url, dest, source_id="indeed_hiring_lab", issues_path=issues_path
        )
        results[dest.name] = status
    _record_download_meta(folder, "indeed_hiring_lab", results)
    return results


def download_eurostat_ict(
    external_root: Path,
    *,
    issues_path: Path | None = None,
) -> dict[str, str]:
    """Download Eurostat ICT specialist and recruiting SDMX-CSV datasets.

    Args:
        external_root: Root directory (typically ``data/01_raw/external``).
        issues_path: Optional path to ``outputs/audit_logs/source_issues.md``.

    Returns:
        Mapping of dataset filename to download status message.
    """
    folder = external_root / "eurostat_ict"
    results: dict[str, str] = {}
    for dataset in EUROSTAT_DATASETS:
        url = EUROSTAT_SDMX_URL.format(dataset=dataset)
        dest = folder / f"{dataset}.csv"
        _, status = _download_file(
            url, dest, source_id="eurostat_ict", issues_path=issues_path, timeout=90
        )
        results[dest.name] = status
    _record_download_meta(folder, "eurostat_ict", results)
    return results


def download_world_bank_ict(
    external_root: Path,
    *,
    issues_path: Path | None = None,
) -> dict[str, str]:
    """Download World Bank macro denominator indicators for the 10 benchmark countries.

    Args:
        external_root: Root directory (typically ``data/01_raw/external``).
        issues_path: Optional path to ``outputs/audit_logs/source_issues.md``.

    Returns:
        Mapping of indicator filename to download status message.
    """
    folder = external_root / "world_bank_ict"
    iso_joined = ";".join(load_benchmark_countries())
    results: dict[str, str] = {}
    for name, indicator in WORLDBANK_INDICATORS.items():
        url = WORLDBANK_URL.format(countries=iso_joined, indicator=indicator)
        dest = folder / f"{name}.json"
        _, status = _download_file(url, dest, source_id="world_bank_ict", issues_path=issues_path)
        results[dest.name] = status
    _record_download_meta(folder, "world_bank_ict", results)
    return results


def load_github_developers(
    external_root: Path,
    *,
    start_year: int = 2021,
    end_year: int = 2026,
) -> pd.DataFrame:
    """Load GitHub Innovation Graph ``developers.csv`` filtered to 10 benchmark countries.

    Args:
        external_root: Root external data directory.
        start_year: Minimum year inclusive.
        end_year: Maximum year inclusive.

    Returns:
        Standardized DataFrame with ``country``, ``year``, ``quarter``, ``developers``.
    """
    path = external_root / "github_innovation_graph" / "developers.csv"
    if not path.exists():
        return pd.DataFrame(columns=["country", "year", "quarter", "developers", "source_id"])
    df = pd.read_csv(path)
    benchmark = set(load_benchmark_countries())
    code_col = "iso2_code" if "iso2_code" in df.columns else "country"
    df = df.rename(columns={code_col: "country"})
    df["country"] = df["country"].astype(str).str.upper()
    df = df[df["country"].isin(benchmark)].copy()
    df["year"] = pd.to_numeric(df["year"], errors="coerce")
    df = df[(df["year"] >= start_year) & (df["year"] <= end_year)].copy()
    df["year"] = df["year"].astype(int)
    df["source_id"] = "github_innovation_graph"
    return df.reset_index(drop=True)


def load_github_languages(
    external_root: Path,
    *,
    start_year: int = 2021,
    end_year: int = 2026,
) -> pd.DataFrame:
    """Load GitHub Innovation Graph ``languages.csv`` for the 10 benchmark countries.

    Args:
        external_root: Root external data directory.
        start_year: Minimum year inclusive.
        end_year: Maximum year inclusive.

    Returns:
        Standardized DataFrame with ``country``, ``year``, ``quarter``, ``language``,
        ``num_pushers``.
    """
    path = external_root / "github_innovation_graph" / "languages.csv"
    if not path.exists():
        return pd.DataFrame(
            columns=["country", "year", "quarter", "language", "num_pushers", "source_id"]
        )
    df = pd.read_csv(path)
    benchmark = set(load_benchmark_countries())
    code_col = "iso2_code" if "iso2_code" in df.columns else "country"
    df = df.rename(columns={code_col: "country"})
    df["country"] = df["country"].astype(str).str.upper()
    df = df[df["country"].isin(benchmark)].copy()
    df["year"] = pd.to_numeric(df["year"], errors="coerce")
    df = df[(df["year"] >= start_year) & (df["year"] <= end_year)].copy()
    df["year"] = df["year"].astype(int)
    df["source_id"] = "github_innovation_graph"
    return df.reset_index(drop=True)


def load_indeed_software_index(
    external_root: Path,
    *,
    start_year: int = 2021,
    end_year: int = 2026,
) -> pd.DataFrame:
    """Load Indeed Hiring Lab Software Development posting index across available countries.

    Args:
        external_root: Root external data directory.
        start_year: Minimum year inclusive.
        end_year: Maximum year inclusive.

    Returns:
        Combined DataFrame with ``country``, ``date``, ``year``, ``sector``,
        ``indeed_job_postings_index``, and ``source_id``.
    """
    folder = external_root / "indeed_hiring_lab"
    frames: list[pd.DataFrame] = []
    for code in INDEED_SECTOR_FILES:
        path = folder / f"job_postings_by_sector_{code}.csv"
        if not path.exists():
            continue
        df = pd.read_csv(path)
        sector_col = next(
            (c for c in df.columns if "sector" in c.lower() or "display" in c.lower()), None
        )
        if sector_col:
            df = df[
                df[sector_col]
                .astype(str)
                .str.contains("Software Development", case=False, na=False)
            ].copy()
        df["country"] = code
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
        df = df.dropna(subset=["date"])
        df["year"] = df["date"].dt.year
        df = df[(df["year"] >= start_year) & (df["year"] <= end_year)].copy()
        df["source_id"] = "indeed_hiring_lab"
        frames.append(df)
    if not frames:
        return pd.DataFrame(columns=["country", "date", "year", "source_id"])
    return pd.concat(frames, ignore_index=True)


def _first_present(columns: list[str], candidates: list[str]) -> str | None:
    """Return the first candidate column name found in ``columns``.

    Args:
        columns: Available DataFrame column names.
        candidates: Ordered priority list of column names.

    Returns:
        Matched column name or ``None``.
    """
    col_set = set(columns)
    for name in candidates:
        if name in col_set:
            return name
    return None


def normalize_stackoverflow_year(df: pd.DataFrame, year: int) -> pd.DataFrame:
    """Normalize one Stack Overflow survey DataFrame according to ``so_schema_map.yaml``.

    Strictly strips every salary and AI-adoption column declared forbidden in the
    schema map before harmonizing column names, country codes, and RemoteWork values.

    Args:
        df: Raw Stack Overflow survey DataFrame for a single survey year.
        year: Four-digit survey year (2021-2026).

    Returns:
        Standardized DataFrame with canonical column names and ``survey_year``.
    """
    schema = load_so_schema_map()
    forbidden = [re.compile(pat) for pat in schema.get("forbidden_columns_regex", [])]
    safe_cols = [c for c in df.columns if not any(rx.search(str(c)) for rx in forbidden)]
    clean = df[safe_cols].copy()

    out: dict[str, Any] = {"survey_year": year}
    for canonical, spec in (schema.get("canonical_columns") or {}).items():
        matched = _first_present(safe_cols, spec.get("candidates") or [])
        if matched:
            # Coerce mixed string/float survey columns (e.g. YearsCodePro vs WorkExp)
            # to clean nullable strings using pd.isna so NaN never stringifies to "nan".
            out[canonical] = clean[matched].map(lambda val: None if pd.isna(val) else str(val))
        else:
            out[canonical] = pd.Series([None] * len(clean), index=clean.index, dtype="object")

    result = pd.DataFrame(out)
    country_map: dict[str, str] = schema.get("country_name_map") or {}
    result["country"] = result["country_raw"].map(country_map).fillna("OTHER")
    remote_map: dict[str, str] = schema.get("remote_work_map") or {}
    result["work_mode"] = result["remote_work_raw"].map(remote_map).fillna("unspecified")
    result["source_id"] = "stackoverflow_survey"
    return result


def load_stackoverflow_surveys(external_root: Path) -> pd.DataFrame:
    """Load and concatenate available Stack Overflow survey CSVs (2021-2026).

    Expects CSV files named with a four-digit year inside
    ``external_root / "stackoverflow_survey"`` (e.g. ``2024_survey_results_public.csv``
    or ``2024/survey_results_public.csv``).

    Args:
        external_root: Root external data directory.

    Returns:
        Concatenated normalized DataFrame across all discovered years.
    """
    folder = external_root / "stackoverflow_survey"
    if not folder.exists():
        return pd.DataFrame(columns=["survey_year", "country", "work_mode", "source_id"])
    frames: list[pd.DataFrame] = []
    for csv_path in sorted(folder.rglob("*.csv")):
        if "schema" in csv_path.name.lower():
            continue
        match = re.search(r"(202[1-6])", str(csv_path))
        if not match:
            continue
        year = int(match.group(1))
        raw_df = pd.read_csv(csv_path, low_memory=False)
        frames.append(normalize_stackoverflow_year(raw_df, year))
    if not frames:
        return pd.DataFrame(columns=["survey_year", "country", "work_mode", "source_id"])
    return pd.concat(frames, ignore_index=True)


def load_layoffs_fyi(
    external_root: Path,
    *,
    start_year: int = 2021,
    end_year: int = 2026,
) -> pd.DataFrame:
    """Load cleaned Layoffs.fyi CSV files from ``external_root / 'layoffs_fyi'``.

    Args:
        external_root: Root external data directory.
        start_year: Minimum year inclusive.
        end_year: Maximum year inclusive.

    Returns:
        Standardized DataFrame with ``date``, ``year``, ``quarter``, ``company``,
        ``country``, ``total_laid_off``, and ``source_id``.
    """
    folder = external_root / "layoffs_fyi"
    csv_files = sorted(folder.glob("*.csv")) if folder.exists() else []
    if not csv_files:
        return pd.DataFrame(
            columns=["date", "year", "quarter", "company", "country", "total_laid_off", "source_id"]
        )
    df = pd.read_csv(csv_files[0])
    lower_map = {c.lower().strip(): c for c in df.columns}
    date_col = lower_map.get("date") or lower_map.get("date_added")
    laid_col = lower_map.get("total_laid_off") or lower_map.get("laid_off_count")
    if not date_col or not laid_col:
        return pd.DataFrame(
            columns=["date", "year", "quarter", "company", "country", "total_laid_off", "source_id"]
        )
    df["date"] = pd.to_datetime(df[date_col], errors="coerce")
    df = df.dropna(subset=["date"]).copy()
    df["year"] = df["date"].dt.year
    df["quarter"] = df["date"].dt.quarter
    df["total_laid_off"] = pd.to_numeric(df[laid_col], errors="coerce").fillna(0).astype(int)
    df = df[(df["year"] >= start_year) & (df["year"] <= end_year)].copy()
    df["source_id"] = "layoffs_fyi"
    return df.reset_index(drop=True)


def load_vn_history(external_root: Path) -> pd.DataFrame:
    """Load curated public Vietnam historical indicator CSVs with strict provenance checks.

    Args:
        external_root: Root external data directory.

    Returns:
        Concatenated DataFrame of verified Vietnam historical metrics.

    Raises:
        ValueError: If any CSV in ``vn_history/`` lacks mandatory citation columns.
    """
    folder = external_root / "vn_history"
    csv_files = sorted(folder.glob("*.csv")) if folder.exists() else []
    if not csv_files:
        return pd.DataFrame(columns=list(VN_HISTORY_REQUIRED_COLS))
    frames: list[pd.DataFrame] = []
    for path in csv_files:
        df = pd.read_csv(path)
        missing = [c for c in VN_HISTORY_REQUIRED_COLS if c not in df.columns]
        if missing:
            raise ValueError(f"{path.name} missing required provenance columns: {missing}")
        frames.append(df)
    return pd.concat(frames, ignore_index=True)


def main() -> None:
    """CLI entrypoint to download open Track 1 datasets into ``data/01_raw/external``.

    Returns:
        None.
    """
    parser = argparse.ArgumentParser(description="Download open Track 1 historical CSV datasets")
    parser.add_argument(
        "--source",
        choices=("all", "github", "indeed", "eurostat", "worldbank"),
        default="all",
    )
    parser.add_argument("--out-dir", type=Path, default=Path("data/01_raw/external"))
    parser.add_argument(
        "--issues-log",
        type=Path,
        default=Path("outputs/audit_logs/source_issues.md"),
    )
    args = parser.parse_args()

    dispatch = {
        "github": download_github_innovation_graph,
        "indeed": download_indeed_hiring_lab,
        "eurostat": download_eurostat_ict,
        "worldbank": download_world_bank_ict,
    }
    selected = list(dispatch) if args.source == "all" else [args.source]
    for key in selected:
        res = dispatch[key](args.out_dir, issues_path=args.issues_log)
        print(f"[historical:{key}] {res}", flush=True)


if __name__ == "__main__":
    main()
