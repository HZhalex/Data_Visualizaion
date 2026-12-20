"""Which fields of a job ad to keep.

`None` means everything, including fields a source may add later. A restricted
choice never erases what an earlier crawl already saved for the same ad.
"""

# Always kept: the dashboard, the merging and step-02 depend on them.
# "expires" is needed to drop ads a source says must be removed.
CORE = (
    "site",
    "job_url",
    "title",
    "company",
    "country",
    "expires",
    "run_id",
    "scraped_at",
    "sector_tag",
)

# (name, label, note). The percentages were measured on 43,000 ads, 2026-12-08.
OPTIONAL = (
    ("location", "Địa điểm", "có ở 95% tin"),
    (
        "description",
        "Mô tả công việc",
        "92% tin; chiếm khoảng 97% dung lượng; bước phân tích kỹ năng cần nó",
    ),
    ("date_posted", "Ngày đăng", "92% tin"),
    ("work_model", "Remote / Hybrid", "36% tin; thống kê remote trên trang dựa vào đây"),
    ("employment_type", "Loại hợp đồng", "41% tin"),
    ("skills", "Kỹ năng nguồn ghi sẵn", "6% tin"),
    ("salary", "Lương", "4% tin"),
    ("experience_level", "Cấp bậc, kinh nghiệm", "4% tin"),
    ("posted_at", "Đăng cách đây (dạng chữ)", "4% tin, các trang Việt Nam"),
    ("industries", "Ngành", "1% tin"),
    ("role_type", "Nhóm vai trò", "1% tin"),
    ("open_to_countries", "Số nước được ứng tuyển", "dưới 1% tin"),
)
NAMES = tuple(name for name, _, _ in OPTIONAL)


def parse(text: str) -> list | None:
    """ "" or "all" -> None; "none" -> only the core fields; else a checked list."""
    text = text.strip()
    if text in ("", "all"):
        return None
    if text == "none":
        return []
    chosen = [part.strip() for part in text.split(",") if part.strip()]
    unknown = [name for name in chosen if name not in NAMES and name not in CORE]
    if unknown:
        raise ValueError(f"không có trường: {', '.join(unknown)} (có: {', '.join(NAMES)})")
    optional = [name for name in NAMES if name in chosen]
    return None if len(optional) == len(NAMES) else optional


def pick(row: dict, fields: list | None) -> dict:
    """The row with only the wanted fields."""
    if fields is None:
        return row
    keep = {*CORE, *fields}
    if "description" in keep:
        keep.add("description_truncated")
    return {name: value for name, value in row.items() if name in keep}


def combine(old: dict, new: dict, fields: list | None) -> dict:
    """`old` and `new` are {key: row}; the new rows win.

    When only some fields were fetched, the others keep their earlier values.
    """
    if fields is None:
        return {**old, **new}
    return {**old, **{key: {**old.get(key, {}), **row} for key, row in new.items()}}
