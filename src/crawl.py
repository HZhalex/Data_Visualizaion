"""Crawl IT job postings for any market.

    python src/crawl.py                                  # hỏi từng bước
    python src/crawl.py -c Anh Mỹ "Thái Lan"
    python src/crawl.py -c "tất cả" --limit 200
    python src/crawl.py -c Đức --keywords python,devops
    python src/crawl.py -c Thái --sources linkedin       # trình duyệt, đăng nhập tay
    python src/crawl.py --list-sources

Output: data/raw/<source>-<country>.jsonl (Vietnamese boards keep data/raw/<board>.jsonl),
which step-02-dedupe.py picks up.
"""

import argparse
import json
import os
import subprocess
import sys
from contextlib import suppress
from datetime import date, datetime
from pathlib import Path

from crawlers import bulk, countries, fields, paths, storage
from crawlers.base import read_jsonl
from crawlers.sources import API_SOURCES, KEYED, REMOTE_ONLY, SourceStop

VN_BOARDS = ("itviec", "topdev", "vietnamworks", "topcv")
INTERACTIVE = ("topcv", "linkedin")  # need a human at the browser
# Not run unless named: the interactive ones, and remotive (few jobs, tight call limit).
OPT_IN = ("allcompanies", *INTERACTIVE, "remotive")  # allcompanies: takes hours
ALL_SOURCES = (
    "allcompanies", *(s for s in API_SOURCES if s not in KEYED), *VN_BOARDS, "linkedin", *KEYED,
)
DEFAULT_SOURCES = tuple(s for s in ALL_SOURCES if s not in OPT_IN)

DESCRIBE = {
    "allcompanies": "trang tuyển dụng của hơn 11.000 công ty: nhiều tin nhất, chạy vài giờ; "
    "đặt giới hạn 0 để lấy hết",
    "jobtech": "Thụy Điển (dữ liệu việc làm công, CC0); không cần key; khoảng 2.500 tin IT",
    "himalayas": "CHỈ tin remote, theo nước; không cần key; khoảng 120-150 tin/nước",
    "remoteok": "CHỈ tin remote, vài chục tin IT mới nhất, đa số không ghi nước; không cần key",
    "companies": "tin tại chỗ từ trang tuyển dụng của hơn 80 công ty công nghệ; không cần key; vài phút",
    "adzuna": "19 nước; cần key miễn phí; mô tả bị cắt ngắn",
    "jooble": "mỗi nước một key miễn phí (100 request/ngày); mô tả bị cắt ngắn",
    "arbeitnow": "Đức, Anh, Hà Lan, Pháp, Thụy Sĩ; không cần key",
    "jobicy": "CHỈ tin remote, khoảng 50 nước; không cần key",
    "remotive": "CHỈ tin remote; không cần key; rất ít tin",
    "itviec": "Việt Nam (mở Chrome)",
    "topdev": "Việt Nam (mở Chrome); trang này trộn mọi ngành, phần lớn tin không phải IT",
    "vietnamworks": "Việt Nam (API của trang)",
    "topcv": "Việt Nam; tự bấm qua trang, Ctrl+C để xong",
    "linkedin": "mọi nước; đăng nhập tay, tự cuộn, Ctrl+C để sang nước kế",
}


def state_of(status: str) -> str:
    if status.startswith("ok"):
        return "ok"
    if status == "đã dừng":
        return "stopped"
    if status.startswith(("lỗi", "429", "HTTP", "phản hồi")):
        return "error"
    return "skipped"


class Report(list):
    """The run's result table, also saved as JSON so the app can show it live.

    The file sits next to data/raw, never inside: step-02 reads every .jsonl there.
    """

    def __init__(self, path: Path):
        super().__init__()
        self.path = path
        self.current = None
        self.started = datetime.now().isoformat(timespec="seconds")
        self.finished = None

    def begin(self, name: str, code: str | None) -> None:
        self.current = {"source": name, "market": countries.label(code)}
        self.save()

    def append(self, item: tuple) -> None:
        super().append(item)
        self.current = None
        self.save()

    def finish(self) -> None:
        self.current = None
        self.finished = datetime.now().isoformat(timespec="seconds")
        self.save()

    def save(self) -> None:
        rows = [
            {
                "source": name,
                "market": countries.label(code) if code or count else "-",
                "count": count,
                "status": status,
                "state": state_of(status),
            }
            for name, code, count, status in self
        ]
        data = {
            "started": self.started,
            "finished": self.finished,
            "current": self.current,
            "rows": rows,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        part = self.path.with_name(self.path.name + ".part")
        part.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        part.replace(self.path)


def begin(report: list, name: str, code: str | None) -> None:
    if isinstance(report, Report):
        report.begin(name, code)


def write_rows(path: Path, rows: list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    today = date.today().isoformat()  # some sources require dropping expired ads
    rows = [r for r in rows if not r.get("expires") or r["expires"] >= today]
    part = path.with_name(path.name + ".part")
    with part.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    part.replace(path)


def run_api(name, selection, keywords, limit, out_dir, report, chosen=None) -> None:
    targets_fn, fetch_fn = API_SOURCES[name]
    try:
        targets, skipped = targets_fn(selection)
    except SourceStop as exc:
        report.append((name, None, 0, str(exc)))
        return
    for code, reason in skipped.items():
        report.append((name, code, 0, reason))

    for target in targets:
        path = out_dir / f"{name}-{target or 'ALL'}.jsonl"
        rows, status, stop, interrupted = {}, "ok", False, False
        print(f"[{name}] {countries.label(target)} ...", flush=True)
        begin(report, name, target)
        try:
            for row in fetch_fn(target, keywords, limit):
                if row["job_url"]:
                    rows.setdefault(row["job_url"], fields.pick(row, chosen))
                if limit and len(rows) >= limit:
                    break
        except SourceStop as exc:
            status, stop = str(exc), exc.fatal
        except KeyboardInterrupt as exc:
            status, interrupted = "đã dừng", True
            for row in getattr(exc, "rows", [])[: limit or None]:  # see sources.Stopped
                if row["job_url"]:
                    rows.setdefault(row["job_url"], fields.pick(row, chosen))
        except Exception as exc:  # noqa: BLE001 - one source must not end the run
            status = f"lỗi: {type(exc).__name__}"

        if rows:
            saved = list(rows.values())
            # Only a full run replaces the file; a failed, stopped, limited, keyword
            # or some-fields run is added to it, so an earlier crawl never shrinks.
            if status != "ok" or limit or keywords or chosen is not None:
                old = {r["job_url"]: r for r in read_jsonl(path)}
                saved = list(fields.combine(old, rows, chosen).values())
            write_rows(path, saved)
        report.append((name, target, len(rows), status))
        if interrupted:
            raise KeyboardInterrupt
        if stop:
            break


def run_all_companies(selection, args, out_dir, report) -> None:
    begin(report, "allcompanies", None)
    counts, status, stopped = bulk.run(
        selection, args.keywords, args.limit, out_dir, write_rows, args.fields
    )
    if selection is None:  # one line, not one per country found
        counts = {None: sum(counts.values())}
    for code, count in counts.items():
        report.append(("allcompanies", code, count, status))
    if stopped:
        raise KeyboardInterrupt


def module_command(cmd: list) -> list:
    # Inside the packaged app sys.executable is the app itself, which has no -m.
    flag = "--run-module" if paths.FROZEN else "-m"
    return [sys.executable, flag, *cmd]


def run_module(cmd: list, interactive: bool) -> int:
    env = dict(os.environ)
    if not paths.FROZEN:  # the data folder may differ from the code folder
        env["PYTHONPATH"] = os.pathsep.join(
            filter(None, [str(paths.CODE_DIR), env.get("PYTHONPATH")])
        )
    proc = subprocess.Popen(module_command(cmd), cwd=paths.home(), env=env)
    while True:
        try:
            return proc.wait()
        except KeyboardInterrupt:
            if not interactive:
                proc.terminate()
                with suppress(subprocess.TimeoutExpired):
                    proc.wait(timeout=15)  # let it finish writing before we read
                raise
            # The child treats Ctrl+C as "finished", so let it save and exit.


def save_part(path: Path, part: Path, complete: bool, chosen=None) -> int:
    """Move a board crawler's output into place; returns how many jobs it got.

    A full run replaces the file. A failed, stopped or limited one is added to what
    was there, so nothing fetched is lost and an earlier crawl does not shrink.
    """
    rows = {}
    if part.exists():
        for line in part.read_text(encoding="utf-8").split("\n"):  # not at U+2028
            with suppress(ValueError, KeyError):  # a line cut off mid-write
                row = json.loads(line)
                rows[row["job_url"]] = fields.pick(row, chosen)
    if not rows:
        return 0
    full = complete and chosen is None
    old = {} if full else {r["job_url"]: r for r in read_jsonl(path)}
    write_rows(path, list(fields.combine(old, rows, chosen).values()))  # temp file = `part`
    part.unlink(missing_ok=True)
    return len(rows)


def trim_new(path: Path, before: set, chosen) -> None:
    """The browse-by-hand crawlers write whole rows: trim the ones they just added."""
    if chosen is None or not path.exists():
        return
    rows = read_jsonl(path)
    write_rows(path, [r if r["job_url"] in before else fields.pick(r, chosen) for r in rows])


def run_board(name, args, out_dir, report) -> None:
    begin(report, name, "VN")
    path = out_dir / f"{name}.jsonl"
    cmd = [f"crawlers.{name}"]
    if args.headless and name != "vietnamworks":  # it has no such flag
        cmd.append("--headless")
    if name == "topcv":
        before = {r["job_url"] for r in read_jsonl(path)}
        code = run_module([*cmd, "--out", str(path)], interactive=True)
        trim_new(path, before, args.fields)
        count = len(read_jsonl(path))
    else:
        # These crawlers delete --out first, so write elsewhere until they are done.
        part = path.with_name(path.name + ".part")
        part.unlink(missing_ok=True)
        if args.limit:
            cmd += ["--limit", str(args.limit)]
        try:
            code = run_module([*cmd, "--out", str(part)], interactive=False)
        except KeyboardInterrupt:
            report.append((name, "VN", save_part(path, part, False, args.fields), "đã dừng"))
            raise
        count = save_part(path, part, code == 0 and not args.limit, args.fields)
    status = "ok" if code == 0 else f"lỗi (mã thoát {code})"
    if args.keywords:
        status += "; bỏ qua --keywords"
    report.append((name, "VN", count, status))


def run_linkedin(selection, args, out_dir, report) -> None:
    for code in [None] if selection is None else selection:
        suffix = "" if code == "VN" else f"-{code or 'ALL'}"
        path = out_dir / f"linkedin{suffix}.jsonl"
        cmd = ["crawlers.linkedin", "--country", code or "all", "--out", str(path)]
        if args.keywords:
            cmd += ["--keywords", " OR ".join(args.keywords)]
        print(
            f"[linkedin] {countries.label(code)}: Ctrl+C (trong app: Dừng) khi xong.",
            flush=True,
        )
        begin(report, "linkedin", code)
        before = {r["job_url"] for r in read_jsonl(path)}
        exit_code = run_module(cmd, interactive=True)
        trim_new(path, before, args.fields)
        status = "ok" if exit_code == 0 else f"lỗi (mã thoát {exit_code})"
        report.append(("linkedin", code, len(read_jsonl(path)), status))


def run_push(chosen, out_dir, report) -> None:
    """Send the saved ads to the database set up in data/.env.local."""
    name = f"db:{storage.settings()['type'] or '?'}"
    begin(report, name, None)
    count, status = 0, "ok"
    try:
        count = storage.push(out_dir, chosen)
    except storage.StorageError as exc:
        status = f"lỗi: {exc}"
    except KeyboardInterrupt:
        report.append((name, None, 0, "đã dừng"))
        raise
    except Exception as exc:  # noqa: BLE001 - never let it spoil the crawl's report
        status = f"lỗi: {type(exc).__name__}"  # the message may hold the password
    report.append((name, None, count, status))
    print(f"[{name}] {count} tin, {status}", flush=True)


def ask_selection() -> list[str] | None:
    print("Chọn thị trường: tên nước (Anh, Mỹ, Thái, Nhật, ...), cách nhau bằng dấu phẩy,")
    print("hoặc 'tất cả'.")
    while True:
        try:
            return countries.parse_selection(input("> "))
        except ValueError as exc:
            print(exc)


def print_report(report: list, selection) -> None:
    print(f"\n{'nguồn':<13}{'thị trường':<28}{'số tin':>7}  trạng thái")
    for name, code, count, status in report:
        market = countries.label(code)
        if code is None and not count and status != "ok":  # about the whole source
            market = "-"
        print(f"{name:<13}{market:<28}{count:>7}  {status}")
    crawled = [r[2] for r in report if not r[0].startswith("db:")]
    if crawled:
        print(f"tổng: {sum(crawled)} tin (chưa bỏ trùng)")

    for code in selection or []:
        mine = [r for r in report if r[1] == code and r[0] not in REMOTE_ONLY]
        local = sum(r[2] for r in mine)
        failed = [r[0] for r in mine if r[3].startswith(("lỗi", "429", "HTTP"))]
        if not local and failed:
            print(f"\nCHÚ Ý: {countries.label(code)}: nguồn bị lỗi: {', '.join(failed)}.")
        elif not local and any(r[0] == "linkedin" for r in mine):
            print(
                f"\nCHÚ Ý: {countries.label(code)}: LinkedIn không trả tin nào. Đăng nhập "
                f"trong cửa sổ trình duyệt, hoặc thử lại sau nếu trang trống."
            )
        elif not local:
            print(
                f"\nCHÚ Ý: {countries.label(code)} không có tin tại chỗ nào (chỉ remote, "
                f"nếu có). Thêm JOOBLE_API_KEY_{code} vào data/.env.local, hoặc chạy "
                f"--sources linkedin."
            )


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("-c", "--country", nargs="+", help="tên nước, mã ISO, hoặc 'tất cả'")
    parser.add_argument(
        "--sources",
        default="",
        help=f"mặc định: {','.join(DEFAULT_SOURCES)}",
    )
    parser.add_argument("--keywords", default="", help="cách nhau bằng dấu phẩy")
    parser.add_argument(
        "--limit", type=int, default=100, help="tối đa mỗi nguồn mỗi nước; 0 = hết"
    )
    parser.add_argument("--out-dir", default="data/raw")
    parser.add_argument("--headless", action="store_true", help="cho itviec/topdev")
    parser.add_argument("--list-sources", action="store_true")
    parser.add_argument(
        "--fields", default="",
        help=f"trường muốn lưu, cách nhau bằng dấu phẩy ({', '.join(fields.NAMES)}); "
        "bỏ trống = tất cả, 'none' = chỉ chức danh/công ty/nước/link",
    )
    parser.add_argument("--push", action="store_true", help="crawl xong thì đẩy lên database")
    parser.add_argument("--push-only", action="store_true", help="chỉ đẩy dữ liệu đã có")
    args = parser.parse_args()

    if args.list_sources:
        for name in ALL_SOURCES:
            opt = " [phải gọi tên bằng --sources]" if name in OPT_IN else ""
            print(f"{name:<13}{DESCRIBE[name]}{opt}")
        return

    if args.limit < 0:
        parser.error("--limit phải >= 0")
    args.keywords = [k.strip() for k in args.keywords.split(",") if k.strip()]
    try:
        args.fields = fields.parse(args.fields)
    except ValueError as exc:
        parser.error(str(exc))
    sources = [s.strip() for s in args.sources.split(",") if s.strip()]
    unknown = [s for s in sources if s not in ALL_SOURCES]
    if unknown:
        parser.error(f"không có nguồn: {', '.join(unknown)}")

    if args.push_only:
        selection = None
    elif args.country:
        try:
            selection = countries.parse_selection(",".join(args.country))
        except ValueError as exc:
            parser.error(str(exc))
    elif sys.stdin.isatty():
        selection = ask_selection()
    else:
        parser.error("cần --country")

    if not args.push_only:
        chosen = "Tất cả" if selection is None else ", ".join(map(countries.label, selection))
        print(f"Thị trường: {chosen}\n", flush=True)
    if args.fields is not None:
        print(f"Chỉ lưu thêm các trường: {', '.join(args.fields) or '(chỉ trường bắt buộc)'}\n")

    # Resolve against the caller's folder before moving to the project folder.
    out_dir = Path(args.out_dir)
    if args.out_dir != "data/raw":
        out_dir = out_dir.resolve()
    paths.home().mkdir(parents=True, exist_ok=True)
    os.chdir(paths.home())

    report = Report(out_dir.parent / "last-run.json")
    report.save()
    try:
        for name in [] if args.push_only else sources or DEFAULT_SOURCES:
            if name == "allcompanies":
                run_all_companies(selection, args, out_dir, report)
            elif name in API_SOURCES:
                run_api(name, selection, args.keywords, args.limit, out_dir, report, args.fields)
            elif name in VN_BOARDS:
                if selection is None or "VN" in selection:
                    run_board(name, args, out_dir, report)
                elif sources:
                    report.append((name, None, 0, "chỉ dùng cho Việt Nam"))
            else:
                run_linkedin(selection, args, out_dir, report)
        if args.push or args.push_only:  # not after Stop: the user wants it over
            run_push(args.fields, out_dir, report)
    except KeyboardInterrupt:
        print("\nĐã dừng.")
    report.finish()
    print_report(report, selection)


if __name__ == "__main__":
    main()
