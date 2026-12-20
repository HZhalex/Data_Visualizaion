"""LinkedIn crawler (https://www.linkedin.com/jobs/search). Requires one manual login.

Run it, log in once in the Chrome window that opens, then leave it. The session
is saved under data/linkedin-profile so later runs stay logged in.
"""

import argparse
import re
from pathlib import Path
from urllib.parse import urlencode

from bs4 import BeautifulSoup

from crawlers import countries
from crawlers.base import interactive_scrape, make_run_id
from crawlers.browser import webkit_context

PROFILE_DIR = "data/linkedin-profile-webkit"
DEFAULT_KEYWORDS = "software engineer OR developer OR engineer"


def search_url(code: str | None, keywords: str) -> str:
    """Jobs from the last 30 days in one country, or worldwide when code is None."""
    query = {
        "keywords": keywords,
        "location": countries.english_name(code) if code else "Worldwide",
        "f_TPR": "r2592000",
    }
    return "https://www.linkedin.com/jobs/search/?" + urlencode(query)


JOBS_SELECTOR = "a[href*='/jobs/view/']"


def canonical_url(href: str) -> str:
    """One form for both layouts: .../jobs/view/<id> (step-03 reads the id)."""
    path = href.split("?")[0].rstrip("/")
    found = re.search(r"/jobs/view/(?:[^/]*-)?(\d+)", path)
    if found:
        return f"https://www.linkedin.com/jobs/view/{found.group(1)}"
    return path if path.startswith("http") else "https://www.linkedin.com" + path


def parse_jobs(soup: BeautifulSoup) -> list[dict]:
    rows = []
    seen = set()
    for card in soup.select(
        "div.job-search-card, div.job-card-container, li.jobs-search-results__list-item"
    ):
        link = card.select_one("a.base-card__full-link, a[href*='/jobs/view/']")
        if not link:
            continue
        href = link["href"]
        url = canonical_url(href)
        if url in seen:
            continue
        seen.add(url)

        title_el = card.select_one("span.sr-only") or link
        title = title_el.get_text(strip=True)

        company = card.select_one(
            "[class*='company-name'], [class*='companyName'], "
            ".base-search-card__subtitle"  # logged-out layout
        )
        location = card.select_one("[class*='metadata-item'], [class*='location']")
        salary = card.select_one("[class*='salary']")

        rows.append(
            {
                "site": "linkedin",
                "job_url": url,
                "title": title,
                "company": company.get_text(strip=True) if company else None,
                "location": location.get_text(strip=True) if location else None,
                "salary": salary.get_text(strip=True) if salary else None,
            }
        )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description="Crawl LinkedIn jobs (manual login)")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--scrolls", type=int, default=40)
    parser.add_argument("--out", type=str, default="data/01_raw/crawl/linkedin.jsonl")
    parser.add_argument("--country", default="VN", help="country name, ISO code or all")
    parser.add_argument("--keywords", default=DEFAULT_KEYWORDS)
    parser.add_argument("--run-id", type=str, default="")
    args = parser.parse_args()

    selection = countries.parse_selection(args.country)
    if selection and len(selection) > 1:
        parser.error("one country per run; use crawl.py for several")
    code = selection[0] if selection else None

    def parse_with_country(soup):
        rows = parse_jobs(soup)
        for row in rows:
            found = countries.detect(row.get("location"))
            row["country"] = code or (found.pop() if len(found) == 1 else None)
        return rows

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    run_id = args.run_id or make_run_id()
    with webkit_context(PROFILE_DIR, headless=args.headless) as ctx:
        page = ctx.new_page()
        page.goto(search_url(code, args.keywords), wait_until="domcontentloaded", timeout=60000)
        print(f"page title: {page.title()}", flush=True)
        print(
            "Log in (if asked) and scroll through pages. Scraping continuously — Ctrl+C to finish.",
            flush=True,
        )
        interactive_scrape(page, parse_with_country, out, label="linkedin", run_id=run_id)

    print(f"done -> {out}")


if __name__ == "__main__":
    main()
