"""The "allcompanies" source: batches, resume, stop, limit, refusals."""

import json
from pathlib import Path

import pytest

import crawl
from crawlers import bulk, companies, sources


class Reply:
    def __init__(self, data, status_code=200):
        self.data, self.status_code = data, status_code

    def json(self):
        return self.data


def job(board, number, place="Bangkok"):
    return {
        "absolute_url": f"https://g/{board}/{number}",
        "title": "Software Engineer",
        "company_name": board,
        "location": {"name": place},
    }


def greenhouse(url):
    board = url.split("/boards/")[1].split("/")[0]
    return Reply({"jobs": [job(board, 1), job(board, 2, "London")]})


@pytest.fixture
def world(monkeypatch, tmp_path):
    """Three Greenhouse boards, no others; `use(handler)` fakes the network."""
    listing = tmp_path / "boards.txt"
    listing.write_text("# list\ngreenhouse:one\ngreenhouse:two\ngreenhouse:three\n")
    monkeypatch.setattr(bulk, "BOARDS_FILE", listing)
    monkeypatch.setattr(companies, "BOARDS", {"greenhouse": "", "lever": "", "ashby": ""})
    monkeypatch.setattr(sources, "DELAY", 0)
    monkeypatch.setenv("JOB_CRAWLER_HOME", str(tmp_path))
    calls = []

    def use(handler=greenhouse):
        def request(method, url, **kwargs):
            calls.append(url)
            return handler(url)

        monkeypatch.setattr(sources.requests, "request", request)
        return calls

    return use, tmp_path / "data" / "raw"


def saved(out):
    return [
        json.loads(line)
        for path in out.glob("allcompanies-*.jsonl")
        for line in path.read_text().splitlines()
    ]


def run(out, selection=None, limit=0):
    return bulk.run(selection, [], limit, out, crawl.write_rows)


def test_all_boards_are_saved_and_a_rerun_skips_them(world):
    use, out = world
    calls = use()
    counts, status, stopped = run(out)
    assert (counts, status, stopped) == ({"TH": 3, "GB": 3}, "ok", False)
    assert len(saved(out)) == 6 and len(calls) == 3
    counts, status, _ = run(out)
    assert len(calls) == 3 and status.startswith("ok") and len(saved(out)) == 6
    run(out, selection=["TH"])  # another filter is fetched again, into its own files
    assert len(calls) == 6
    worldwide = [p for p in out.glob("allcompanies-greenhouse-*.jsonl")]
    assert sum(len(p.read_text().splitlines()) for p in worldwide) == 6
    thai = [p for p in out.glob("allcompanies-TH-*.jsonl")]
    assert sum(len(p.read_text().splitlines()) for p in thai) == 3


def test_limit_is_respected_and_batches_stay_unfinished(world):
    use, out = world
    calls = use()
    counts, _, _ = run(out, limit=3)
    assert sum(counts.values()) == 3 and len(saved(out)) == 3
    run(out)
    assert len(saved(out)) == 6 and len(calls) >= 5


def test_refusal_leaves_the_platform_alone(world):
    use, out = world
    calls = use(lambda url: Reply({}, 429))
    counts, status, _ = run(out)
    assert len(calls) == 1 and status.startswith("lỗi") and "429" in status


def test_a_failing_board_keeps_what_was_saved_before(world):
    use, out = world
    use()
    run(out)
    (out.parent / "allcompanies.json").unlink()
    use(lambda url: Reply({}, 500))
    counts, status, _ = run(out)
    assert len(saved(out)) == 6 and not any(counts.values())


def test_stop_saves_the_current_batch(world, monkeypatch):
    use, out = world
    monkeypatch.setattr(bulk, "shard_of", lambda board: 0)
    holder = {}

    def stop_after_first(url):
        holder["run"].stop.set()
        return greenhouse(url)

    use(stop_after_first)
    original = bulk.Run.platform

    def platform(self, *args):
        holder["run"] = self
        original(self, *args)

    monkeypatch.setattr(bulk.Run, "platform", platform)
    monkeypatch.setattr(bulk, "all_boards", lambda: {"greenhouse": ["one", "two"]})
    run(out)
    assert len(saved(out)) == 2 and not (out.parent / "allcompanies.json").exists()


def test_lever_europe_is_tried_when_the_board_is_not_found(world):
    use, _ = world
    calls = use(lambda url: Reply([], 200 if ".eu." in url else 404))
    assert bulk.download("lever", "acme") == []
    assert [".eu." in url for url in calls] == [False, True]


def test_shipped_board_list_holds_only_plain_names():
    grouped = bulk.all_boards()
    assert sum(map(len, grouped.values())) > 5000
    assert all(
        name and "/" not in name and not name.startswith(".")
        for names in grouped.values()
        for name in names
    )


def test_unicode_line_separators_do_not_lose_rows(tmp_path):
    row = {"job_url": "https://x/1", "title": "Developer", "description": "a b c\x85d"}
    part = tmp_path / "board.jsonl.part"
    crawl.write_rows(tmp_path / "data" / "raw" / "x.jsonl", [row])
    crawl.write_rows(part, [row])
    assert crawl.save_part(tmp_path / "board.jsonl", part, True) == 1


def test_a_worldwide_run_reports_one_line(world):
    use, out = world
    use()
    report = []
    args = type("Args", (), {"keywords": [], "limit": 0, "fields": None})()
    crawl.run_all_companies(None, args, out, report)
    assert report == [("allcompanies", None, 6, "ok")]


@pytest.mark.parametrize("limit, keywords, kept", [(100, [], 3), (0, ["python"], 3), (0, [], 1)])
def test_only_a_full_run_replaces_a_file(monkeypatch, tmp_path, limit, keywords, kept):
    """The page's default limit of 100 must not shrink a full crawl."""
    old = [{"job_url": "a"}, {"job_url": "b"}]
    path = tmp_path / "jobtech-SE.jsonl"
    crawl.write_rows(path, old)
    monkeypatch.setitem(
        crawl.API_SOURCES,
        "jobtech",
        (lambda s: (["SE"], {}), lambda t, k, n: iter([{"job_url": "c"}])),
    )
    crawl.run_api("jobtech", ["SE"], keywords, limit, tmp_path, [])
    assert len(path.read_text().splitlines()) == kept


@pytest.mark.parametrize("limit, kept", [(100, 3), (0, 1)])
def test_only_a_full_board_run_replaces_a_file(monkeypatch, tmp_path, limit, kept):
    path = tmp_path / "itviec.jsonl"
    crawl.write_rows(path, [{"job_url": "a"}, {"job_url": "b"}])

    def fake(cmd, interactive):
        crawl.write_rows(Path(cmd[cmd.index("--out") + 1]), [{"job_url": "c"}])
        return 0

    monkeypatch.setattr(crawl, "run_module", fake)
    args = type("Args", (), {"headless": False, "limit": limit, "keywords": [], "fields": None})()
    crawl.run_board("itviec", args, tmp_path, [])
    assert len(path.read_text().splitlines()) == kept


def test_a_run_with_fewer_fields_is_added_and_a_full_one_fills_them_in(world):
    use, out = world
    calls = use(
        lambda url: Reply(
            {"jobs": [dict(job("one", 1), content="&lt;p&gt;text&lt;/p&gt;")]}
            if "/one/" in url
            else {"jobs": []}
        )
    )
    run(out)
    bulk.run(None, [], 0, out, crawl.write_rows, [])  # a different choice fetches again
    assert len(calls) == 6 and [r["description"] for r in saved(out)] == ["text"]
    for path in out.glob("*.jsonl"):
        path.unlink()
    bulk.run(None, [], 0, out, crawl.write_rows, [])
    assert saved(out) and "description" not in saved(out)[0]
    run(out)
    assert saved(out)[0]["description"] == "text"
