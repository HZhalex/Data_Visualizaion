"""Unit & end-to-end tests for Step 07 CSV marts and Step 08 publication-grade charts."""

import importlib.util
from pathlib import Path

import pandas as pd

from processing.marts import (
    MART_FILENAMES,
    build_mart_t1_tech_trends,
    build_mart_t2_tech_cooccurrence,
    build_mart_t2_workmode,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = REPO_ROOT / "tests" / "fixtures"


def _load_pipeline(script_name: str):
    path = REPO_ROOT / "pipeline" / script_name
    spec = importlib.util.spec_from_file_location(script_name.replace(".py", ""), path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_stackoverflow_denominator_divides_by_valid_respondents_not_selection_sum():
    so_df = pd.DataFrame(
        {
            "survey_year": [2026, 2026, 2026],
            "country": ["VN", "VN", "VN"],
            # 2 valid respondents (row 3 is NaN). Python chosen by 2/2 = 100%, NOT 2/5 = 40%!
            "languages_used": ["Python;TypeScript;SQL", "Python;Java", None],
        }
    )
    mart = build_mart_t1_tech_trends(so_df, pd.DataFrame())
    vn_py = mart[(mart["country_group"] == "VN") & (mart["technology"] == "Python")].iloc[0]
    assert int(vn_py["sample_size_n"]) == 2
    assert float(vn_py["adoption_pct"]) == 100.0


def test_workmode_mart_excludes_remote_only_sources_and_cooccurrence_excludes_snippets():
    jobs_df = pd.DataFrame(
        [
            {
                "source_id": "himalayas",
                "country": "US",
                "it_status": "it_confirmed",
                "is_fp_dup": False,
                "is_remote_only_source": True,
                "has_full_description": True,
                "work_mode": "remote",
                "technologies": ["AWS", "Docker"],
                "sector_tag": "remote_only",
            },
            {
                "source_id": "adzuna",
                "country": "GB",
                "it_status": "it_confirmed",
                "is_fp_dup": False,
                "is_remote_only_source": False,
                "has_full_description": False,
                "work_mode": "hybrid",
                "technologies": ["Python", "SQL"],
                "sector_tag": "private_market",
            },
            {
                "source_id": "greenhouse",
                "country": "US",
                "it_status": "it_confirmed",
                "is_fp_dup": False,
                "is_remote_only_source": False,
                "has_full_description": True,
                "work_mode": "onsite",
                "technologies": ["Python", "Docker"],
                "sector_tag": "private_market",
            },
        ]
    )

    wm_mart = build_mart_t2_workmode(jobs_df)
    assert "himalayas" not in " ".join(wm_mart["source_list"].astype(str))
    us_wm = wm_mart[wm_mart["country"] == "US"]
    assert list(us_wm["work_mode"]) == ["onsite"]

    co_mart = build_mart_t2_tech_cooccurrence(jobs_df)
    assert "adzuna" not in " ".join(co_mart["source_list"].astype(str))
    assert set(co_mart["tech_a"]) | set(co_mart["tech_b"]) == {"AWS", "Docker", "Python"}


def test_end_to_end_step07_marts_and_step08_eight_charts_on_fixtures(tmp_path):
    data_dir = tmp_path / "data"
    audit_dir = tmp_path / "audit_logs"
    figures_dir = tmp_path / "figures"

    _load_pipeline("01_ingest_and_stage.py").run_step(
        FIXTURES_DIR / "crawl_sample",
        FIXTURES_DIR / "external_sample",
        data_dir / "02_staging",
        audit_dir,
    )
    _load_pipeline("02_clean_technical.py").run_step(data_dir)
    _load_pipeline("03_dedupe_and_fingerprint.py").run_step(data_dir, audit_dir)
    _load_pipeline("04_filter_it_domain.py").run_step(data_dir, audit_dir)
    _load_pipeline("05_extract_features.py").run_step(data_dir)

    mart_counts = _load_pipeline("07_build_marts.py").run_step(data_dir)
    marts_dir = data_dir / "05_marts"

    assert set(mart_counts) == set(MART_FILENAMES)
    for name in MART_FILENAMES:
        csv_path = marts_dir / name
        assert csv_path.exists()
        df = pd.read_csv(csv_path)
        assert not df.empty, f"Expected non-empty fixture mart: {name}"
        assert "sample_size_n" in df.columns
        assert "source_list" in df.columns
        assert all("salary" not in c.lower() and "ai_adoption" not in c.lower() for c in df.columns)

    # Confirm REMOTE_ONLY (himalayas) never enters workmode mart and adzuna never enters co-occurrence
    wm_df = pd.read_csv(marts_dir / "mart_t2_workmode_by_country.csv")
    assert not wm_df["source_list"].astype(str).str.contains("himalayas").any()
    co_df = pd.read_csv(marts_dir / "mart_t2_tech_cooccurrence.csv")
    assert not co_df["source_list"].astype(str).str.contains("adzuna").any()

    # Render all 8 publication charts (PNG 300 DPI + SVG)
    rendered = _load_pipeline("08_render_charts.py").run_step(marts_dir, figures_dir)
    assert len(rendered) == 8
    expected_stems = {
        "01_dev_growth_base100",
        "02_global_layoffs_vs_vn_volume",
        "03_tech_rank_bump_2021_2026",
        "04_roles_structure_comparison",
        "05_seniority_gap_comparison",
        "06_tech_cooccurrence_heatmap",
        "07_workmode_trends_and_snapshot",
        "08_vn_geographic_concentration",
    }
    assert {png.stem for png, _ in rendered} == expected_stems
    for png_path, svg_path in rendered:
        assert png_path.exists() and png_path.stat().st_size > 5000
        assert svg_path.exists() and svg_path.stat().st_size > 2000
