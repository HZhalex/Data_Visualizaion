"""Integrity and Data Contract tests for all Phase 1 configuration files."""

from pathlib import Path

import yaml

from configs import viz_style

ROOT = Path(__file__).resolve().parent.parent
CONFIGS_DIR = ROOT / "configs"

EXPECTED_YAML_FILES = {
    "countries_benchmark.yaml",
    "sources_registry.yaml",
    "so_schema_map.yaml",
    "it_filter_rules.yaml",
    "taxonomy_roles.yaml",
    "taxonomy_skills.yaml",
    "taxonomy_seniority.yaml",
    "labels_vi.yaml",
    "canary_ids.yaml",
}


def load_yaml(name: str) -> dict:
    path = CONFIGS_DIR / name
    assert path.exists(), f"Missing config file: {name}"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def test_all_expected_yaml_configs_exist_and_parse():
    found = {p.name for p in CONFIGS_DIR.glob("*.yaml")}
    assert EXPECTED_YAML_FILES.issubset(found)
    for name in sorted(EXPECTED_YAML_FILES):
        assert load_yaml(name)


def test_countries_and_labels_vi_align():
    bench = load_yaml("countries_benchmark.yaml")
    labels = load_yaml("labels_vi.yaml")
    expected_codes = {"VN", "SG", "CN", "JP", "KR", "IN", "AU", "US", "DE", "GB"}
    assert set(bench["countries"]) == expected_codes
    assert set(labels["countries"]) == expected_codes
    assert bench["scope"]["excluded_metrics"] == ["salary", "ai_adoption"]


def test_roles_and_seniority_align_with_labels_vi():
    roles = load_yaml("taxonomy_roles.yaml")
    seniority = load_yaml("taxonomy_seniority.yaml")
    labels = load_yaml("labels_vi.yaml")

    assert len(roles["evaluation_order"]) == 14
    assert set(roles["evaluation_order"]) == set(roles["roles"])
    all_role_keys = set(roles["roles"]) | {roles["default_role"]}
    assert all_role_keys == set(labels["roles"])

    all_sen_keys = set(seniority["seniority"]["levels"]) | {seniority["seniority"]["default"]}
    assert all_sen_keys == set(labels["seniority"])

    all_wm_keys = set(seniority["work_mode"]["modes"]) | {seniority["work_mode"]["default"]}
    assert all_wm_keys == set(labels["work_mode"])


def test_sources_registry_enforces_remote_only_and_keyless_tier1():
    reg = load_yaml("sources_registry.yaml")
    t2 = reg["track2_job_postings"]
    for remote_src in ("jobicy", "himalayas", "remoteok", "remotive"):
        assert t2[remote_src]["is_remote_only_source"] is True
    for src_id, meta in t2.items():
        if meta["priority_tier"] == 1:
            assert meta["requires_api_key"] is False, f"Tier 1 source must be keyless: {src_id}"
    assert t2["us_usajobs"]["sector_tag"] == "public_sector"


def test_skills_banned_bare_tokens_not_matched_bare():
    skills = load_yaml("taxonomy_skills.yaml")
    banned = set(skills["matching_rules"]["banned_bare_tokens"])
    for tech, spec in skills["technologies"].items():
        for pat in spec["patterns"]:
            assert pat.lower() not in banned, f"Bare banned token '{pat}' in {tech}"


def test_canary_samples_cover_six_languages_and_count():
    canary = load_yaml("canary_ids.yaml")
    items = canary["canaries"]
    assert 25 <= len(items) <= 30
    assert len(items) == canary["expected_count"]
    langs = {item["language"] for item in items}
    assert {"en", "vi", "zh", "ja", "ko", "de"}.issubset(langs)


def test_viz_style_vietnam_highlight_and_imports():
    viz_style.apply_pub_style()
    assert viz_style.country_color("VN") == viz_style.VN_COLOR
    assert viz_style.country_color("US") != viz_style.VN_COLOR
