"""Unit tests for config-driven 10-country geographic detection and city normalization."""

import pytest

from crawlers.places import city_norm_in, countries_in


@pytest.mark.parametrize(
    "text, expected_countries",
    [
        # Vietnam Tier 1 & 2
        ("Ho Chi Minh City", {"VN"}),
        ("Thủ Đức, Hồ Chí Minh", {"VN"}),
        ("Cần Thơ", {"VN"}),
        ("Hải Phòng", {"VN"}),
        ("Bình Dương", {"VN"}),
        ("Đồng Nai", {"VN"}),
        ("Bắc Ninh", {"VN"}),
        # Singapore
        ("one-north, Singapore", {"SG"}),
        ("Changi", {"SG"}),
        # China (Latin & Hanzi)
        ("Hangzhou, China", {"CN"}),
        ("Chengdu", {"CN"}),
        ("Xi'an", {"CN"}),
        ("中国杭州市西湖区", {"CN"}),
        ("深圳市南山区", {"CN"}),
        ("上海市浦东新区", {"CN"}),
        # Japan (Latin & Kanji)
        ("Yokohama", {"JP"}),
        ("Shibuya", {"JP"}),
        ("東京都渋谷区", {"JP"}),
        ("大阪府大阪市", {"JP"}),
        # South Korea (Latin & Hangul)
        ("Pangyo", {"KR"}),
        ("Bundang", {"KR"}),
        ("서울 강남구", {"KR"}),
        ("경기도 성남시 판교", {"KR"}),
        # India
        ("Bengaluru", {"IN"}),
        ("Thiruvananthapuram", {"IN"}),
        ("Kolkata", {"IN"}),
        ("Coimbatore", {"IN"}),
        # Australia vs US state WA disambiguation
        ("Perth, Western Australia", {"AU"}),
        ("Gold Coast", {"AU"}),
        ("Seattle, WA", {"US"}),
        ("Bellevue, WA", {"US"}),
        # Germany (English & German umlauts)
        ("München", {"DE"}),
        ("Köln", {"DE"}),
        ("Stuttgart", {"DE"}),
        ("Düsseldorf", {"DE"}),
        ("Nürnberg", {"DE"}),
        # United Kingdom
        ("Birmingham", {"GB"}),
        ("Edinburgh", {"GB"}),
        ("Reading", {"GB"}),
        ("Cambridge, MA", {"US"}),
    ],
)
def test_countries_in_ten_markets_and_native_scripts(text, expected_countries):
    assert countries_in(text) == expected_countries


@pytest.mark.parametrize(
    "text, country, expected_city",
    [
        ("TP.HCM", "VN", "ho_chi_minh"),
        ("Thủ Đức", "VN", "ho_chi_minh"),
        ("Hà Nội", "VN", "ha_noi"),
        ("Đà Nẵng", "VN", "da_nang"),
        ("one-north", "SG", "singapore"),
        ("中国杭州市", "CN", "hangzhou"),
        ("東京都渋谷区", "JP", "tokyo"),
        ("大阪府", "JP", "osaka"),
        ("경기도 성남시 판교", "KR", "pangyo"),
        ("서울 강남구", "KR", "seoul"),
        ("München", "DE", "munich"),
        ("Köln", "DE", "cologne"),
        ("Gurugram", "IN", "ncr_delhi"),
        ("Cambridge, MA", "US", "boston"),
        ("Cambridge", "GB", "cambridge"),
        ("Worldwide", None, None),
    ],
)
def test_city_norm_in(text, country, expected_city):
    assert city_norm_in(text, country) == expected_city
