"""Mock HTTP unit tests for all Phase 2 multi-market keyless & optional crawlers."""

import json

import pytest

import crawl
from crawlers import (
    ats_extra,
    cn_boards,
    de_arbeitsagentur,
    glints,
    jp_boards,
    kr_boards,
    optional_keyed,
    sg_mcf,
    sources,
    us_themuse,
    vietnamworks,
)
from crawlers.base import read_jsonl


class Reply:
    def __init__(self, data=None, *, status_code=200, text=""):
        self._data = data
        self.status_code = status_code
        self.text = text if text else (json.dumps(data) if data is not None else "")

    def json(self):
        return self._data


@pytest.fixture
def mock_http(monkeypatch, tmp_path):
    monkeypatch.setattr(sources, "DELAY", 0)
    monkeypatch.setenv("JOB_CRAWLER_HOME", str(tmp_path))
    calls = []

    def use(handler):
        def fake_request(method, url, **kwargs):
            calls.append((method, url, kwargs))
            return handler(method, url, kwargs)

        monkeypatch.setattr(sources.requests, "request", fake_request)
        return calls

    return use


def test_multilingual_it_title_from_yaml():
    positive = [
        "Lập trình viên Backend Java",
        "后端开发工程师",
        "バックエンドエンジニア",
        "백엔드 개발자",
        "SAP-Berater (m/w/d)",
        "Embedded Firmware Engineer",
        "Unity Game Developer",
        "SOC Analyst",
        "IT Business Analyst",
    ]
    assert all(sources.IT_TITLE.search(t) for t in positive)
    assert not any(sources.IT_TITLE.search(t) for t in ["Make it happen: Sales", "Sales Manager"])


def test_arbeitsagentur_fetches_v6_and_base64_v4_details(mock_http):
    def handler(method, url, kwargs):
        assert kwargs["headers"]["X-API-Key"] == "jobboerse-jobsuche"
        if "/pc/v6/jobs" in url:
            return Reply(
                {
                    "stellenangebote": [
                        {
                            "refnr": "10000-123456-S",
                            "titel": "Senior Backend Entwickler (m/w/d)",
                            "arbeitgeber": "Berlin Tech GmbH",
                            "arbeitsort": {
                                "ort": "München",
                                "region": "Bayern",
                                "land": "Deutschland",
                            },
                            "aktuelleVeroeffentlichungsdatum": "2026-12-10",
                        }
                    ]
                }
            )
        assert de_arbeitsagentur.encode_refnr("10000-123456-S") in url
        return Reply(
            {
                "stellenbeschreibung": "<p>Python, Docker, Homeoffice möglich.</p>",
                "homeoffice": True,
                "arbeitszeitmodelle": ["VOLLZEIT"],
            }
        )

    mock_http(handler)
    rows = list(de_arbeitsagentur.arbeitsagentur_fetch("DE", [], 5))
    assert len(rows) == 1
    assert rows[0]["country"] == "DE"
    assert rows[0]["work_model"] == "Remote"
    assert "Python" in rows[0]["description"]
    assert rows[0]["description_truncated"] is False


def test_arbeitsagentur_parses_live_v6_ergebnisliste_schema(mock_http):
    def handler(method, url, kwargs):
        if "/pc/v6/jobs" in url:
            return Reply(
                {
                    "ergebnisliste": [
                        {
                            "referenznummer": "10001-1004180254-S",
                            "stellenangebotsTitel": "Software Entwickler (m/w/d) C# / C++",
                            "firma": "Citema Group GmbH",
                            "stellenlokationen": [
                                {
                                    "adresse": {
                                        "ort": "München",
                                        "region": "BAYERN",
                                        "land": "DEUTSCHLAND",
                                    }
                                }
                            ],
                            "homeofficemoeglich": True,
                            "homeofficeprozent": 60,
                            "datumErsteVeroeffentlichung": "2026-12-18",
                            "arbeitszeitVollzeit": True,
                        }
                    ]
                }
            )
        assert de_arbeitsagentur.encode_refnr("10001-1004180254-S") in url
        return Reply(
            {
                "stellenangebotsBeschreibung": "<p>C# / C++ Entwicklung mit Docker.</p>",
                "homeofficemoeglich": True,
                "homeofficeprozent": 60,
            }
        )

    mock_http(handler)
    rows = list(de_arbeitsagentur.arbeitsagentur_fetch("DE", [], 5))
    assert len(rows) == 1
    assert rows[0]["company"] == "Citema Group GmbH"
    assert rows[0]["work_model"] == "Hybrid"
    assert "München" in rows[0]["location"]
    assert "Docker" in rows[0]["description"]
    assert rows[0]["description_truncated"] is False


def test_sg_mcf_parses_skills_levels_and_full_description(mock_http):
    mock_http(
        lambda m, u, kw: Reply(
            {
                "results": [
                    {
                        "uuid": "abc-123",
                        "title": "Senior Data Engineer",
                        "postedCompany": {"name": "SG FinTech"},
                        "address": {"districts": [{"location": "Central"}]},
                        "skills": [{"skill": "Python"}, {"skill": "SQL"}],
                        "positionLevels": [{"position": "Senior Executive"}],
                        "employmentTypes": [{"employmentType": "Full Time"}],
                        "metadata": {
                            "originalPostingDate": "2026-12-12",
                            "expiryDate": "2027-01-12",
                        },
                        "description": "<p>Build Spark pipelines on AWS.</p>",
                    }
                ]
            }
        )
    )
    rows = list(sg_mcf.sg_mcf_fetch("SG", [], 5))
    assert len(rows) == 1
    assert rows[0]["country"] == "SG"
    assert rows[0]["skills"] == ["Python", "SQL"]
    assert "Spark" in rows[0]["description"]


def test_glints_fetches_vn_and_sg(mock_http):
    mock_http(
        lambda m, u, kw: Reply(
            {
                "data": {
                    "searchJobs": {
                        "hasMore": False,
                        "jobsInPage": [
                            {
                                "id": "999",
                                "title": "Fullstack Engineer",
                                "workArrangementOption": "HYBRID",
                                "type": "FULL_TIME",
                                "createdAt": "2026-12-11T00:00:00Z",
                                "minYearsOfExperience": 2,
                                "maxYearsOfExperience": 4,
                                "company": {"name": "VN Startup"},
                                "city": {"name": "Ho Chi Minh City"},
                                "country": {"code": "VN", "name": "Vietnam"},
                                "skills": [{"skill": {"name": "TypeScript"}}],
                                "descriptionJsonString": "Build React and Node.js apps.",
                            }
                        ],
                    }
                }
            }
        )
    )
    rows = list(glints.glints_fetch("VN", ["fullstack"], 5))
    assert len(rows) == 1
    assert rows[0]["country"] == "VN"
    assert rows[0]["work_model"] == "Hybrid"
    assert rows[0]["experience_level"] == "2-4 years"


def test_themuse_extracts_levels_and_country(mock_http):
    mock_http(
        lambda m, u, kw: Reply(
            {
                "page_count": 1,
                "results": [
                    {
                        "name": "Staff Software Engineer",
                        "company": {"name": "US Cloud Co"},
                        "locations": [{"name": "Austin, TX"}],
                        "levels": [{"name": "Senior Level"}],
                        "publication_date": "2026-12-01T12:00:00Z",
                        "refs": {"landing_page": "https://themuse.com/jobs/1"},
                        "contents": "<p>Work with Go and Kubernetes.</p>",
                    }
                ],
            }
        )
    )
    rows = list(us_themuse.themuse_fetch("US", [], 1))
    assert len(rows) == 1
    assert rows[0]["country"] == "US"
    assert rows[0]["experience_level"] == "Senior Level"


def test_jp_boards_jsonld_and_expat_bias_tag(mock_http):
    ld = json.dumps(
        {
            "@type": "JobPosting",
            "title": "Senior Backend Engineer",
            "url": "/jobs/backend-1",
            "hiringOrganization": {"name": "Tokyo SaaS"},
            "jobLocation": {"address": {"addressLocality": "Shibuya", "addressRegion": "Tokyo"}},
            "jobLocationType": "TELECOMMUTE",
            "datePosted": "2026-12-14",
            "description": "<p>React経験者歓迎. Python & AWS.</p>",
        }
    )
    html_body = f'<html><head><script type="application/ld+json">{ld}</script></head></html>'
    mock_http(lambda m, u, kw: Reply(text=html_body))
    rows = list(jp_boards.jp_boards_fetch("JP", [], 1))
    assert len(rows) == 1
    assert rows[0]["country"] == "JP"
    assert rows[0]["work_model"] == "Remote"
    assert rows[0]["sector_tag"] == "english_expats_tech"


def test_kr_boards_falls_back_to_wanted_when_jumpit_blocked(mock_http):
    def handler(method, url, kwargs):
        if "jumpit" in url:
            return Reply({}, status_code=403)
        return Reply(
            {
                "data": [
                    {
                        "id": 42,
                        "position": "백엔드 개발자",
                        "company": {"name": "Pangyo Corp"},
                        "address": {"full_location": "경기도 성남시 판교"},
                        "is_remote": False,
                    }
                ]
            }
        )

    mock_http(handler)
    rows = list(kr_boards.kr_boards_fetch("KR", [], 5, fetch_details=False))
    assert len(rows) == 1
    assert rows[0]["country"] == "KR"
    assert rows[0]["role_type"] == "wanted"


def test_cn_boards_v2ex_and_eleduck_tag_niche_community(mock_http):
    def handler(method, url, kwargs):
        if "v2ex" in url:
            return Reply(
                [
                    {
                        "id": 1001,
                        "url": "https://www.v2ex.com/t/1001",
                        "title": "[杭州][远程] 招聘高级Python后端开发",
                        "content": "熟悉Python开发，使用PostgreSQL与Docker。",
                        "created": 1765756800,
                        "member": {"username": "hztech"},
                    }
                ]
            )
        return Reply({"posts": []})

    mock_http(handler)
    rows = list(cn_boards.cn_boards_fetch("CN", [], 5))
    assert len(rows) == 1
    assert rows[0]["country"] == "CN"
    assert "hangzhou" in rows[0]["location"].lower()
    assert rows[0]["work_model"] == "Remote"
    assert rows[0]["sector_tag"] == "niche_community"


def test_ats_extra_smartrecruiters_workable_recruitee(mock_http, monkeypatch):
    monkeypatch.setattr(
        ats_extra,
        "load_extra_boards",
        lambda: {"smartrecruiters": ["Visa"], "workable": ["holistics"], "recruitee": ["hotjar"]},
    )

    def handler(method, url, kwargs):
        if "smartrecruiters" in url and url.endswith("/sr1"):
            return Reply(
                {
                    "jobAd": {
                        "sections": {
                            "jobDescription": {"text": "<p>Build distributed Java services.</p>"},
                            "qualifications": {"text": "<p>Docker and Kubernetes.</p>"},
                        }
                    }
                }
            )
        if "smartrecruiters" in url:
            return Reply(
                {
                    "content": [
                        {
                            "id": "sr1",
                            "name": "Software Engineer",
                            "company": {"name": "Visa"},
                            "location": {"city": "Singapore", "country": "sg", "hybrid": True},
                            "releasedDate": "2026-12-10",
                        }
                    ]
                }
            )
        if "workable" in url:
            return Reply(
                {
                    "name": "Holistics",
                    "jobs": [
                        {
                            "title": "Backend Engineer",
                            "url": "https://apply.workable.com/holistics/j/1",
                            "city": "Ho Chi Minh City",
                            "country": "Vietnam",
                            "workplace": "hybrid",
                            "description": "<p>Ruby and SQL</p>",
                        }
                    ],
                }
            )
        return Reply(
            {
                "offers": [
                    {
                        "title": "DevOps Engineer",
                        "careers_url": "https://hotjar.recruitee.com/o/1",
                        "company_name": "Hotjar",
                        "location": "Berlin, Germany",
                        "country_code": "DE",
                        "remote": True,
                        "description": "<p>Kubernetes & AWS</p>",
                    }
                ]
            }
        )

    mock_http(handler)
    sr = list(ats_extra.smartrecruiters_fetch("SG", [], 5))
    wk = list(ats_extra.workable_fetch("VN", [], 5))
    rc = list(ats_extra.recruitee_fetch("DE", [], 5))
    assert len(sr) == 1 and sr[0]["country"] == "SG" and sr[0]["work_model"] == "Hybrid"
    assert len(wk) == 1 and wk[0]["country"] == "VN" and wk[0]["work_model"] == "Hybrid"
    assert len(rc) == 1 and rc[0]["country"] == "DE" and rc[0]["work_model"] == "Remote"


def test_optional_keyed_skip_without_keys_and_usajobs_sector_tag(mock_http, monkeypatch):
    monkeypatch.delenv("REED_API_KEY", raising=False)
    monkeypatch.delenv("USAJOBS_API_KEY", raising=False)
    monkeypatch.delenv("USAJOBS_USER_AGENT", raising=False)
    assert optional_keyed.gb_reed_targets(["GB"])[0] == []
    assert optional_keyed.us_usajobs_targets(["US"])[0] == []

    monkeypatch.setenv("USAJOBS_API_KEY", "SECRET_KEY")
    monkeypatch.setenv("USAJOBS_USER_AGENT", "student@example.edu")
    mock_http(
        lambda m, u, kw: Reply(
            {
                "SearchResult": {
                    "SearchResultItems": [
                        {
                            "MatchedObjectDescriptor": {
                                "PositionURI": "https://usajobs.gov/job/1",
                                "PositionTitle": "IT Specialist (SYSADMIN)",
                                "OrganizationName": "GSA",
                                "PositionLocationDisplay": "Washington, DC",
                                "PublicationStartDate": "2026-12-01",
                                "UserArea": {"Details": {"JobSummary": "Manage federal servers."}},
                            }
                        }
                    ]
                }
            }
        )
    )
    rows = list(optional_keyed.us_usajobs_fetch("US", [], 5))
    assert len(rows) == 1
    assert rows[0]["sector_tag"] == "public_sector"


def test_write_rows_stamps_run_id_and_scraped_at_and_vietnamworks_posted_at(tmp_path):
    out = tmp_path / "test.jsonl"
    crawl.write_rows(out, [{"job_url": "https://a/1", "title": "Dev"}], run_id="20261218_120000")
    rows = read_jsonl(out)
    assert rows[0]["run_id"] == "20261218_120000"
    assert rows[0]["scraped_at"].endswith("Z")

    vnw = vietnamworks.parse_job(
        {
            "jobUrl": "https://vietnamworks.com/1",
            "jobTitle": "Java Dev",
            "companyName": "Acme",
            "onlineOnText": "2 ngày trước",
            "jobDescription": "<p>Java</p>",
            "jobRequirement": "<p>Spring Boot</p>",
        }
    )
    assert vnw["posted_at"] == "2 ngày trước"
    assert "Spring Boot" in vnw["description"]
