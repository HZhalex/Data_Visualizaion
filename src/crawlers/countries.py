"""Country registry: turn user input ("Anh", "Mỹ", "thai", "DE", "tất cả") into ISO codes.

Names for every country come from CLDR (country_names.py) in Vietnamese and
English; ALIASES adds the short everyday forms CLDR does not have.
"""

import difflib
import re
import unicodedata

from crawlers.country_names import NAMES

_EN = {code: en for code, (en, _) in NAMES.items()}
_VI = {code: vi for code, (_, vi) in NAMES.items()}
CODES = sorted(NAMES)

ALL_WORDS = ("all", "tất cả", "tat ca", "toàn cầu", "thế giới", "world", "worldwide", "*")

ALIASES = {
    "AE": ["uae", "emirates"],
    "AT": ["áo"],
    "AU": ["úc"],
    "BE": ["bỉ"],
    "CH": ["thụy sĩ", "thụy sỹ"],
    "CN": ["trung", "trung quốc"],
    "CZ": ["séc", "cộng hòa séc", "czech republic"],
    "DE": ["đức", "deutschland"],
    "DK": ["đan mạch"],
    "ES": ["tây ban nha"],
    "FI": ["phần lan"],
    "FR": ["pháp"],
    "GB": ["anh", "nước anh", "uk", "england", "britain", "great britain"],
    "HK": ["hồng kông", "hong kong"],
    "ID": ["indo"],
    "IN": ["ấn", "ấn độ"],
    "IT": ["ý", "italia"],
    "JP": ["nhật", "nhật bản"],
    "KH": ["campuchia"],
    "KR": ["hàn", "hàn quốc", "korea", "south korea"],
    "LA": ["lào"],
    "MM": ["myanmar", "miến điện"],
    "MY": ["mã lai"],
    "NL": ["hà lan", "holland"],
    "NO": ["na uy"],
    "PH": ["phi", "philippin"],
    "PL": ["ba lan"],
    "PT": ["bồ đào nha"],
    "RU": ["nga"],
    "SE": ["thụy điển"],
    "SG": ["sing"],
    "TH": ["thái", "thái lan"],
    "TR": ["turkey", "turkiye", "thổ nhĩ kỳ"],
    "TW": ["đài loan"],
    "US": ["mỹ", "mĩ", "nước mỹ", "hoa kỳ", "usa", "america"],
    "VN": ["việt", "việt nam", "vietnam"],
    "ZA": ["nam phi"],
}

# CLDR names that job sites do not use as a search location.
_SEARCH_NAMES = {"HK": "Hong Kong", "MO": "Macao", "MM": "Myanmar", "TR": "Turkey"}


def _norm(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def plain(text: str) -> str:
    """Lower case without Vietnamese diacritics: 'Đức' -> 'duc'."""
    decomposed = unicodedata.normalize("NFD", _norm(text).replace("đ", "d"))
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _build() -> tuple[dict, dict]:
    exact = {}
    for code in CODES:
        for name in (_EN.get(code), _VI.get(code)):
            if name:
                exact[_norm(name)] = code
    for code, names in ALIASES.items():
        for name in names:
            exact[_norm(name)] = code
    loose = {}
    for name, code in exact.items():
        loose.setdefault(plain(name), set()).add(code)
    return exact, loose


_EXACT, _LOOSE = _build()


def english_name(code: str) -> str:
    return _SEARCH_NAMES.get(code) or _EN.get(code, code)


def vietnamese_name(code: str) -> str:
    return _VI.get(code) or english_name(code)


def label(code: str | None) -> str:
    return "Tất cả" if code is None else f"{vietnamese_name(code)} ({code})"


def resolve(token: str) -> str:
    """Return the ISO code for one country name. Raises ValueError if unsure."""
    key = _norm(token)
    if key in _EXACT:
        return _EXACT[key]

    raw = token.strip()
    hits = _LOOSE.get(plain(raw), set())
    if len(raw) == 2 and raw.upper() in CODES:
        code = raw.upper()
        # "my" could be Malaysia (ISO code) or Mỹ typed without diacritics.
        if raw == code or not hits - {code}:
            return code
        hits = hits | {code}
    if len(hits) == 1:
        return next(iter(hits))
    if hits:
        choices = ", ".join(f"{c} = {vietnamese_name(c)}" for c in sorted(hits))
        raise ValueError(f"'{raw}' có thể là nhiều nước: {choices}. Gõ rõ mã IN HOA.")

    near = difflib.get_close_matches(plain(raw), list(_LOOSE), n=3, cutoff=0.7)
    hint = sorted({label(c) for n in near for c in _LOOSE[n]})
    suffix = f" Ý bạn là: {', '.join(hint)}?" if hint else ""
    raise ValueError(f"Không nhận ra quốc gia '{raw}'.{suffix}")


def parse_selection(text: str) -> list[str] | None:
    """Parse "Anh, Mỹ; Thái" into codes. Returns None when the user chose all."""
    tokens = [t.strip() for t in re.split(r"[,;]", text) if t.strip()]
    if not tokens:
        raise ValueError("Chưa chọn quốc gia nào.")
    if any(plain(t) in {plain(w) for w in ALL_WORDS} for t in tokens):
        return None
    return list(dict.fromkeys(resolve(t) for t in tokens))


def search(text: str) -> list[str]:
    """Codes whose Vietnamese name, English name or alias contains the text."""
    needle = plain(text)
    if not needle:
        return list(CODES)
    found = {c for name, codes in _LOOSE.items() if needle in name for c in codes}
    if needle.upper() in CODES:
        found.add(needle.upper())
    return sorted(found)


def search_text(code: str) -> str:
    """Every spelling of a country without diacritics, for filtering in the UI."""
    names = {name for name, c in _EXACT.items() if c == code} | {code}
    return " | ".join(sorted(plain(n) for n in names))


def detect(location: str | None) -> set[str]:
    """Countries explicitly named in a free-text location string.

    Two-letter codes are ignored on purpose: "San Francisco, CA" is not Canada.
    """
    found = set()
    for part in re.split(r"[,;/|]", location or ""):
        code = _EXACT.get(_norm(part))
        if code:
            found.add(code)
    return found
