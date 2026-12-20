"""The "allcompanies" source: every board in boards.txt. It takes hours.

The three platforms are read side by side, each at the usual polite pace. Results
are saved in small batches ("shards"), so Stop or a crash loses little, and a
rerun on the same day carries on with the batches that are still missing.
"""

import json
import threading
import time
import zlib
from pathlib import Path

from crawlers import companies, countries, fields, sources
from crawlers.base import read_jsonl

BOARDS_FILE = Path(__file__).with_name("boards.txt")
SHARDS = 40
FRESH_SECONDS = 20 * 3600
LEVER_EU = "https://api.eu.lever.co/v0/postings/{}?mode=json"


def all_boards() -> dict:
    """{platform: [board]}: the discovered list plus the hand-picked and your own."""
    pairs = [
        tuple(line.split(":", 1))
        for line in BOARDS_FILE.read_text("utf-8").splitlines()
        if line and not line.startswith("#")
    ]
    unique = {}
    for platform, board in [*companies.board_list(), *pairs]:
        unique.setdefault((platform, board.lower()), board)
    grouped = {platform: [] for platform in sources.BOARD_URLS}
    for (platform, _), board in unique.items():
        grouped[platform].append(board)
    return grouped


def shard_of(board: str) -> int:
    return zlib.crc32(board.lower().encode()) % SHARDS  # stays put when the list grows


def download(platform: str, board: str) -> list:
    """[(countries, job)]; empty when the company has closed its board."""
    urls = [sources.BOARD_URLS[platform]]
    if platform == "lever":
        urls.append(LEVER_EU)
    for url in urls:
        try:
            data = sources.request_json("GET", url.format(board))
        except sources.SourceStop as exc:
            if str(exc) == "HTTP 404":
                continue
            raise
        return list(sources.BOARD_PARSERS[platform](board, data))
    return []


def file_tag(selection, keywords) -> str:
    """ "" for the worldwide run, "-TH+VN" for countries, plus "-k..." for keywords."""
    tag = ""
    if selection:
        codes = "+".join(sorted(selection))
        tag = f"-{codes}" if len(selection) <= 5 else f"-c{zlib.crc32(codes.encode()):08x}"
    if keywords:
        tag += f"-k{zlib.crc32(','.join(keywords).encode()):08x}"
    return tag


def board_rows(platform: str, board: str, selection, keywords) -> list:
    rows = []
    for found, job in download(platform, board):
        title = job["title"] or ""
        if not job["job_url"] or not (
            sources.keyword_match(keywords, title) if keywords else sources.IT_TITLE.search(title)
        ):
            continue
        if selection is None:
            codes = [next(iter(found)) if len(found) == 1 else None]
        else:
            codes = [c for c in selection if c in found]
        for code in codes:
            rows.append(
                sources.make_row(
                    platform,
                    job["job_url"],
                    country=code,
                    **{k: v for k, v in job.items() if k != "job_url"},
                )
            )
    return rows


class Run:
    def __init__(self, selection, keywords, limit, out_dir: Path, write_rows, chosen=None):
        self.selection, self.keywords, self.limit = selection, keywords, limit
        self.fields = chosen
        self.out_dir, self.write_rows = out_dir, write_rows
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.counts = {}  # {country or None: jobs}
        self.total = self.failed = 0
        self.blocked = []
        self.state_file = out_dir.parent / "allcompanies.json"
        wanted = [selection and sorted(selection), list(keywords)]
        self.filter = json.dumps(wanted if chosen is None else [*wanted, chosen])
        self.tag = file_tag(selection, keywords)  # a filtered run has files of its own
        try:
            self.state = json.loads(self.state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.state = {}

    def path(self, name: str) -> Path:
        return self.out_dir / f"allcompanies{self.tag}-{name}.jsonl"

    def fresh(self, name: str) -> bool:
        entry = self.state.get(self.path(name).stem) or {}
        return (
            entry.get("filter") == self.filter
            and time.time() - entry.get("at", 0) < FRESH_SECONDS
            and self.path(name).exists()
        )

    def save(self, name: str, rows: list, complete: bool) -> None:
        """A complete batch with every field replaces its file; anything else adds to it."""
        path = self.path(name)
        key = lambda r: (r["job_url"], r["country"])  # noqa: E731
        replace = complete and self.fields is None
        old = {} if replace else {key(r): r for r in read_jsonl(path)}
        merged = fields.combine(old, {key(r): r for r in rows}, self.fields)
        if merged or complete:
            self.write_rows(path, list(merged.values()))
        if complete:
            with self.lock:
                self.state[path.stem] = {"filter": self.filter, "at": time.time()}
                self.state_file.write_text(json.dumps(self.state), encoding="utf-8")

    def count(self, rows: list) -> list:
        """Add to the totals; returns the rows that still fit under the limit."""
        with self.lock:
            if self.limit:
                rows = rows[: max(self.limit - self.total, 0)]
            for row in rows:
                self.counts[row["country"]] = self.counts.get(row["country"], 0) + 1
            self.total += len(rows)
            if self.limit and self.total >= self.limit:
                self.stop.set()
        return rows

    def platform(self, platform: str, boards: list) -> None:
        shards = [[] for _ in range(SHARDS)]
        for board in boards:
            shards[shard_of(board)].append(board)
        done = 0
        for number, members in enumerate(shards):
            name = f"{platform}-{number:02d}"
            if self.fresh(name):
                done += len(members)
                continue
            rows, complete = [], True
            try:
                for board in members:
                    if self.stop.is_set():
                        complete = False
                        break
                    try:
                        found = board_rows(platform, board, self.selection, self.keywords)
                        rows += self.count([fields.pick(r, self.fields) for r in found])
                    except sources.SourceStop as exc:
                        complete = False
                        with self.lock:
                            self.failed += 1
                        if exc.fatal:  # refused or rate limited: leave that platform alone
                            self.blocked.append(f"{platform}: {exc}")
                            return
                    except Exception:  # noqa: BLE001 - one odd board must not end the batch
                        complete = False
                        with self.lock:
                            self.failed += 1
                    done += 1
                    if done % 100 == 0:
                        print(
                            f"[allcompanies] {platform}: {done}/{len(boards)} công ty, "
                            f"tổng {self.total} tin",
                            flush=True,
                        )
            finally:
                self.save(name, rows, complete and not self.limit)
            if self.stop.is_set():
                return


def run(
    selection, keywords, limit, out_dir: Path, write_rows, chosen=None
) -> tuple[dict, str, bool]:
    """({country: jobs}, status, stopped by the user)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    job = Run(selection, keywords, limit, out_dir, write_rows, chosen)
    grouped = all_boards()
    total_boards = sum(map(len, grouped.values()))
    print(
        f"[allcompanies] {total_boards} công ty, mất vài giờ. Bấm Dừng lúc nào cũng được: "
        "tin đã lấy được giữ lại, chạy lại trong ngày sẽ làm tiếp.",
        flush=True,
    )
    threads = [
        threading.Thread(target=job.platform, args=item, daemon=True) for item in grouped.items()
    ]
    for thread in threads:
        thread.start()
    stopped = False
    while any(t.is_alive() for t in threads):
        try:
            for thread in threads:
                thread.join(0.2)
        except KeyboardInterrupt:
            print("[allcompanies] đang dừng và lưu ...", flush=True)
            stopped = True
            job.stop.set()
    if job.failed:
        print(f"[allcompanies] {job.failed} công ty không đọc được", flush=True)
    status = "đã dừng" if stopped else "; ".join(job.blocked) or "ok"
    if job.blocked and not stopped:
        status = f"lỗi: {status}"
    skipped = [n for n in job.state if job.state[n].get("filter") == job.filter]  # done before
    if not job.total and skipped and status == "ok":
        status = "ok; các lô đã lấy trong 20 giờ qua được giữ nguyên"
    if selection is not None:
        for code in selection:
            job.counts.setdefault(code, 0)
        print(f"[allcompanies] {', '.join(countries.label(c) for c in selection)}", flush=True)
    return job.counts or {None: 0}, status, stopped
