"""Companies whose public job boards the "companies" source reads.

Greenhouse, Lever and Ashby publish each customer's open positions through a
public API made for third parties. Every board here answered on 2026-12-08.

This is a hand-picked list of tech employers, NOT a sample of any job market.
Add your own in data/companies.txt, one "platform:board" per line, for example
    greenhouse:gitlab
where the board name is the one in the company's careers page address.
"""

import re

from crawlers import paths

BOARDS = {
    "greenhouse": (
        "agoda adyen airbnb anthropic asana axon block brex canonical celonis checkr "
        "cloudflare cockroachlabs coinbase coupang databricks datadog deliveroo discord "
        "dropbox elastic figma fivetran gitlab groww hellofresh instacart lyft mongodb monzo "
        "n26 newrelic okx pagerduty paypay pinterest razorpaysoftwareprivatelimited reddit "
        "robinhood samsara scaleai squarespace stripe tide toast twilio verkada vtex wise"
    ),
    "lever": (
        "binance cred lalamove meesho ninjavan outreach palantir paytm pigment sonatype "
        "spotify swile veepee"
    ),
    "ashby": (
        "airwallex clickhouse cohere docker elevenlabs langchain linear lovable modal neon "
        "notion openai perplexity posthog ramp redis render replit sentry snowflake supabase "
        "temporal vanta zapier"
    ),
}

# Lever and Ashby do not send the company's name.
NAMES = {
    "clickhouse": "ClickHouse",
    "elevenlabs": "ElevenLabs",
    "langchain": "LangChain",
    "ninjavan": "Ninja Van",
    "openai": "OpenAI",
    "posthog": "PostHog",
}


def board_list() -> list[tuple[str, str]]:
    """[(platform, board)], the built-in ones plus the user's data/companies.txt."""
    boards = [(platform, name) for platform, names in BOARDS.items() for name in names.split()]
    extra = paths.home() / "data" / "companies.txt"
    if extra.exists():
        for line in extra.read_text(encoding="utf-8").splitlines():
            platform, _, name = line.strip().partition(":")
            # The name goes into a URL, so accept plain board names only.
            if platform in BOARDS and re.fullmatch(r"[A-Za-z0-9_-]+", name):
                boards.append((platform, name))
            elif line.strip() and not line.startswith("#"):
                print(
                    f"[companies] bỏ qua dòng không hợp lệ trong companies.txt: {line.strip()[:60]}"
                )
    return list(dict.fromkeys(boards))
