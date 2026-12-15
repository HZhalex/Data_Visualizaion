"""Which countries a job's location text names: "Bengaluru" -> {"IN"}.

countries.detect() only knows country names, but company job pages mostly write a
city ("London"), a US state ("Austin, TX") or a short form ("Remote - US").
Anything not recognised stays unknown: no guessing.
"""

import re

from crawlers import countries

# Large tech hubs only.
_CITIES = {
    "US": "san francisco, new york, new york city, nyc, seattle, austin, boston, chicago, "
          "los angeles, mountain view, palo alto, menlo park, san mateo, san jose, sunnyvale, "
          "santa clara, redwood city, bay area, denver, atlanta, washington dc, dallas, "
          "houston, miami, portland, san diego, bellevue, pittsburgh, salt lake city, phoenix",
    "GB": "london, manchester, edinburgh, cambridge, bristol",
    "IE": "dublin", "NL": "amsterdam, utrecht, rotterdam",
    "DE": "berlin, munich, münchen, hamburg, cologne, frankfurt",
    "FR": "paris, lyon, nantes", "ES": "madrid, barcelona", "PT": "lisbon, porto",
    "PL": "warsaw, krakow, kraków, wroclaw", "CZ": "prague", "AT": "vienna",
    "CH": "zurich, zürich, geneva", "SE": "stockholm", "DK": "copenhagen", "NO": "oslo",
    "FI": "helsinki", "IT": "milan, rome", "BE": "brussels", "RO": "bucharest",
    "EE": "tallinn", "LT": "vilnius", "RS": "belgrade", "TR": "istanbul",
    "IL": "tel aviv", "AE": "dubai, abu dhabi", "SA": "riyadh",
    "IN": "bengaluru, bangalore, hyderabad, pune, gurugram, gurgaon, mumbai, chennai, "
          "noida, delhi, new delhi",
    "JP": "tokyo, osaka, fukuoka", "KR": "seoul", "CN": "beijing, shanghai, shenzhen",
    "TW": "taipei", "TH": "bangkok",
    "VN": "ho chi minh city, ho chi minh, hcmc, saigon, hanoi, ha noi, hà nội, "
          "hồ chí minh, da nang, đà nẵng",
    "ID": "jakarta, yogyakarta, bandung, tangerang", "MY": "kuala lumpur, petaling jaya, penang",
    "PH": "manila, makati, taguig, cebu", "AU": "sydney, melbourne, brisbane", "NZ": "auckland",
    "CA": "toronto, vancouver, montreal, montréal, ottawa, waterloo, calgary",
    "MX": "mexico city, guadalajara", "BR": "são paulo, sao paulo, rio de janeiro",
    "AR": "buenos aires", "CO": "bogota, bogotá, medellin, medellín", "CL": "santiago",
    "ZA": "cape town, johannesburg", "KE": "nairobi", "NG": "lagos", "EG": "cairo",
}
CITIES = {city.strip(): code for code, names in _CITIES.items() for city in names.split(",")}

US_STATES = set(
    "AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV "
    "NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC".split()
)
US_STATE_NAMES = {
    "california", "texas", "washington", "massachusetts", "colorado", "illinois", "new jersey",
    "virginia", "florida", "oregon", "pennsylvania", "north carolina", "arizona", "utah",
}
_SHORT = {"US": "US", "UK": "GB", "CAN": "CA"}  # only in capitals
CANADA = {"ontario", "british columbia", "quebec", "alberta", "manitoba", "nova scotia"}
# A whole region, not one country.
REGION = re.compile(
    r"worldwide|global|anywhere|distributed|emea|apac|latam|europe|america|asia|home based",
    re.IGNORECASE,
)
_LONG = {"united states of america": "US", "u.s.": "US", "u.s.a.": "US", "viet nam": "VN"}


def _segment(parts: list[str]) -> set[str]:
    """Countries named by one location, e.g. ["Dublin", "CA"]."""
    lowered = [p.casefold() for p in parts]
    named = {_SHORT[p] for p in parts if p in _SHORT}
    named |= {_LONG[p] for p in lowered if p in _LONG}
    for part in lowered:
        named |= countries.detect(part)
    named |= {"CA" for p in lowered if p in CANADA}
    cities = {CITIES[p] for p in lowered if p in CITIES}
    states = {p for p in parts if p in US_STATES}
    if "US" in cities:  # "Atlanta, Georgia" is not the country Georgia
        named.discard("GE")
    if named:
        return named
    if cities:
        # "Cambridge, MA" is American; "Berlin, DE" and "Toronto, CA" are not.
        return {"US"} if states - cities else cities
    if states or any(p in US_STATE_NAMES for p in lowered):
        return {"US"}
    return set()


def countries_in(text: str | None) -> set[str]:
    found = set()
    for segment in re.split(r"[;|•/]| or ", text or ""):
        parts = [p.strip() for p in re.split(r"[,()\[\]:]| [-–—] |(?<=US)-|-(?=Remote)", segment)]
        found |= _segment([p for p in parts if p])
    return found
