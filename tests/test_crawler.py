import argparse
import os
import unicodedata
from pathlib import Path

import pytest
import requests
from bs4 import BeautifulSoup

import crawl
from crawlers import countries, sources
from crawlers.linkedin import parse_jobs


@pytest.mark.parametrize(
    "text, code",
    [
        ("Anh", "GB"),
        ("Mỹ", "US"),
        ("Thái", "TH"),
        ("thai lan", "TH"),
        ("uk", "GB"),
        ("duc", "DE"),
        (unicodedata.normalize("NFD", "Đức"), "DE"),
        ("Áo", "AT"),
        ("AO", "AO"),
        ("MY", "MY"),
        ("Thụy Sỹ", "CH"),
        ("Việt Nam", "VN"),
    ],
)
def test_resolve_country(text, code):
    assert countries.resolve(text) == code


def test_ambiguous_and_unknown_country():
    with pytest.raises(ValueError, match="nhiều nước"):
        countries.resolve("my")
    with pytest.raises(ValueError, match="Không nhận ra"):
        countries.resolve("xyz")


def test_selection():
    assert countries.parse_selection("tất cả") is None
    assert countries.parse_selection("Anh, uk; Mỹ") == ["GB", "US"]
    assert countries.detect("San Francisco, CA") == set()
    assert countries.detect("UK,  USA") == {"GB", "US"}
    assert "TH" in countries.search("thai")


def test_it_title_filter():
    wanted = ["Softwareentwickler (m/w/d)", "IT Administrator", "Senior Data Engineer"]
    assert all(sources.IT_TITLE.search(t) for t in wanted)
    assert not any(sources.IT_TITLE.search(t) for t in ["Make it happen: Sales", "Sales Manager"])


class Reply:
    def __init__(self, data, status=200):
        self.data, self.status_code = data, status

    def json(self):
        return self.data


@pytest.fixture
def api(monkeypatch, tmp_path):
    """No real network and no real keys."""
    monkeypatch.setattr(sources, "DELAY", 0)
    monkeypatch.setenv("JOB_CRAWLER_HOME", str(tmp_path))
    for name in ("ADZUNA_APP_ID", "ADZUNA_APP_KEY", "JOOBLE_API_KEY_TH"):
        monkeypatch.setenv(name, "SECRET")

    def use(handler):
        monkeypatch.setattr(sources.requests, "request", handler)

    return use


def test_limit_is_shared_between_queries(api):
    api(
        lambda m, u, **kw: Reply(
            {
                "jobs": [
                    {"link": f"{kw['json']['keywords']}|{kw['json']['page']}|{i}"}
                    for i in range(20)
                ]
            }
        )
    )
    rows = list(sources.jooble_fetch("TH", [], 60))
    assert len(rows) == 60
    assert len({r["job_url"].split("|")[0] for r in rows}) == len(sources.JOOBLE_QUERIES)


def test_rate_limit_ends_the_source(api, tmp_path):
    api(lambda *a, **k: Reply({}, 429))
    report = []
    crawl.run_api("adzuna", ["GB", "US"], [], 5, tmp_path, report)
    assert len(report) == 1 and report[0][3].startswith("429")


def test_network_error_does_not_leak_keys(api, tmp_path):
    def broken(method, url, **kwargs):
        raise requests.ConnectionError(url + str(kwargs))

    api(broken)
    report = []
    crawl.run_api("jooble", ["TH"], [], 5, tmp_path, report)
    assert "SECRET" not in str(report)


def test_stopping_keeps_what_was_fetched(api, tmp_path):
    pages = iter([Reply({"jobs": [{"link": "a"}]})])

    def then_stop(*args, **kwargs):
        try:
            return next(pages)
        except StopIteration:
            raise KeyboardInterrupt from None

    api(then_stop)
    report = []
    with pytest.raises(KeyboardInterrupt):
        crawl.run_api("jooble", ["TH"], ["python"], 0, tmp_path, report)
    assert (tmp_path / "jooble-TH.jsonl").read_text().count("\n") == 1


def test_save_keys_keeps_other_lines(monkeypatch, tmp_path):
    monkeypatch.setenv("JOB_CRAWLER_HOME", str(tmp_path))
    envfile = tmp_path / "data" / ".env.local"
    envfile.parent.mkdir()
    envfile.write_text("OTHER=1\nADZUNA_APP_ID=old\n")
    sources.set_keys({"ADZUNA_APP_ID": "new", "ADZUNA_APP_KEY": "  "})
    assert envfile.read_text() == "OTHER=1\nADZUNA_APP_ID=new\n"
    if os.name != "nt":
        assert envfile.stat().st_mode & 0o777 == 0o600
    with pytest.raises(ValueError):
        sources.set_keys({"X": "a\nY=b"})


def test_linkedin_logged_out_card():
    html = """<div class="job-search-card">
      <a class="base-card__full-link"
         href="https://th.linkedin.com/jobs/view/back-end-at-coda-4358960883?x=1">
        <span class="sr-only">Back End Engineer</span></a>
      <h4 class="base-search-card__subtitle">Coda</h4>
      <span class="job-search-card__location">Bangkok, Thailand</span></div>"""
    row = parse_jobs(BeautifulSoup(html, "html.parser"))[0]
    assert row["company"] == "Coda"
    assert row["job_url"] == "https://www.linkedin.com/jobs/view/4358960883"


@pytest.mark.parametrize("name", crawl.VN_BOARDS)
def test_board_only_gets_flags_it_accepts(name, tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(crawl, "run_module", lambda cmd, interactive: seen.append(cmd) or 0)
    args = argparse.Namespace(headless=True, limit=3, keywords=[], fields=None)
    crawl.run_board(name, args, tmp_path, crawl.Report(tmp_path / "last-run.json"))
    source = Path(crawl.__file__).parent / "crawlers" / f"{name}.py"
    flags = [part for part in seen[0] if part.startswith("--")]
    assert all(f'"{flag}"' in source.read_text() for flag in flags)


@pytest.mark.parametrize(
    "outcome, status", [(1, "lỗi (mã thoát 1)"), (KeyboardInterrupt, "đã dừng")]
)
def test_board_keeps_what_it_got_when_it_fails_or_is_stopped(
    outcome, status, tmp_path, monkeypatch
):
    (tmp_path / "itviec.jsonl").write_text('{"job_url": "old"}\n')

    def half_a_run(cmd, interactive):
        part = Path(cmd[cmd.index("--out") + 1])
        part.write_text('{"job_url": "new1"}\n{"job_url": "new2"}\n{"job_url": "cut')
        if outcome is KeyboardInterrupt:
            raise KeyboardInterrupt
        return outcome

    monkeypatch.setattr(crawl, "run_module", half_a_run)
    args = argparse.Namespace(headless=False, limit=0, keywords=[], fields=None)
    report = []
    if outcome is KeyboardInterrupt:
        with pytest.raises(KeyboardInterrupt):
            crawl.run_board("itviec", args, tmp_path, report)
    else:
        crawl.run_board("itviec", args, tmp_path, report)
    assert report == [("itviec", "VN", 2, status)]
    saved = (tmp_path / "itviec.jsonl").read_text()
    assert all(url in saved for url in ("old", "new1", "new2")) and "cut" not in saved
    assert not (tmp_path / "itviec.jsonl.part").exists()
