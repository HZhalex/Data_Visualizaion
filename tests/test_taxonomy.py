"""Unit tests for CJK-safe technology lookarounds, 14 role families, and 6-language taxonomies."""

import pytest

from processing.clean import parse_posted_date
from processing.it_filter import classify_it_status
from processing.taxonomy import (
    classify_role_family,
    classify_seniority,
    classify_work_mode,
    extract_technologies,
)


def test_cjk_joined_text_extracts_latin_technologies_without_word_boundary_bug():
    assert extract_technologies("高级后端", "熟悉Python开发与Django框架，使用MySQL和Redis") == [
        "Django",
        "MySQL",
        "Python",
        "Redis",
    ]
    assert extract_technologies("フロントエンド", "React経験者、TypeScript・Next.js実務") == [
        "Next.js",
        "React",
        "TypeScript",
    ]
    assert extract_technologies("백엔드 개발자", "Java/Spring Boot 및 Kafka 경험") == [
        "Java",
        "Kafka",
        "Spring Boot",
    ]


def test_technology_collision_and_banned_bare_word_traps():
    # JavaScript must NOT false-match Java
    js_tech = extract_technologies("Fullstack", "JavaScript, TypeScript, React, Node.js")
    assert "JavaScript" in js_tech
    assert "Java" not in js_tech

    # C# / .NET must NOT false-match bare C, C++, or bare SQL (when only SQL Server appears)
    cs_tech = extract_technologies("Backend", "Build APIs in C# and .NET with SQL Server.")
    assert set(cs_tech) == {"C#", ".NET", "SQL Server"}

    # Sentence-ending punctuation must NOT block technology extraction
    assert extract_technologies("DevOps", "We deploy with Docker, AWS. Extensions in ABAP.") == [
        "ABAP",
        "AWS",
        "Docker",
    ]

    # C++ must NOT false-match bare C or C#
    cpp_tech = extract_technologies("Game Dev", "C++ and Unreal Engine gameplay programming")
    assert cpp_tech == ["C++", "Unreal Engine"]

    # Banned bare words (go, r, c, swift, spring, spark) must NOT false-match prose
    prose = "We go fast, spring into action, spark joy, deliver swift feedback in section c or r."
    assert extract_technologies("Data Engineer", prose) == []

    # Disambiguated forms MUST match cleanly
    disambig = "Golang, Spring Boot, Apache Spark, PySpark, R programming, SwiftUI, Embedded C"
    found = extract_technologies("Platform", disambig)
    assert {"Go", "Spring Boot", "Apache Spark", "R", "Swift", "C"}.issubset(set(found))


@pytest.mark.parametrize(
    "title, expected_role",
    [
        ("Senior Backend Engineer", "backend"),
        ("后端开发工程师", "backend"),
        ("백엔드 개발자", "backend"),
        ("フロントエンドエンジニア", "frontend"),
        ("Full-Stack Software Engineer", "fullstack"),
        ("Flutter Mobile Developer", "mobile"),
        ("Senior Data Engineer", "data"),
        ("Staff Machine Learning Engineer", "ai_ml"),
        ("Site Reliability Engineer (SRE)", "devops_cloud"),
        ("Kiểm thử phần mềm (QA Automation)", "qa_test"),
        ("Application Security Engineer (AppSec)", "security"),
        ("組込みソフトウェアエンジニア", "embedded_iot"),
        ("SAP-Berater (m/w/d)", "erp_consulting"),
        ("Fachinformatiker IT-Support", "it_support_infra"),
        ("시니어 게임 개발 클라이언트", "game"),
        ("IT Business Analyst / Product Owner", "ba_pm_product"),
        ("Software Engineer", "software_other"),
    ],
)
def test_all_14_role_families_plus_software_other_multilingual(title, expected_role):
    assert classify_role_family(title) == expected_role


@pytest.mark.parametrize(
    "title, exp_raw, desc, expected_seniority",
    [
        ("Thực tập sinh Backend", None, None, "intern"),
        ("Werkstudent Informatik", None, None, "intern"),
        ("应届生后端开发", None, None, "fresher"),
        ("新卒ソフトウェアエンジニア", None, None, "fresher"),
        ("신입 백엔드 개발자", None, None, "fresher"),
        ("Junior Mobile Developer", None, None, "junior"),
        ("Mid-Level Full-Stack Engineer", None, None, "mid"),
        ("高级后端工程师", None, None, "senior"),
        ("시니어 개발자", None, None, "senior"),
        ("Tech Lead / Engineering Manager", None, None, "lead_manager"),
        ("Software Engineer", "3-4 years", None, "mid"),
        ("Backend Developer", None, "Yêu cầu tối thiểu 6 năm kinh nghiệm.", "senior"),
        ("Software Engineer", None, None, "unspecified"),
    ],
)
def test_seniority_six_languages_and_years_fallback(title, exp_raw, desc, expected_seniority):
    assert classify_seniority(title, exp_raw, desc) == expected_seniority


@pytest.mark.parametrize(
    "wm_raw, title, loc, desc, expected_mode",
    [
        ("フルリモート", None, None, None, "remote"),
        (None, None, "远程", None, "remote"),
        (None, None, None, "Flexible Homeoffice möglich.", "remote"),
        ("재택근무", None, None, None, "remote"),
        ("hybrides Arbeiten", None, None, None, "hybrid"),
        ("하이브리드", None, None, None, "hybrid"),
        (None, None, None, "Work 3 days remote and 2 days on-site.", "hybrid"),
        ("Tại văn phòng", None, None, None, "onsite"),
        ("出社", None, None, None, "onsite"),
        ("출근", None, None, None, "onsite"),
        (None, "Software Engineer", "Berlin", "Great team.", "unspecified"),
    ],
)
def test_work_mode_six_languages(wm_raw, title, loc, desc, expected_mode):
    assert classify_work_mode(wm_raw, title, loc, desc) == expected_mode


def test_it_filter_three_classes_multilingual():
    assert classify_it_status("Senior Backend Engineer") == "it_confirmed"
    assert classify_it_status("Lập trình viên Python") == "it_confirmed"
    assert classify_it_status("Chuyên viên Tuyển dụng Nhân sự") == "non_it"
    assert classify_it_status("Make it happen: Sales Manager") == "non_it"
    assert classify_it_status("区域销售经理") == "non_it"
    assert (
        classify_it_status("Product Manager", "Query metrics in SQL, Tableau, and GraphQL.")
        == "it_confirmed"
    )
    assert classify_it_status("Business Consultant", "Executive strategy workshops.") == "ambiguous"


def test_parse_posted_date_relative_multilingual():
    anchor = "2026-12-18T10:00:00Z"
    assert parse_posted_date("2026-12-15T08:00:00Z", None, anchor) == "2026-12-15"
    assert parse_posted_date(None, "2 ngày trước", anchor) == "2026-12-16"
    assert parse_posted_date(None, "hôm qua", anchor) == "2026-12-17"
    assert parse_posted_date(None, "2 weeks ago", anchor) == "2026-12-04"
    assert parse_posted_date(None, "今日", anchor) == "2026-12-18"
