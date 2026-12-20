"""Step 07 mart builders producing 9 Vietnamese-labeled CSV tables in ``data/05_marts/``.

Enforces strict 2-Track separation (never pooling survey denominators with job
posting denominators), excludes ``is_remote_only_source == True`` from work-mode
marts, excludes ``has_full_description == False`` from technology co-occurrence
marts, and maps all display labels exclusively via ``configs/labels_vi.yaml``.
"""

from __future__ import annotations

from collections import Counter
from itertools import combinations
from pathlib import Path
from typing import Any

import pandas as pd

from processing.config_loader import load_yaml_config

MART_FILENAMES: tuple[str, ...] = (
    "mart_t1_dev_growth_2021_2026.csv",
    "mart_t1_layoffs_2021_2026.csv",
    "mart_t1_tech_trends_2021_2026.csv",
    "mart_t1_workmode_2021_2026.csv",
    "mart_t2_roles_by_country.csv",
    "mart_t2_seniority_by_country.csv",
    "mart_t2_tech_cooccurrence.csv",
    "mart_t2_workmode_by_country.csv",
    "mart_t2_vn_cities_and_history.csv",
)


def _read_parquet_safe(path: Path) -> pd.DataFrame:
    """Read a Parquet table if present, returning an empty DataFrame otherwise.

    Args:
        path: Parquet file path.

    Returns:
        Loaded DataFrame or empty DataFrame.
    """
    return pd.read_parquet(path) if path.exists() else pd.DataFrame()


def _to_str_list(value: Any) -> list[str]:
    """Convert a Python list/tuple or PyArrow numpy array cell into ``list[str]``.

    Args:
        value: Cell value from a Parquet list column.

    Returns:
        List of non-empty strings.
    """
    if isinstance(value, (list, tuple)):
        return [str(x) for x in value if str(x)]
    if hasattr(value, "tolist") and not isinstance(value, (str, bytes)):
        return [str(x) for x in value.tolist() if str(x)]
    return []


def _source_list_str(df: pd.DataFrame) -> str:
    """Return sorted comma-separated unique ``source_id`` names in ``df``.

    Args:
        df: DataFrame with a ``source_id`` column.

    Returns:
        Comma-separated string of unique source identifiers.
    """
    if df.empty or "source_id" not in df.columns:
        return ""
    return ", ".join(sorted({str(s) for s in df["source_id"].dropna().unique()}))


def _valid_t2_base(jobs_df: pd.DataFrame) -> pd.DataFrame:
    """Filter Track 2 jobs to ``it_confirmed``, unique ``fp_key``, and benchmark countries.

    Also strips ``sector_tag == "public_sector"`` (USAJOBS) from private-market
    country benchmarks so federal IT postings never distort private-sector ratios.

    Args:
        jobs_df: Step 05 ``jobs_processed`` DataFrame.

    Returns:
        Filtered DataFrame ready for Track 2 aggregations.
    """
    if jobs_df.empty:
        return jobs_df.copy()
    bench = set((load_yaml_config("countries_benchmark.yaml").get("countries") or {}).keys())
    mask = (
        (jobs_df["it_status"] == "it_confirmed")
        & (~jobs_df["is_fp_dup"].fillna(False))
        & (jobs_df["country"].isin(bench))
    )
    if "sector_tag" in jobs_df.columns:
        mask &= jobs_df["sector_tag"].fillna("private_market") != "public_sector"
    return jobs_df.loc[mask].copy()


def build_mart_t1_dev_growth(gh_dev_df: pd.DataFrame) -> pd.DataFrame:
    """Build ``mart_t1_dev_growth_2021_2026.csv`` with Base-100 developer growth index.

    Args:
        gh_dev_df: Staged GitHub Innovation Graph ``developers`` DataFrame.

    Returns:
        DataFrame with Base-100 growth indexed to each country's earliest year.
    """
    cols = [
        "country",
        "country_vi",
        "region_vi",
        "year",
        "quarter",
        "developers",
        "base100_index",
        "sample_size_n",
        "source_list",
    ]
    if gh_dev_df.empty:
        return pd.DataFrame(columns=cols)

    labels = load_yaml_config("labels_vi.yaml")
    bench = load_yaml_config("countries_benchmark.yaml")["countries"]
    work = gh_dev_df.copy()
    work["developers"] = pd.to_numeric(work["developers"], errors="coerce").fillna(0).astype(int)
    work["quarter"] = pd.to_numeric(work["quarter"], errors="coerce").fillna(4).astype(int)
    work = work.sort_values(["country", "year", "quarter"]).drop_duplicates(
        subset=["country", "year"], keep="last"
    )

    rows: list[dict[str, Any]] = []
    for country, grp in work.groupby("country"):
        ordered_grp = grp.sort_values("year")
        base_val = int(ordered_grp.iloc[0]["developers"])
        region_key = str((bench.get(str(country)) or {}).get("region") or "")
        for rec in ordered_grp.to_dict(orient="records"):
            devs = int(rec["developers"])
            idx = round((devs / base_val) * 100.0, 2) if base_val > 0 else 0.0
            rows.append(
                {
                    "country": str(country),
                    "country_vi": labels["countries"].get(str(country), str(country)),
                    "region_vi": labels["regions"].get(region_key, region_key),
                    "year": int(rec["year"]),
                    "quarter": int(rec["quarter"]),
                    "developers": devs,
                    "base100_index": idx,
                    "sample_size_n": devs,
                    "source_list": "github_innovation_graph",
                }
            )
    return pd.DataFrame(rows, columns=cols)


def build_mart_t1_layoffs(layoffs_df: pd.DataFrame) -> pd.DataFrame:
    """Build ``mart_t1_layoffs_2021_2026.csv`` aggregated by year and quarter.

    Args:
        layoffs_df: Staged Layoffs.fyi DataFrame.

    Returns:
        Quarterly global tech layoff totals and event counts.
    """
    cols = [
        "year",
        "quarter",
        "period_label",
        "total_laid_off",
        "event_count",
        "sample_size_n",
        "source_list",
    ]
    if layoffs_df.empty:
        return pd.DataFrame(columns=cols)

    grouped = (
        layoffs_df.groupby(["year", "quarter"])
        .agg(total_laid_off=("total_laid_off", "sum"), event_count=("total_laid_off", "count"))
        .reset_index()
        .sort_values(["year", "quarter"])
    )
    grouped["period_label"] = grouped.apply(
        lambda r: f"{int(r['year'])}-Q{int(r['quarter'])}", axis=1
    )
    grouped["sample_size_n"] = grouped["event_count"].astype(int)
    grouped["source_list"] = "layoffs_fyi"
    return grouped[cols].reset_index(drop=True)


def _so_tech_trends_rows(so_df: pd.DataFrame) -> list[dict[str, Any]]:
    """Compute Stack Overflow tech adoption % dividing strictly by valid respondents.

    Args:
        so_df: Staged Stack Overflow survey DataFrame.

    Returns:
        List of mart rows for Vietnam (``VN``) and global 10-country benchmark.
    """
    if so_df.empty or "languages_used" not in so_df.columns:
        return []
    bench = set((load_yaml_config("countries_benchmark.yaml").get("countries") or {}).keys())
    scoped = so_df[so_df["country"].isin(bench)].copy()
    groups = [
        ("VN", "Việt Nam", scoped[scoped["country"] == "VN"]),
        ("GLOBAL_10", "Toàn cầu (10 nước)", scoped),
    ]
    rows: list[dict[str, Any]] = []
    for grp_code, grp_vi, sub in groups:
        for year, y_df in sub.groupby("survey_year"):
            valid = y_df["languages_used"].dropna().astype(str).str.strip()
            valid = valid[~valid.str.lower().isin({"", "na", "nan", "none"})]
            denom = len(valid)
            if denom == 0:
                continue
            counts: Counter[str] = Counter()
            for cell in valid:
                unique_picks = {
                    tok.strip()
                    for tok in cell.split(";")
                    if tok.strip() and tok.strip().lower() not in {"na", "nan", "none"}
                }
                counts.update(unique_picks)
            ranked = counts.most_common(15)
            for rank_idx, (tech, cnt) in enumerate(ranked, start=1):
                rows.append(
                    {
                        "metric_source": "stackoverflow_survey",
                        "country_group": grp_code,
                        "country_group_vi": grp_vi,
                        "year": int(year),
                        "technology": tech,
                        "mention_count": int(cnt),
                        "sample_size_n": int(denom),
                        "adoption_pct": round((cnt / denom) * 100.0, 2),
                        "rank": rank_idx,
                        "source_list": "stackoverflow_survey",
                    }
                )
    return rows


def _github_tech_trends_rows(gh_lang_df: pd.DataFrame) -> list[dict[str, Any]]:
    """Compute yearly GitHub language ranking & share for Vietnam vs. 10-country global pool.

    Args:
        gh_lang_df: Staged GitHub Innovation Graph ``languages`` DataFrame.

    Returns:
        List of mart rows ordered by rank per year and country group.
    """
    if gh_lang_df.empty or "language" not in gh_lang_df.columns:
        return []
    work = gh_lang_df.copy()
    work["num_pushers"] = pd.to_numeric(work["num_pushers"], errors="coerce").fillna(0).astype(int)
    work["quarter"] = pd.to_numeric(work["quarter"], errors="coerce").fillna(4).astype(int)
    # Pick latest quarter per (country, year) to avoid summing overlapping quarterly pushers.
    latest_q = work.groupby(["country", "year"])["quarter"].transform("max")
    work = work[work["quarter"] == latest_q].copy()

    groups = [
        ("VN", "Việt Nam", work[work["country"] == "VN"]),
        ("GLOBAL_10", "Toàn cầu (10 nước)", work),
    ]
    rows: list[dict[str, Any]] = []
    for grp_code, grp_vi, sub in groups:
        for year, y_df in sub.groupby("year"):
            agg = y_df.groupby("language")["num_pushers"].sum().sort_values(ascending=False)
            total_pushers = int(agg.sum())
            if total_pushers == 0:
                continue
            for rank_idx, (lang, cnt) in enumerate(agg.head(15).items(), start=1):
                rows.append(
                    {
                        "metric_source": "github_innovation_graph",
                        "country_group": grp_code,
                        "country_group_vi": grp_vi,
                        "year": int(year),
                        "technology": str(lang),
                        "mention_count": int(cnt),
                        "sample_size_n": total_pushers,
                        "adoption_pct": round((int(cnt) / total_pushers) * 100.0, 2),
                        "rank": rank_idx,
                        "source_list": "github_innovation_graph",
                    }
                )
    return rows


def build_mart_t1_tech_trends(
    so_df: pd.DataFrame,
    gh_lang_df: pd.DataFrame,
) -> pd.DataFrame:
    """Build ``mart_t1_tech_trends_2021_2026.csv`` from Stack Overflow and GitHub languages.

    Args:
        so_df: Staged Stack Overflow survey DataFrame (may be empty if not downloaded yet).
        gh_lang_df: Staged GitHub Innovation Graph languages DataFrame.

    Returns:
        DataFrame with yearly technology rank and adoption/pusher share.
    """
    cols = [
        "metric_source",
        "country_group",
        "country_group_vi",
        "year",
        "technology",
        "mention_count",
        "sample_size_n",
        "adoption_pct",
        "rank",
        "source_list",
    ]
    rows = [*_so_tech_trends_rows(so_df), *_github_tech_trends_rows(gh_lang_df)]
    return pd.DataFrame(rows, columns=cols)


def build_mart_t1_workmode(so_df: pd.DataFrame) -> pd.DataFrame:
    """Build ``mart_t1_workmode_2021_2026.csv`` comparing VN vs. 9 benchmark countries.

    Divides strictly by valid non-null ``work_mode`` respondents (excluding
    ``unspecified`` from the denominator).

    Args:
        so_df: Staged Stack Overflow survey DataFrame.

    Returns:
        DataFrame with yearly Remote/Hybrid/Onsite percentages.
    """
    cols = [
        "country_group",
        "country_group_vi",
        "year",
        "work_mode",
        "work_mode_vi",
        "respondent_count",
        "share_pct",
        "sample_size_n",
        "source_list",
    ]
    if so_df.empty or "work_mode" not in so_df.columns:
        return pd.DataFrame(columns=cols)

    labels = load_yaml_config("labels_vi.yaml")["work_mode"]
    bench = set((load_yaml_config("countries_benchmark.yaml").get("countries") or {}).keys())
    valid = so_df[
        so_df["country"].isin(bench) & so_df["work_mode"].isin(["remote", "hybrid", "onsite"])
    ].copy()
    groups = [
        ("VN", "Việt Nam", valid[valid["country"] == "VN"]),
        ("BENCHMARK_9", "9 nước đại diện khác", valid[valid["country"] != "VN"]),
    ]
    rows: list[dict[str, Any]] = []
    for grp_code, grp_vi, sub in groups:
        for year, y_df in sub.groupby("survey_year"):
            denom = len(y_df)
            counts = y_df["work_mode"].value_counts()
            for mode in ("remote", "hybrid", "onsite"):
                cnt = int(counts.get(mode, 0))
                rows.append(
                    {
                        "country_group": grp_code,
                        "country_group_vi": grp_vi,
                        "year": int(year),
                        "work_mode": mode,
                        "work_mode_vi": labels.get(mode, mode),
                        "respondent_count": cnt,
                        "share_pct": round((cnt / denom) * 100.0, 2) if denom else 0.0,
                        "sample_size_n": int(denom),
                        "source_list": "stackoverflow_survey",
                    }
                )
    return pd.DataFrame(rows, columns=cols)


def _build_t2_categorical_by_country(
    valid_df: pd.DataFrame,
    *,
    col: str,
    label_group: str,
    ordered_keys: list[str],
    min_n: int,
) -> pd.DataFrame:
    """Aggregate one Track 2 categorical feature by country with Vietnamese labels.

    Args:
        valid_df: Pre-filtered valid Track 2 DataFrame.
        col: Column name (``role_family`` or ``seniority``).
        label_group: Top-level section in ``configs/labels_vi.yaml``.
        ordered_keys: Canonical category keys to emit per country.
        min_n: Threshold for ``low_n_flag``.

    Returns:
        Aggregated DataFrame with counts, share percentages, and Vietnamese labels.
    """
    vi_col = f"{col}_vi"
    cols = [
        "country",
        "country_vi",
        col,
        vi_col,
        "job_count",
        "share_pct",
        "sample_size_n",
        "low_n_flag",
        "source_list",
    ]
    if valid_df.empty:
        return pd.DataFrame(columns=cols)

    labels = load_yaml_config("labels_vi.yaml")
    rows: list[dict[str, Any]] = []
    for country, grp in valid_df.groupby("country"):
        n_total = len(grp)
        src_list = _source_list_str(grp)
        counts = grp[col].value_counts()
        for key in ordered_keys:
            cnt = int(counts.get(key, 0))
            if cnt == 0:
                continue
            rows.append(
                {
                    "country": str(country),
                    "country_vi": labels["countries"].get(str(country), str(country)),
                    col: key,
                    vi_col: labels[label_group].get(key, key),
                    "job_count": cnt,
                    "share_pct": round((cnt / n_total) * 100.0, 2),
                    "sample_size_n": int(n_total),
                    "low_n_flag": n_total < min_n,
                    "source_list": src_list,
                }
            )
    return pd.DataFrame(rows, columns=cols)


def build_mart_t2_roles(jobs_df: pd.DataFrame) -> pd.DataFrame:
    """Build ``mart_t2_roles_by_country.csv`` across 14 canonical roles + ``software_other``.

    Args:
        jobs_df: Step 05 ``jobs_processed`` DataFrame.

    Returns:
        Role-structure comparison DataFrame by country.
    """
    valid = _valid_t2_base(jobs_df)
    roles_cfg = load_yaml_config("taxonomy_roles.yaml")
    order = [*list(roles_cfg.get("evaluation_order") or []), str(roles_cfg.get("default_role"))]
    min_n = int(
        (load_yaml_config("sources_registry.yaml").get("quality_thresholds") or {}).get(
            "min_sample_size_country", 200
        )
    )
    return _build_t2_categorical_by_country(
        valid, col="role_family", label_group="roles", ordered_keys=order, min_n=min_n
    )


def build_mart_t2_seniority(jobs_df: pd.DataFrame) -> pd.DataFrame:
    """Build ``mart_t2_seniority_by_country.csv`` across all seniority tiers.

    Args:
        jobs_df: Step 05 ``jobs_processed`` DataFrame.

    Returns:
        Seniority-gap comparison DataFrame by country.
    """
    valid = _valid_t2_base(jobs_df)
    order = ["intern", "fresher", "junior", "mid", "senior", "lead_manager", "unspecified"]
    min_n = int(
        (load_yaml_config("sources_registry.yaml").get("quality_thresholds") or {}).get(
            "min_sample_size_country", 200
        )
    )
    return _build_t2_categorical_by_country(
        valid, col="seniority", label_group="seniority", ordered_keys=order, min_n=min_n
    )


def build_mart_t2_tech_cooccurrence(jobs_df: pd.DataFrame) -> pd.DataFrame:
    """Build ``mart_t2_tech_cooccurrence.csv`` strictly on ``has_full_description == True``.

    Args:
        jobs_df: Step 05 ``jobs_processed`` DataFrame.

    Returns:
        Pairwise skill co-occurrence table comparing Vietnam (``VN``) vs. International.
    """
    cols = [
        "market_group",
        "market_group_vi",
        "tech_a",
        "tech_b",
        "co_count",
        "co_pct",
        "sample_size_n",
        "source_list",
    ]
    valid = _valid_t2_base(jobs_df)
    if valid.empty:
        return pd.DataFrame(columns=cols)
    full_only = valid[valid["has_full_description"].fillna(False)].copy()
    if full_only.empty:
        return pd.DataFrame(columns=cols)

    groups = [
        ("VN", "Việt Nam", full_only[full_only["country"] == "VN"]),
        ("INTL", "Quốc tế (9 nước)", full_only[full_only["country"] != "VN"]),
    ]
    rows: list[dict[str, Any]] = []
    for grp_code, grp_vi, sub in groups:
        n_docs = len(sub)
        if n_docs == 0:
            continue
        src_list = _source_list_str(sub)
        pair_counts: Counter[tuple[str, str]] = Counter()
        for raw_techs in sub["technologies"]:
            unique_sorted = sorted(set(_to_str_list(raw_techs)))
            for pair in combinations(unique_sorted, 2):
                pair_counts[pair] += 1
        for (tech_a, tech_b), cnt in pair_counts.most_common(300):
            rows.append(
                {
                    "market_group": grp_code,
                    "market_group_vi": grp_vi,
                    "tech_a": tech_a,
                    "tech_b": tech_b,
                    "co_count": int(cnt),
                    "co_pct": round((cnt / n_docs) * 100.0, 2),
                    "sample_size_n": int(n_docs),
                    "source_list": src_list,
                }
            )
    return pd.DataFrame(rows, columns=cols)


def build_mart_t2_workmode(jobs_df: pd.DataFrame) -> pd.DataFrame:
    """Build ``mart_t2_workmode_by_country.csv`` strictly excluding ``REMOTE_ONLY`` sources.

    Args:
        jobs_df: Step 05 ``jobs_processed`` DataFrame.

    Returns:
        Work-mode distribution by country with zero contamination from remote-only boards.
    """
    cols = [
        "country",
        "country_vi",
        "work_mode",
        "work_mode_vi",
        "job_count",
        "share_pct",
        "known_share_pct",
        "sample_size_n",
        "known_sample_n",
        "low_n_flag",
        "source_list",
    ]
    valid = _valid_t2_base(jobs_df)
    if valid.empty:
        return pd.DataFrame(columns=cols)
    # Hard contract: NEVER allow remote-only job boards into work-mode share marts.
    non_remote_only = valid[~valid["is_remote_only_source"].fillna(False)].copy()
    if non_remote_only.empty:
        return pd.DataFrame(columns=cols)

    labels = load_yaml_config("labels_vi.yaml")
    min_n = int(
        (load_yaml_config("sources_registry.yaml").get("quality_thresholds") or {}).get(
            "min_sample_size_country", 200
        )
    )
    rows: list[dict[str, Any]] = []
    for country, grp in non_remote_only.groupby("country"):
        n_total = len(grp)
        known_grp = grp[grp["work_mode"].isin(["remote", "hybrid", "onsite"])]
        n_known = len(known_grp)
        src_list = _source_list_str(grp)
        counts = grp["work_mode"].value_counts()
        for mode in ("remote", "hybrid", "onsite", "unspecified"):
            cnt = int(counts.get(mode, 0))
            if cnt == 0:
                continue
            known_pct = (
                round((cnt / n_known) * 100.0, 2) if mode != "unspecified" and n_known > 0 else 0.0
            )
            rows.append(
                {
                    "country": str(country),
                    "country_vi": labels["countries"].get(str(country), str(country)),
                    "work_mode": mode,
                    "work_mode_vi": labels["work_mode"].get(mode, mode),
                    "job_count": cnt,
                    "share_pct": round((cnt / n_total) * 100.0, 2),
                    "known_share_pct": known_pct,
                    "sample_size_n": int(n_total),
                    "known_sample_n": int(n_known),
                    "low_n_flag": n_total < min_n,
                    "source_list": src_list,
                }
            )
    return pd.DataFrame(rows, columns=cols)


def build_mart_t2_vn_cities_and_history(
    jobs_df: pd.DataFrame,
    vn_history_df: pd.DataFrame,
    gh_dev_df: pd.DataFrame,
) -> pd.DataFrame:
    """Build ``mart_t2_vn_cities_and_history.csv`` separating 2026 cities and yearly VN history.

    Uses an explicit ``record_type`` discriminator (``vn_city_2026`` vs.
    ``vn_history_yearly``) so city job-posting shares and macro historical counts
    are never pooled into a shared denominator.

    Args:
        jobs_df: Step 05 ``jobs_processed`` DataFrame.
        vn_history_df: Curated Vietnam historical indicator DataFrame (if present).
        gh_dev_df: Staged GitHub Innovation Graph developers DataFrame (fallback proxy
            for Vietnam yearly trajectory when curated ``vn_history`` is absent).

    Returns:
        Combined Vietnam geographic & historical mart DataFrame.
    """
    cols = [
        "record_type",
        "city_norm",
        "city_vi",
        "year",
        "metric",
        "value",
        "share_pct",
        "unit",
        "sample_size_n",
        "source_list",
    ]
    labels = load_yaml_config("labels_vi.yaml")["vn_cities"]
    rows: list[dict[str, Any]] = []

    valid_vn = _valid_t2_base(jobs_df)
    valid_vn = valid_vn[valid_vn["country"] == "VN"].copy() if not valid_vn.empty else valid_vn
    if not valid_vn.empty:
        n_vn = len(valid_vn)
        src_list = _source_list_str(valid_vn)
        city_series = valid_vn["city_norm"].fillna("unspecified_vn").replace("", "unspecified_vn")
        mapped_cities = city_series.map(lambda raw: str(raw) if str(raw) in labels else "other_vn")
        for city_key, cnt in mapped_cities.value_counts().items():
            key_str = str(city_key)
            rows.append(
                {
                    "record_type": "vn_city_2026",
                    "city_norm": key_str,
                    "city_vi": labels.get(key_str, key_str),
                    "year": 2026,
                    "metric": "job_postings_count",
                    "value": int(cnt),
                    "share_pct": round((int(cnt) / n_vn) * 100.0, 2),
                    "unit": "jobs",
                    "sample_size_n": int(n_vn),
                    "source_list": src_list,
                }
            )

    if not vn_history_df.empty:
        for rec in vn_history_df.to_dict(orient="records"):
            rows.append(
                {
                    "record_type": "vn_history_yearly",
                    "city_norm": "",
                    "city_vi": "Toàn quốc (Việt Nam)",
                    "year": int(rec["year"]),
                    "metric": str(rec["metric"]),
                    "value": float(rec["value"]),
                    "share_pct": 0.0,
                    "unit": str(rec["unit"]),
                    "sample_size_n": int(rec["value"]) if float(rec["value"]).is_integer() else 0,
                    "source_list": str(rec["source_name"]),
                }
            )
    elif not gh_dev_df.empty:
        vn_gh = gh_dev_df[gh_dev_df["country"] == "VN"].copy()
        if not vn_gh.empty:
            vn_gh = vn_gh.sort_values(["year", "quarter"]).drop_duplicates(
                subset=["year"], keep="last"
            )
            for rec in vn_gh.to_dict(orient="records"):
                devs = int(rec["developers"])
                rows.append(
                    {
                        "record_type": "vn_history_yearly",
                        "city_norm": "",
                        "city_vi": "Toàn quốc (Việt Nam)",
                        "year": int(rec["year"]),
                        "metric": "github_active_developers_vn",
                        "value": devs,
                        "share_pct": 0.0,
                        "unit": "developers",
                        "sample_size_n": devs,
                        "source_list": "github_innovation_graph",
                    }
                )

    return pd.DataFrame(rows, columns=cols)


def build_all_marts(data_dir: Path) -> dict[str, int]:
    """Build and write all 9 CSV marts into ``data_dir / '05_marts'``.

    Args:
        data_dir: Root data directory containing ``02_staging/``, ``04_processed/``,
            and output target ``05_marts/``.

    Returns:
        Mapping of CSV filename to number of rows written.
    """
    staging_dir = data_dir / "02_staging"
    processed_dir = data_dir / "04_processed"
    marts_dir = data_dir / "05_marts"
    marts_dir.mkdir(parents=True, exist_ok=True)

    gh_dev = _read_parquet_safe(staging_dir / "track1_github_developers.parquet")
    gh_lang = _read_parquet_safe(staging_dir / "track1_github_languages.parquet")
    so_df = _read_parquet_safe(staging_dir / "track1_stackoverflow.parquet")
    layoffs_df = _read_parquet_safe(staging_dir / "track1_layoffs.parquet")
    vn_hist_df = _read_parquet_safe(staging_dir / "track1_vn_history.parquet")
    jobs_df = _read_parquet_safe(processed_dir / "jobs_processed.parquet")

    tables: dict[str, pd.DataFrame] = {
        "mart_t1_dev_growth_2021_2026.csv": build_mart_t1_dev_growth(gh_dev),
        "mart_t1_layoffs_2021_2026.csv": build_mart_t1_layoffs(layoffs_df),
        "mart_t1_tech_trends_2021_2026.csv": build_mart_t1_tech_trends(so_df, gh_lang),
        "mart_t1_workmode_2021_2026.csv": build_mart_t1_workmode(so_df),
        "mart_t2_roles_by_country.csv": build_mart_t2_roles(jobs_df),
        "mart_t2_seniority_by_country.csv": build_mart_t2_seniority(jobs_df),
        "mart_t2_tech_cooccurrence.csv": build_mart_t2_tech_cooccurrence(jobs_df),
        "mart_t2_workmode_by_country.csv": build_mart_t2_workmode(jobs_df),
        "mart_t2_vn_cities_and_history.csv": build_mart_t2_vn_cities_and_history(
            jobs_df, vn_hist_df, gh_dev
        ),
    }

    counts: dict[str, int] = {}
    for filename, df in tables.items():
        # Guardrail: forbid salary or ai_adoption columns from ever leaking into any mart.
        bad = [c for c in df.columns if "salary" in c.lower() or "ai_adoption" in c.lower()]
        if bad:
            raise ValueError(f"Forbidden columns leaked into {filename}: {bad}")
        df.to_csv(marts_dir / filename, index=False, encoding="utf-8-sig")
        counts[filename] = len(df)
    return counts
