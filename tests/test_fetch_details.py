"""Unit tests for Phase 2 Vietnamese job-board detail enrichment and resume cache."""

from bs4 import BeautifulSoup

from crawlers import fetch_details
from crawlers.base import read_jsonl, write_jsonl


def test_parsers_extract_full_descriptions_for_vn_boards():
    itviec_html = """
    <section class="job-content">
      <div class="paragraph">Build Python microservices with PostgreSQL and Docker.</div>
      <span class="work-mode">Hybrid</span>
      <time datetime="2026-12-15T08:00:00Z"></time>
      <a class="itag">Python</a><a class="itag">Docker</a>
    </section>
    """
    itv = fetch_details.parse_itviec_detail(BeautifulSoup(itviec_html, "html.parser"))
    assert "PostgreSQL" in itv["description"]
    assert itv["work_model"] == "Hybrid"
    assert itv["date_posted"] == "2026-12-15"
    assert itv["skills"] == ["Python", "Docker"]

    topcv_html = """
    <div class="job-description__item--content">Phát triển hệ thống Java Spring Boot, làm việc Hybrid.</div>
    <div id="job-detail-info-experience">
      <div class="job-detail__info--section-content-value">3 năm</div>
    </div>
    """
    tcv = fetch_details.parse_topcv_detail(BeautifulSoup(topcv_html, "html.parser"))
    assert "Spring Boot" in tcv["description"]
    assert tcv["experience_level"] == "3 năm"
    assert tcv["work_model"] == "Hybrid"

    topdev_html = """
    <div id="JobDescription">Senior React & TypeScript engineer with 4+ years experience.</div>
    <span class="skill-tag">React</span>
    """
    tdv = fetch_details.parse_topdev_detail(BeautifulSoup(topdev_html, "html.parser"))
    assert "TypeScript" in tdv["description"]
    assert tdv["experience_level"] == "4+ years"
    assert tdv["skills"] == ["React"]


def test_detect_anti_bot_block():
    assert fetch_details.detect_anti_bot_block("<html>ok</html>", 200) is None
    assert fetch_details.detect_anti_bot_block("", 403) is not None
    assert fetch_details.detect_anti_bot_block("", 429) is not None
    assert (
        fetch_details.detect_anti_bot_block("<title>Just a moment...</title>cf-turnstile", 200)
        is not None
    )


def test_enrich_listings_uses_resume_cache_and_keeps_raw_immutable(tmp_path):
    listing_path = tmp_path / "itviec-VN.jsonl"
    enriched_path = tmp_path / "itviec-VN-details.jsonl"
    cache_path = tmp_path / "detail_cache.jsonl"

    write_jsonl(
        listing_path,
        [
            {"site": "itviec", "job_url": "https://itviec.com/jobs/1", "title": "Backend"},
            {"site": "itviec", "job_url": "https://itviec.com/jobs/2", "title": "Frontend"},
        ],
        run_id="20261218_100000",
    )
    original_raw = listing_path.read_text(encoding="utf-8")

    calls = []

    def fake_fetch(url: str):
        calls.append(url)
        return (
            200,
            f"<section class='job-content'><div class='paragraph'>Full JD for {url}</div></section>",
        )

    opts = fetch_details.DetailFetchOptions(
        cache_path=cache_path,
        delay_range=(0.0, 0.0),
        run_id="20261218_100000",
    )
    s1 = fetch_details.enrich_listings("itviec", listing_path, enriched_path, fake_fetch, opts)
    assert s1.fetched_ok == 2 and s1.skipped_cached == 0 and not s1.blocked
    assert listing_path.read_text(encoding="utf-8") == original_raw  # 01_raw untouched

    # Second run must hit resume cache and make ZERO network calls.
    s2 = fetch_details.enrich_listings("itviec", listing_path, enriched_path, fake_fetch, opts)
    assert len(calls) == 2
    assert s2.skipped_cached == 2 and s2.fetched_ok == 0
    rows = read_jsonl(enriched_path)
    assert all("Full JD for" in r["description"] for r in rows)


def test_enrich_listings_halts_and_logs_on_cloudflare_block(tmp_path):
    listing_path = tmp_path / "topcv-VN.jsonl"
    enriched_path = tmp_path / "topcv-VN-details.jsonl"
    cache_path = tmp_path / "cache.jsonl"
    issues_path = tmp_path / "source_issues.md"

    write_jsonl(
        listing_path,
        [
            {"site": "topcv", "job_url": "https://topcv.vn/1", "title": "Dev 1"},
            {"site": "topcv", "job_url": "https://topcv.vn/2", "title": "Dev 2"},
        ],
    )

    calls = []

    def blocked_fetch(url: str):
        calls.append(url)
        return 403, "Attention Required! | Cloudflare"

    opts = fetch_details.DetailFetchOptions(
        cache_path=cache_path,
        delay_range=(0.0, 0.0),
        issues_path=issues_path,
    )
    summary = fetch_details.enrich_listings(
        "topcv", listing_path, enriched_path, blocked_fetch, opts
    )
    assert summary.blocked is True
    assert len(calls) == 1  # stops immediately, does not hammer the blocked site
    assert issues_path.exists()
    assert "blocked" in issues_path.read_text(encoding="utf-8")
