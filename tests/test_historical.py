"""Unit tests for Track 1 open-data downloader and historical DataFrame loaders."""

import pandas as pd
import pytest

from crawlers import historical


class FakeResp:
    def __init__(self, content: bytes, status_code: int = 200):
        self.content = content
        self.status_code = status_code


def test_download_github_respects_raw_immutability(monkeypatch, tmp_path):
    calls = []

    def fake_get(url, headers=None, timeout=60):
        calls.append(url)
        return FakeResp(b"iso2_code,year,quarter,developers\nVN,2024,1,500000\n")

    monkeypatch.setattr(historical.requests, "get", fake_get)
    r1 = historical.download_github_innovation_graph(tmp_path)
    assert len(calls) == len(historical.GITHUB_FILES)
    assert all("downloaded" in v for v in r1.values())
    assert (tmp_path / "github_innovation_graph" / "download_meta.json").exists()

    # Re-running must NOT re-download or overwrite immutable files in 01_raw.
    r2 = historical.download_github_innovation_graph(tmp_path)
    assert len(calls) == len(historical.GITHUB_FILES)
    assert all(v == "exists" for v in r2.values())


def test_normalize_stackoverflow_strips_salary_and_ai_adoption_columns():
    raw_df = pd.DataFrame(
        {
            "ResponseId": [1, 2],
            "Country": ["Viet Nam", "United States of America"],
            "RemoteWork": ["Hybrid (some remote, some in-person)", "Remote"],
            "YearsCodePro": ["4", "8"],
            "DevType": ["Developer, back-end", "Data engineer"],
            "LanguageHaveWorkedWith": ["Python;SQL", "Python;TypeScript"],
            "ConvertedCompYearly": [25000, 180000],
            "CompTotal": [600000000, 180000],
            "AISelect": ["Yes", "Yes"],
            "AIThreat": ["No", "I'm not sure"],
        }
    )
    norm = historical.normalize_stackoverflow_year(raw_df, 2024)
    assert list(norm["country"]) == ["VN", "US"]
    assert list(norm["work_mode"]) == ["hybrid", "remote"]
    assert all("comp" not in c.lower() and "salary" not in c.lower() for c in norm.columns)
    assert all(not c.lower().startswith("ai") for c in norm.columns)


def test_load_github_indeed_layoffs_and_vn_history_provenance(tmp_path):
    gh_dir = tmp_path / "github_innovation_graph"
    gh_dir.mkdir(parents=True)
    (gh_dir / "developers.csv").write_text(
        "iso2_code,year,quarter,developers\nVN,2021,1,1000\nFR,2024,1,2000\nVN,2025,4,3000\n",
        encoding="utf-8",
    )
    gh_df = historical.load_github_developers(tmp_path)
    assert list(gh_df["country"]) == ["VN", "VN"]
    assert list(gh_df["year"]) == [2021, 2025]

    ind_dir = tmp_path / "indeed_hiring_lab"
    ind_dir.mkdir(parents=True)
    (ind_dir / "job_postings_by_sector_US.csv").write_text(
        "date,display_name,indeed_job_postings_index\n"
        "2023-06-01,Software Development,88.5\n"
        "2023-06-01,Nursing,120.1\n",
        encoding="utf-8",
    )
    ind_df = historical.load_indeed_software_index(tmp_path)
    assert len(ind_df) == 1
    assert ind_df.iloc[0]["country"] == "US"

    lay_dir = tmp_path / "layoffs_fyi"
    lay_dir.mkdir(parents=True)
    (lay_dir / "layoffs.csv").write_text(
        "company,country,date,total_laid_off\nAcme,United States,2023-02-15,500\n",
        encoding="utf-8",
    )
    lay_df = historical.load_layoffs_fyi(tmp_path)
    assert len(lay_df) == 1 and lay_df.iloc[0]["quarter"] == 1

    vn_dir = tmp_path / "vn_history"
    vn_dir.mkdir(parents=True)
    (vn_dir / "bad.csv").write_text("year,metric,value\n2024,devs,560000\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing required provenance columns"):
        historical.load_vn_history(tmp_path)
