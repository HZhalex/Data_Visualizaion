"""Job sources that offer a public or official JSON API.

Each source has two functions:

    targets(selection) -> (targets, skipped)
        selection: list of ISO codes, or None for "all".
        targets:   what to fetch; None means one unfiltered worldwide fetch.
        skipped:   {code or None: reason} for what this source cannot serve.

    fetch(target, keywords, limit) -> yields rows

A source raises SourceStop when it cannot continue (rate limit, bad key, ...).
Nothing here works around a block: a 429 or 403 ends that source for the run.
"""

import functools
import html
import itertools
import os
import re
import time
from datetime import UTC, datetime
from pathlib import Path

import requests
import yaml
from bs4 import BeautifulSoup

from crawlers import companies, countries, paths
from crawlers.places import REGION, countries_in

HEADERS = {"User-Agent": "job-trends-crawler/2.0"}
DELAY = 1.5
RETRY_WAITS = (10, 30, 90)  # seconds to wait after a 502/503/504, per retry


class Stopped(KeyboardInterrupt):
    """The user pressed Stop while a source was still collecting: keep these rows."""

    def __init__(self, rows: list):
        super().__init__()
        self.rows = rows


class SourceStop(Exception):
    def __init__(self, reason: str, fatal: bool = True):
        super().__init__(reason)
        self.fatal = fatal  # True: skip this source's remaining countries too


def _request_raw(method: str, url: str, **kwargs):
    """Execute one polite HTTP request with retry on 502/503/504 and key-safe errors."""
    merged_headers = {**HEADERS, **(kwargs.pop("headers", None) or {})}
    for wait in (*RETRY_WAITS, None):
        time.sleep(DELAY)
        try:
            resp = requests.request(method, url, headers=merged_headers, timeout=60, **kwargs)
        except requests.RequestException as exc:
            raise SourceStop(f"lỗi mạng ({type(exc).__name__})", fatal=False) from None
        if resp.status_code not in (502, 503, 504) or wait is None:
            break
        time.sleep(wait)
    if resp.status_code == 429:
        raise SourceStop("429: bị giới hạn tần suất, thử lại sau")
    if resp.status_code in (401, 403):
        raise SourceStop(f"HTTP {resp.status_code}: key sai hoặc bị từ chối")
    if resp.status_code >= 400:
        raise SourceStop(f"HTTP {resp.status_code}", fatal=False)
    return resp


def request_json(method: str, url: str, **kwargs):
    """One polite JSON request. Error messages never include the URL (it may hold a key)."""
    resp = _request_raw(method, url, **kwargs)
    try:
        return resp.json()
    except ValueError:
        raise SourceStop("phản hồi không phải JSON", fatal=False) from None


def request_text(method: str, url: str, **kwargs) -> str:
    """One polite HTML/text request sharing retry and refusal handling."""
    resp = _request_raw(method, url, **kwargs)
    return resp.text


def get_key(name: str) -> str:
    """Read a key from the environment or .env.local (git-ignored)."""
    if os.environ.get(name):
        return os.environ[name]
    envfile = paths.env_file()
    if envfile.exists():
        for line in envfile.read_text(encoding="utf-8").splitlines():
            key, _, value = line.strip().partition("=")
            if key.strip() == name:
                return value.strip().strip("\"'")
    return ""


def set_keys(values: dict) -> None:
    """Add or replace keys in .env.local, keeping every other line. Blank = keep."""
    values = {k: v.strip() for k, v in values.items() if v.strip()}
    if not values:
        return
    if any("\n" in v or "\r" in v for v in values.values()):
        raise ValueError("key không được chứa xuống dòng")
    envfile = paths.env_file()
    envfile.parent.mkdir(parents=True, exist_ok=True)
    old = envfile.read_text(encoding="utf-8").splitlines() if envfile.exists() else []
    kept = [ln for ln in old if ln.partition("=")[0].strip() not in values]
    envfile.touch(mode=0o600)
    envfile.chmod(0o600)
    lines = kept + [f"{k}={v}" for k, v in values.items()]
    envfile.write_text("\n".join(lines) + "\n", encoding="utf-8")


def clean_html(markup: str | None) -> str:
    if not markup:
        return ""
    return BeautifulSoup(markup, "html.parser").get_text("\n", strip=True)


def iso_date(epoch) -> str | None:
    if not epoch:
        return None
    return datetime.fromtimestamp(epoch, UTC).date().isoformat()


def make_row(site, url, title, company, location, country, **extra) -> dict:
    return {
        "site": site,
        "job_url": url,
        "title": title,
        "company": company,
        "location": location,
        "country": country,
        **extra,
    }


def _build_it_title_regex() -> re.Pattern[str]:
    """Compile multilingual crawl-time IT title regex from configs/it_filter_rules.yaml."""
    cfg_path = Path(__file__).resolve().parents[2] / "configs" / "it_filter_rules.yaml"
    rules = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    tokens: list[str] = []
    for lang_patterns in (rules.get("it_title_strong") or {}).values():
        for raw_pat in lang_patterns:
            pat = str(raw_pat).strip()
            if not pat:
                continue
            if pat.isascii() and "\\b" not in pat:
                tokens.append(f"(?<![A-Za-z0-9_])(?:{pat})(?![A-Za-z0-9_])")
            else:
                tokens.append(f"(?:{pat})")
    # Keep case-sensitive uppercase IT abbreviation and broad developer/software stems.
    tokens.extend(
        [
            r"(?<![A-Za-z0-9_])(?-i:IT)(?![A-Za-z0-9_])",
            r"(?<![A-Za-z0-9_])(?:developer|software|tester|qa|devops|sre)(?![A-Za-z0-9_])",
            r"\w*entwickler\w*",
            r"\w*informatiker\w*",
        ]
    )
    return re.compile("|".join(tokens), re.IGNORECASE)


# Used by boards without an IT category filter; loaded from configs/it_filter_rules.yaml.
IT_TITLE = _build_it_title_regex()


def keyword_match(keywords: list[str], text: str) -> bool:
    return any(re.search(rf"(?<!\w){re.escape(k)}(?!\w)", text, re.IGNORECASE) for k in keywords)


def share(limit: int, queries: list) -> int:
    """Per-query cap, so the first query cannot use up the whole limit. 0 = no cap."""
    return -(-limit // len(queries)) if limit else 0


def remote_country(location: str, target: str | None) -> tuple[bool, str | None]:
    """(keep this job?, country to record) for a remote-job location string."""
    found = countries.detect(location)
    if target:
        return target in found, target
    return True, next(iter(found)) if len(found) == 1 else None


def any_targets(selection):
    """For sources that filter by country themselves: every selected one, or all."""
    return ([None] if selection is None else selection), {}


# --- Jobicy: remote jobs, https://jobicy.com/jobs-rss-feed ---------------------

JOBICY = "https://jobicy.com/api/jobs"
JOBICY_IT = (
    "engineering,data-science,admin,qa-testing,cybersecurity,technical-support,web-app-design"
)


@functools.cache
def jobicy_geos() -> dict:
    """{ISO code: geo slug}, from Jobicy's own location list."""
    geos = {}
    for item in request_json("GET", JOBICY, params={"get": "locations"})["locations"]:
        slug = item["geoSlug"]
        codes = countries.detect(slug.replace("-", " "))
        if codes:
            geos[next(iter(codes))] = slug
    return geos


def jobicy_targets(selection):
    if selection is None:
        return [None], {}
    geos = jobicy_geos()
    return (
        [c for c in selection if c in geos],
        {c: "Jobicy không có nước này" for c in selection if c not in geos},
    )


def jobicy_fetch(target, keywords, limit):
    params = {"count": 100}
    if target:
        params["geo"] = jobicy_geos()[target]
    if keywords:
        params["tag"] = ",".join(f'"{k}"' for k in keywords)[:140]
    else:
        params["industry"] = JOBICY_IT
    while True:
        data = request_json("GET", JOBICY, params=params)
        for j in data.get("jobs", []):
            # geo=uk also returns "Anywhere"/"EMEA" jobs; keep only named countries.
            keep, country = remote_country(j.get("jobGeo"), target)
            if not keep:
                continue
            salary = None
            if j.get("salaryMin") or j.get("salaryMax"):
                salary = (
                    f"{j.get('salaryMin') or ''}-{j.get('salaryMax') or ''} "
                    f"{j.get('salaryCurrency') or ''} {j.get('salaryPeriod') or ''}"
                ).strip()
            yield make_row(
                "jobicy",
                j.get("url"),
                clean_html(j.get("jobTitle")),
                clean_html(j.get("companyName")),
                " ".join((j.get("jobGeo") or "").split()),
                country,
                work_model="Remote",
                salary=salary,
                experience_level=j.get("jobLevel"),
                employment_type=j.get("jobType"),
                date_posted=j.get("pubDate"),
                description=clean_html(j.get("jobDescription")),
            )
        if not data.get("hasMore") or not data.get("nextCursor"):
            return
        params["cursor"] = data["nextCursor"]


# --- Remotive: remote jobs, https://github.com/remotive-com/remote-jobs-api ----

REMOTIVE_IT = re.compile(r"software|data|devops|sysadmin|\bqa\b|artificial|security", re.I)


@functools.cache
def remotive_jobs() -> list:
    # Remotive asks for a few requests per day at most: one call serves every country.
    return request_json("GET", "https://remotive.com/api/remote-jobs")["jobs"]


def remotive_fetch(target, keywords, limit):
    for j in remotive_jobs():
        if keywords:
            text = f"{j.get('title')} {' '.join(j.get('tags') or [])}"
            if not keyword_match(keywords, text):
                continue
        elif not REMOTIVE_IT.search(j.get("category") or ""):
            continue
        location = j.get("candidate_required_location") or ""
        keep, country = remote_country(location, target)
        if keep:
            yield make_row(
                "remotive",
                j.get("url"),
                j.get("title"),
                j.get("company_name"),
                location,
                country,
                work_model="Remote",
                salary=j.get("salary") or None,
                skills=j.get("tags") or [],
                employment_type=j.get("job_type"),
                date_posted=j.get("publication_date"),
                description=clean_html(j.get("description")),
            )


# --- Arbeitnow, https://www.arbeitnow.com/blog/job-board-api -------------------
# One feed carries the whole network: each ad links to its country's own site.

ARBEITNOW = "https://www.arbeitnow.com/api/job-board-api"
ARBEITNOW_SITES = {".com": "DE", ".co.uk": "GB", ".nl": "NL", ".fr": "FR", ".ch": "CH"}
ARBEITNOW_MAX_PAGES = 200  # a safety net; the feed ends well before


def arbeitnow_country(url: str, location: str | None) -> str | None:
    """The ad's site says the country, unless the location clearly names another."""
    host = (url or "").partition("//")[2].partition("/")[0]
    site = next((code for end, code in ARBEITNOW_SITES.items() if host.endswith(end)), None)
    named = countries_in(location)
    if not named or site in named:
        return site
    return next(iter(named)) if len(named) == 1 else None


def arbeitnow_targets(selection):
    if selection is None:
        return [None], {}
    known = ARBEITNOW_SITES.values()
    return (
        [c for c in selection if c in known],
        {
            c: "Arbeitnow chỉ có Đức, Anh, Hà Lan, Pháp, Thụy Sĩ"
            for c in selection
            if c not in known
        },
    )


@functools.cache
def arbeitnow_page(page: int) -> dict:
    time.sleep(DELAY * 2)  # at the usual pace a long walk gets a 429
    return request_json("GET", ARBEITNOW, params={"page": page})


def arbeitnow_fetch(target, keywords, limit):
    for page in range(1, ARBEITNOW_MAX_PAGES + 1):
        data = arbeitnow_page(page)  # kept, so several countries mean one walk
        if not data.get("data"):
            return
        for j in data["data"]:
            text = f"{j.get('title')} {' '.join(j.get('tags') or [])}"
            if keywords:
                if not keyword_match(keywords, text):
                    continue
            elif not IT_TITLE.search(j.get("title") or ""):
                continue
            country = arbeitnow_country(j.get("url"), j.get("location"))
            if target and country != target:
                continue
            posted = iso_date(j.get("created_at"))
            yield make_row(
                "arbeitnow",
                j.get("url"),
                j.get("title"),
                j.get("company_name"),
                j.get("location"),
                country,
                work_model="Remote" if j.get("remote") else None,
                skills=j.get("tags") or [],
                employment_type=", ".join(j.get("job_types") or []) or None,
                date_posted=posted,
                description=clean_html(j.get("description")),
            )
        if not (data.get("links") or {}).get("next"):
            return


# --- JobTech: Swedish Public Employment Service, ads are CC0 -------------------
# https://jobsearch.api.jobtechdev.se

JOBTECH = "https://jobsearch.api.jobtechdev.se/search"
JOBTECH_IT = "apaJ_2ja_LuF"  # occupation field "Data/IT"
JOBTECH_MAX_OFFSET = 2000  # the API refuses to page further: then step back in time


def jobtech_targets(selection):
    if selection is None:
        return ["SE"], {}
    return (
        [c for c in selection if c == "SE"],
        {c: "JobTech chỉ có Thụy Điển" for c in selection if c != "SE"},
    )


def jobtech_hits(query: dict):
    """Every matching ad, newest first, past the paging limit."""
    before = None
    while True:
        for offset in range(0, JOBTECH_MAX_OFFSET + 1, 100):
            params = {
                "occupation-field": JOBTECH_IT,
                "limit": 100,
                "offset": offset,
                "sort": "pubdate-desc",
                **query,
            }
            if before:
                params["published-before"] = before
            hits = request_json("GET", JOBTECH, params=params).get("hits", [])
            yield from hits
            if len(hits) < 100:
                return
        oldest = hits[-1].get("publication_date")
        if not oldest or oldest == before:
            return
        before = oldest


def jobtech_fetch(target, keywords, limit):
    queries = [{"q": k} for k in keywords] if keywords else [{}]
    cap = share(limit, queries)
    for query in queries:
        got, seen = 0, set()
        for j in jobtech_hits(query):
            url = j.get("webpage_url")
            if url in seen:  # the windows overlap by one moment
                continue
            seen.add(url)
            address = j.get("workplace_address") or {}
            skills = (j.get("must_have") or {}).get("skills") or []
            yield make_row(
                "jobtech",
                url,
                j.get("headline"),
                (j.get("employer") or {}).get("name"),
                address.get("municipality") or address.get("region"),
                target,
                work_model=(j.get("workplace_model") or {}).get("label"),
                skills=[s["label"] for s in skills if s.get("label")],
                employment_type=(j.get("employment_type") or {}).get("label"),
                date_posted=j.get("publication_date"),
                description=(j.get("description") or {}).get("text") or "",
            )
            got += 1
            if cap and got >= cap:
                break


# --- Himalayas: remote jobs, https://himalayas.app/docs/remote-jobs-api --------
# Terms ask for attribution, no re-publishing, and dropping expired jobs.
# robots.txt disallows "page=" addresses, so only first pages are asked for:
# several narrow searches instead of one long one.

HIMALAYAS = "https://himalayas.app/jobs/api/search"
HIMALAYAS_QUERIES = [
    "software engineer",
    "developer",
    "data",
    "devops",
    "qa",
    "backend",
    "frontend",
    "mobile",
]


def himalayas_fetch(target, keywords, limit):
    now = time.time()
    for query in keywords or HIMALAYAS_QUERIES:
        params = {"q": query}
        if target:
            params.update(country=target, exclude_worldwide="true")
        for j in request_json("GET", HIMALAYAS, params=params).get("jobs", []):
            developer = "Developer" in (j.get("parentCategories") or [])
            if not keywords and not (developer or IT_TITLE.search(j.get("title") or "")):
                continue
            expires = j.get("expiryDate")
            if expires and expires < now:
                continue
            location = ", ".join(j.get("locationRestrictions") or [])
            keep, country = remote_country(location, target)
            if not keep:
                continue
            salary = None
            if j.get("minSalary") or j.get("maxSalary"):
                salary = (
                    f"{j.get('minSalary') or ''}-{j.get('maxSalary') or ''} "
                    f"{j.get('currency') or ''} {j.get('salaryPeriod') or ''}"
                ).strip()
            yield make_row(
                "himalayas",
                j.get("guid"),
                j.get("title"),
                j.get("companyName"),
                location or "Worldwide",
                country,
                work_model="Remote",
                # 1 = hiring in this country; 100 = "anywhere in a long list".
                open_to_countries=len(j.get("locationRestrictions") or []) or None,
                salary=salary,
                experience_level=", ".join(j.get("seniority") or []) or None,
                employment_type=j.get("employmentType"),
                date_posted=iso_date(j.get("pubDate")),
                expires=iso_date(expires),
                description=clean_html(j.get("description")),
            )


# --- Remote OK: remote jobs; its API asks for a link back and the name ---------


@functools.cache
def remoteok_jobs() -> list:
    data = request_json("GET", "https://remoteok.com/api")
    return [j for j in data if j.get("position")]  # the first item is the terms notice


def remoteok_fetch(target, keywords, limit):
    for j in remoteok_jobs():
        title = j.get("position") or ""
        if keywords:
            if not keyword_match(keywords, f"{title} {' '.join(j.get('tags') or [])}"):
                continue
        elif not IT_TITLE.search(title):
            continue
        location = j.get("location") or ""
        found = countries_in(location)
        if target and target not in found:
            continue
        low, high = j.get("salary_min"), j.get("salary_max")
        yield make_row(
            "remoteok",
            j.get("url"),
            html.unescape(title),
            html.unescape(j.get("company") or ""),
            location,
            target or (next(iter(found)) if len(found) == 1 else None),
            work_model="Remote",
            salary=f"{low}-{high} USD" if low else None,
            skills=j.get("tags") or [],
            date_posted=j.get("date"),
            description=clean_html(j.get("description")),
        )


# --- Company job boards: Greenhouse, Lever, Ashby (see companies.py) -----------

BOARD_URLS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{}/jobs?content=true",
    "lever": "https://api.lever.co/v0/postings/{}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{}",
}


def work_model(*hints) -> str | None:
    text = " ".join(str(h or "") for h in hints).casefold()
    if "hybrid" in text:
        return "Hybrid"
    if "remote" in text or "home based" in text:
        return "Remote"
    return "On-site" if re.search(r"\bon[- ]?site\b", text) else None


def greenhouse_jobs(board, data):
    for j in data.get("jobs", []):
        location = (j.get("location") or {}).get("name") or ""
        offices = [o.get("location") for o in j.get("offices") or [] if o.get("location")]
        found = countries_in(location)
        # "Hybrid" or "In-Office": the office says where. "EMEA": do not narrow it.
        if not found and not REGION.search(location):
            found = countries_in("; ".join(offices))
        yield (
            found,
            {
                "job_url": j.get("absolute_url"),
                "title": j.get("title"),
                "company": j.get("company_name") or board.title(),
                "location": location,
                "work_model": work_model(location),
                "date_posted": j.get("first_published") or j.get("updated_at"),
                # The HTML arrives escaped (&lt;p&gt;), so unescape it first.
                "description": clean_html(html.unescape(j.get("content") or "")),
            },
        )


def lever_jobs(board, data):
    for j in data:
        categories = j.get("categories") or {}
        places = categories.get("allLocations") or [categories.get("location")]
        location = "; ".join(p for p in places if p)
        found = countries_in(location)
        if j.get("country") in countries.CODES:
            found.add(j["country"])
        sections = [
            f"{s.get('text') or ''}\n{clean_html(s.get('content'))}" for s in j.get("lists") or []
        ]
        body = [j.get("descriptionPlain"), *sections, j.get("additionalPlain")]
        yield (
            found,
            {
                "job_url": j.get("hostedUrl"),
                "title": j.get("text"),
                "company": companies.NAMES.get(board, board.title()),
                "location": location,
                "work_model": work_model(j.get("workplaceType"), location),
                "employment_type": categories.get("commitment"),
                "date_posted": iso_date((j.get("createdAt") or 0) / 1000),
                "description": "\n\n".join(part.strip() for part in body if part and part.strip()),
            },
        )


def ashby_jobs(board, data):
    for j in data.get("jobs", []):
        if j.get("isListed") is False:  # meant to be reachable by direct link only
            continue
        entries = [j, *(j.get("secondaryLocations") or [])]
        location = "; ".join(e["location"] for e in entries if e.get("location"))
        found = countries_in(location)
        for entry in entries:
            address = entry.get("address") or {}
            found |= countries_in((address.get("postalAddress") or address).get("addressCountry"))
        yield (
            found,
            {
                "job_url": j.get("jobUrl"),
                "title": j.get("title"),
                "company": companies.NAMES.get(board, board.title()),
                "location": location,
                "work_model": work_model(
                    j.get("workplaceType"), "remote" if j.get("isRemote") else "", location
                ),
                "employment_type": j.get("employmentType"),
                "date_posted": j.get("publishedAt"),
                "description": j.get("descriptionPlain") or clean_html(j.get("descriptionHtml")),
            },
        )


BOARD_PARSERS = {"greenhouse": greenhouse_jobs, "lever": lever_jobs, "ashby": ashby_jobs}
_board_cache: dict = {}  # one download serves every selected country


def board_jobs(platform: str, board: str, keywords: tuple) -> list:
    """[(countries, row)] for the IT jobs on one company's board."""
    key = (platform, board, keywords)
    if key not in _board_cache:
        data = request_json("GET", BOARD_URLS[platform].format(board))
        kept = []
        for found, job in BOARD_PARSERS[platform](board, data):
            title = job["title"] or ""
            if keyword_match(keywords, title) if keywords else IT_TITLE.search(title):
                kept.append((found, job))
        _board_cache[key] = kept
    return _board_cache[key]


def interleave(groups: list) -> list:
    """One job from each company in turn, so a limit does not mean "first company only"."""
    turns = itertools.zip_longest(*groups)
    return [row for turn in turns for row in turn if row is not None]


def companies_fetch(target, keywords, limit):
    boards = companies.board_list()
    groups, failed, blocked = [], [], set()
    try:
        for number, (platform, board) in enumerate(boards, 1):
            if platform in blocked:
                continue
            if (platform, board, tuple(keywords)) not in _board_cache and number % 10 == 1:
                print(f"[companies] đang đọc công ty {number}/{len(boards)} ...", flush=True)
            try:
                jobs = board_jobs(platform, board, tuple(keywords))
            except SourceStop as exc:
                failed.append(f"{platform}:{board} ({exc})")
                if exc.fatal:  # refused or rate limited: leave that platform alone
                    blocked.add(platform)
                continue
            groups.append(
                [
                    make_row(
                        platform,
                        country=target or (next(iter(found)) if len(found) == 1 else None),
                        url=job["job_url"],
                        **{k: v for k, v in job.items() if k != "job_url"},
                    )
                    for found, job in jobs
                    if not target or target in found
                ]
            )
    except KeyboardInterrupt:
        raise Stopped(interleave(groups)) from None
    if failed:
        print(
            f"[companies] không đọc được {len(failed)} công ty: {'; '.join(failed[:5])}", flush=True
        )
        if not groups:
            raise SourceStop(f"lỗi: không đọc được công ty nào ({failed[0]})")
    yield from interleave(groups)


# --- Adzuna: official API, free key from https://developer.adzuna.com ----------

# The official docs publish no country list; this one comes from third parties.
ADZUNA_COUNTRIES = "AT AU BE BR CA CH DE ES FR GB IN IT MX NL NZ PL SG US ZA".split()


def adzuna_targets(selection):
    wanted = ADZUNA_COUNTRIES if selection is None else selection
    if not (get_key("ADZUNA_APP_ID") and get_key("ADZUNA_APP_KEY")):
        return [], {None: "chưa có ADZUNA_APP_ID / ADZUNA_APP_KEY"}
    return (
        [c for c in wanted if c in ADZUNA_COUNTRIES],
        {c: "Adzuna không có nước này" for c in wanted if c not in ADZUNA_COUNTRIES},
    )


def adzuna_fetch(target, keywords, limit):
    base = f"https://api.adzuna.com/v1/api/jobs/{target.lower()}/search"
    queries = [{"what": k} for k in keywords] if keywords else [{"category": "it-jobs"}]
    cap = share(limit, queries)
    for query in queries:
        page, got = 1, 0
        while not cap or got < cap:
            params = {
                "app_id": get_key("ADZUNA_APP_ID"),
                "app_key": get_key("ADZUNA_APP_KEY"),
                "results_per_page": 50,
                "content-type": "application/json",
                **query,
            }
            results = request_json("GET", f"{base}/{page}", params=params).get("results", [])
            for j in results[: cap - got if cap else None]:
                got += 1
                salary = None
                # Predicted salaries are Adzuna's estimate, not the employer's offer.
                if j.get("salary_min") and str(j.get("salary_is_predicted")) != "1":
                    salary = f"{j.get('salary_min')}-{j.get('salary_max')}"
                yield make_row(
                    "adzuna",
                    j.get("redirect_url"),
                    clean_html(j.get("title")),
                    (j.get("company") or {}).get("display_name"),
                    (j.get("location") or {}).get("display_name"),
                    target,
                    salary=salary,
                    employment_type=j.get("contract_time"),
                    date_posted=j.get("created"),
                    description=clean_html(j.get("description")),
                    description_truncated=True,
                )
            if len(results) < 50:
                break
            page += 1


# --- Jooble: official API, one free key per country (100 requests/day) ---------

JOOBLE_QUERIES = [
    "software developer",
    "software engineer",
    "data engineer",
    "devops",
    "software tester",
    "IT support",
]


def jooble_key_name(code: str) -> str:
    return f"JOOBLE_API_KEY_{code}"


def jooble_targets(selection):
    wanted = countries.CODES if selection is None else selection
    targets = [c for c in wanted if get_key(jooble_key_name(c))]
    if selection is None:
        return targets, {} if targets else {None: "chưa có JOOBLE_API_KEY_<mã nước>"}
    return targets, {c: f"chưa có {jooble_key_name(c)}" for c in wanted if c not in targets}


def jooble_fetch(target, keywords, limit):
    # The docs only show jooble.org (US keys); country subdomains are an assumption.
    sub = {"US": "", "GB": "uk."}.get(target, f"{target.lower()}.")
    url = f"https://{sub}jooble.org/api/{get_key(jooble_key_name(target))}"
    queries = keywords or JOOBLE_QUERIES
    cap = share(limit, queries)
    for query in queries:
        page, got = 1, 0
        while not cap or got < cap:
            body = {
                "keywords": query,
                "location": countries.english_name(target),
                "page": str(page),
            }
            jobs = request_json("POST", url, json=body).get("jobs", [])
            if not jobs:
                break
            for j in jobs[: cap - got if cap else None]:
                got += 1
                yield make_row(
                    "jooble",
                    j.get("link"),
                    clean_html(j.get("title")),
                    j.get("company"),
                    j.get("location"),
                    target,
                    salary=j.get("salary") or None,
                    employment_type=j.get("type") or None,
                    date_posted=j.get("updated"),
                    description=clean_html(j.get("snippet")),
                    description_truncated=True,
                )
            page += 1


# Register expanded multi-market keyless & optional keyed crawlers.
from crawlers import (  # noqa: E402 - avoids circular imports during module init
    ats_extra,
    cn_boards,
    de_arbeitsagentur,
    glints,
    jp_boards,
    kr_boards,
    optional_keyed,
    sg_mcf,
    us_themuse,
)

# In the order they run and are listed: no key needed first.
API_SOURCES = {
    "de_arbeitsagentur": (
        de_arbeitsagentur.arbeitsagentur_targets,
        de_arbeitsagentur.arbeitsagentur_fetch,
    ),
    "sg_mcf": (sg_mcf.sg_mcf_targets, sg_mcf.sg_mcf_fetch),
    "glints": (glints.glints_targets, glints.glints_fetch),
    "us_themuse": (us_themuse.themuse_targets, us_themuse.themuse_fetch),
    "jp_boards": (jp_boards.jp_boards_targets, jp_boards.jp_boards_fetch),
    "kr_boards": (kr_boards.kr_boards_targets, kr_boards.kr_boards_fetch),
    "cn_boards": (cn_boards.cn_boards_targets, cn_boards.cn_boards_fetch),
    "smartrecruiters": (any_targets, ats_extra.smartrecruiters_fetch),
    "workable": (any_targets, ats_extra.workable_fetch),
    "recruitee": (any_targets, ats_extra.recruitee_fetch),
    "jobtech": (jobtech_targets, jobtech_fetch),
    "arbeitnow": (arbeitnow_targets, arbeitnow_fetch),
    "jobicy": (jobicy_targets, jobicy_fetch),
    "himalayas": (any_targets, himalayas_fetch),
    "remoteok": (any_targets, remoteok_fetch),
    "companies": (any_targets, companies_fetch),
    "remotive": (any_targets, remotive_fetch),
    "adzuna": (adzuna_targets, adzuna_fetch),
    "gb_reed": (optional_keyed.gb_reed_targets, optional_keyed.gb_reed_fetch),
    "jooble": (jooble_targets, jooble_fetch),
    "us_usajobs": (optional_keyed.us_usajobs_targets, optional_keyed.us_usajobs_fetch),
}
KEYED = ("adzuna", "gb_reed", "jooble", "us_usajobs")
REMOTE_ONLY = {"jobicy", "himalayas", "remoteok", "remotive"}
