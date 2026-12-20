"""The sources that need no key. Responses are made up in the shape each API sends."""

import time

import pytest

import crawl
from crawlers import companies, sources
from crawlers.places import countries_in


@pytest.mark.parametrize(
    "text, expected",
    [
        ("London", {"GB"}),
        ("Bengaluru", {"IN"}),
        ("Bangkok", {"TH"}),
        ("Seoul, South Korea", {"KR"}),
        ("San Francisco, CA | New York City, NY", {"US"}),
        ("Cambridge, MA", {"US"}),
        ("Dublin, CA", {"US"}),
        ("Berlin, DE", {"DE"}),
        ("Toronto, CA", {"CA"}),
        ("Atlanta, Georgia", {"US"}),
        ("Tbilisi, Georgia", {"GE"}),
        ("Remote - US", {"US"}),
        ("US-Remote", {"US"}),
        ("Remote, Canada; Remote, United States of America", {"CA", "US"}),
        ("Ho Chi Minh City", {"VN"}),
        ("Singapore / Jakarta", {"SG", "ID"}),
        ("Ontario, CAN", {"CA"}),
        ("British Columbia; Ontario", {"CA"}),
        ("United States of America", {"US"}),
        ("Hybrid", set()),
        ("Home based - EMEA", set()),
        ("Asia", set()),
        (None, set()),
    ],
)
def test_location_to_country(text, expected):
    assert countries_in(text) == expected


class Reply:
    status_code = 200

    def __init__(self, data):
        self.data = data

    def json(self):
        return self.data


@pytest.fixture
def api(monkeypatch, tmp_path):
    monkeypatch.setattr(sources, "DELAY", 0)
    monkeypatch.setenv("JOB_CRAWLER_HOME", str(tmp_path))
    monkeypatch.setattr(sources, "_board_cache", {})
    sources.remoteok_jobs.cache_clear()
    sources.arbeitnow_page.cache_clear()
    calls = []

    def use(handler):
        def request(method, url, **kwargs):
            calls.append((url, kwargs.get("params")))
            return handler(url, kwargs.get("params"))

        monkeypatch.setattr(sources.requests, "request", request)
        return calls

    yield use
    sources.remoteok_jobs.cache_clear()


def test_jobtech_goes_past_the_paging_limit_by_date(api):
    def hits(url, params):
        old = "published-before" in params
        count = 100 if not old else 7
        return Reply(
            {
                "hits": [
                    {
                        "webpage_url": f"https://a/{old}-{params['offset'] + i}",
                        "headline": "Utvecklare",
                        "publication_date": "2026-01-01T10:00:00",
                        "employer": {"name": "Acme"},
                        "description": {"text": "text"},
                    }
                    for i in range(count)
                ]
            }
        )

    calls = api(hits)
    rows = list(sources.jobtech_fetch("SE", [], 0))
    assert max(p["offset"] for _, p in calls) == 2000  # never asks past it
    assert calls[-1][1]["published-before"] == "2026-01-01T10:00:00"
    assert len(rows) == 2100 + 7
    assert rows[0]["country"] == "SE" and rows[0]["description"] == "text"
    assert len(list(sources.jobtech_fetch("SE", [], 5))) == 5


def test_himalayas_skips_expired_and_never_asks_for_page_two(api):
    now = int(time.time())
    job = {
        "title": "Developer",
        "parentCategories": ["Developer"],
        "companyName": "A",
        "locationRestrictions": ["Vietnam"],
        "pubDate": now,
    }
    calls = api(
        lambda u, p: Reply(
            {
                "jobs": [
                    {**job, "guid": "https://h/live", "expiryDate": now + 86400},
                    {**job, "guid": "https://h/old", "expiryDate": now - 86400},
                    {**job, "guid": "https://h/anywhere", "locationRestrictions": []},
                ]
            }
        )
    )
    rows = list(sources.himalayas_fetch("VN", [], 100))
    assert {r["job_url"] for r in rows} == {"https://h/live"}
    assert rows[0]["open_to_countries"] == 1
    assert all("page" not in p and p["country"] == "VN" for _, p in calls)


def test_expired_rows_are_not_kept_in_files(tmp_path):
    path = tmp_path / "x.jsonl"
    crawl.write_rows(path, [{"job_url": "a", "expires": "2000-01-01"}, {"job_url": "b"}])
    assert '"a"' not in path.read_text() and '"b"' in path.read_text()


def test_arbeitnow_country_comes_from_the_ad_not_the_feed(api):
    ad = {"title": "Software Developer", "tags": []}
    calls = api(
        lambda u, p: Reply(
            {
                "data": [
                    {**ad, "url": "https://www.arbeitnow.com/jobs/1", "location": "Magdeburg"},
                    {**ad, "url": "https://www.arbeitnow.co.uk/jobs/2", "location": ""},
                    {**ad, "url": "https://www.arbeitnow.nl/jobs/3", "location": "Schiphol-Rijk"},
                    {**ad, "url": "https://www.arbeitnow.com/jobs/4", "location": "Vienna"},
                ]
                if p["page"] == 1
                else []
            }
        )
    )
    rows = list(sources.arbeitnow_fetch(None, [], 0))
    assert [r["country"] for r in rows] == ["DE", "GB", "NL", "AT"]
    assert [r["job_url"][-1] for r in sources.arbeitnow_fetch("GB", [], 0)] == ["2"]
    assert [r["job_url"][-1] for r in sources.arbeitnow_fetch("DE", [], 0)] == ["1"]
    assert len(calls) == 1  # one walk serves every country


def test_remoteok_skips_the_notice_and_zero_salary(api):
    api(
        lambda u, p: Reply(
            [
                {"legal": "terms"},
                {
                    "position": "Backend Developer",
                    "company": "A &amp; B",
                    "url": "https://r/1",
                    "location": "Remote - US",
                    "salary_min": 0,
                    "salary_max": 0,
                },
                {"position": "Sales Lead", "url": "https://r/2"},
            ]
        )
    )
    rows = list(sources.remoteok_fetch(None, [], 100))
    assert [(r["company"], r["country"], r["salary"]) for r in rows] == [("A & B", "US", None)]


def boards(url, params):
    if "greenhouse" in url:
        board = url.split("/boards/")[1].split("/")[0]
        return Reply(
            {
                "jobs": [
                    {
                        "absolute_url": f"https://g/{board}/{i}",
                        "title": "Software Engineer",
                        "company_name": board,
                        "location": {"name": "Bangkok"},
                        "content": "&lt;p&gt;Build &amp;amp; ship&lt;/p&gt;",
                    }
                    for i in range(30)
                ]
            }
        )
    if "lever" in url:
        return Reply(
            [
                {
                    "hostedUrl": "https://l/1",
                    "text": "Data Engineer",
                    "country": "VN",
                    "categories": {"location": "Asia"},
                    "descriptionPlain": "d",
                    "lists": [{"text": "Need", "content": "<li>SQL</li>"}],
                }
            ]
        )
    return Reply(
        {
            "jobs": [
                {
                    "jobUrl": "https://s/1",
                    "title": "QA Engineer",
                    "location": "Remote",
                    "address": {"postalAddress": {"addressCountry": "Thailand"}},
                    "isRemote": True,
                },
                {"jobUrl": "https://s/hidden", "title": "QA Engineer", "isListed": False},
            ]
        }
    )


def test_company_boards(api, monkeypatch):
    monkeypatch.setattr(
        companies, "BOARDS", {"greenhouse": "one two", "lever": "three", "ashby": "four"}
    )
    calls = api(boards)
    thai = list(sources.companies_fetch("TH", [], 0))
    assert len(thai) == 61 and all(r["country"] == "TH" for r in thai)
    # A limit takes from every company in turn, not all from the first one.
    assert {r["company"] for r in thai[:3]} == {"one", "two", "Four"}
    assert thai[0]["description"] == "Build & ship"
    vietnam = list(sources.companies_fetch("VN", [], 0))
    assert [(r["site"], r["description"]) for r in vietnam] == [("lever", "d\n\nNeed\nSQL")]
    assert len(calls) == 4  # the second country reuses the downloads


def test_stopping_during_company_boards_keeps_rows(api, monkeypatch, tmp_path):
    monkeypatch.setattr(companies, "BOARDS", {"greenhouse": "one two", "lever": "", "ashby": ""})

    def interrupt_on_second(url, params):
        if "/two/" in url:
            raise KeyboardInterrupt
        return boards(url, params)

    api(interrupt_on_second)
    report = []
    with pytest.raises(KeyboardInterrupt):
        crawl.run_api("companies", ["TH"], [], 10, tmp_path, report)
    assert report == [("companies", "TH", 10, "đã dừng")]
    assert len((tmp_path / "companies-TH.jsonl").read_text().splitlines()) == 10


def test_own_company_list_is_checked(monkeypatch, tmp_path):
    monkeypatch.setenv("JOB_CRAWLER_HOME", str(tmp_path))
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "companies.txt").write_text(
        "greenhouse:mine\n# note\nlever:../../etc\nother:x\ngreenhouse:agoda\n"
    )
    boards_found = companies.board_list()
    assert ("greenhouse", "mine") in boards_found
    assert boards_found.count(("greenhouse", "agoda")) == 1
    assert not any(".." in name or platform == "other" for platform, name in boards_found)


@pytest.mark.parametrize(
    "location, expected", [("Hybrid", {"US"}), ("North America; Europe", set()), ("London", {"GB"})]
)
def test_office_is_used_only_when_the_location_names_no_place(location, expected):
    job = {"location": {"name": location}, "offices": [{"location": "Austin, TX"}], "title": "x"}
    found, _ = next(sources.greenhouse_jobs("acme", {"jobs": [job]}))
    assert found == expected


def status_reply(status, data=None):
    reply = Reply(data or {})
    reply.status_code = status
    return reply


def test_busy_server_is_retried_then_succeeds(api, monkeypatch):
    monkeypatch.setattr(sources, "RETRY_WAITS", (0, 0))
    replies = iter([status_reply(503), status_reply(503), status_reply(200, {"results": []})])
    calls = api(lambda url, params: next(replies))
    assert sources.request_json("GET", "https://example.test/x") == {"results": []}
    assert len(calls) == 3


def test_busy_server_gives_up_with_its_status(api, monkeypatch):
    monkeypatch.setattr(sources, "RETRY_WAITS", (0, 0))
    calls = api(lambda url, params: status_reply(503))
    with pytest.raises(sources.SourceStop, match="HTTP 503"):
        sources.request_json("GET", "https://example.test/x")
    assert len(calls) == 3


def test_a_wrong_key_is_not_retried(api, monkeypatch):
    monkeypatch.setattr(sources, "RETRY_WAITS", (0, 0))
    calls = api(lambda url, params: status_reply(401))
    with pytest.raises(sources.SourceStop, match="key sai"):
        sources.request_json("GET", "https://example.test/x")
    assert len(calls) == 1


def test_on_site_is_kept_not_dropped():
    assert sources.work_model("on-site", "Hanoi") == "On-site"  # Lever
    assert sources.work_model("OnSite", "", "Austin") == "On-site"  # Ashby
    assert sources.work_model("hybrid", "on-site twice a week") == "Hybrid"
    assert sources.work_model("unspecified", "London") is None
