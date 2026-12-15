"""Send the saved ads to a store of your choice: MinIO (or any S3) or MongoDB.

Settings live in data/.env.local next to the API keys (the page writes them).
Sending is a separate step over data/raw, safe to repeat: a database that is down
never affects a crawl. Messages never contain a password or a connection string.

    python -m crawlers.storage init-minio    # settings for the bundled MinIO
"""

import gzip
import json
import re
import secrets
import sys
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

from crawlers import fields, paths, sources
from crawlers.base import read_jsonl

TYPES = {"minio": "MinIO / S3", "mongodb": "MongoDB"}
# form field -> (setting name, secret?, default)
SETTINGS = {
    "endpoint": ("MINIO_ENDPOINT", False, ""),
    "access_key": ("MINIO_ACCESS_KEY", True, ""),
    "secret_key": ("MINIO_SECRET_KEY", True, ""),
    "bucket": ("MINIO_BUCKET", False, "jobs"),
    "uri": ("MONGODB_URI", True, ""),
    "password": ("MONGODB_PASSWORD_URL", True, ""),  # kept URL-encoded
    "database": ("MONGODB_DB", False, "jobs"),
    "collection": ("MONGODB_COLLECTION", False, "postings"),
}
BUNDLED = {"minio": "9000", "mongo": "27018"}  # service -> port published on this computer
NEEDED = {"minio": ("endpoint", "access_key", "secret_key"), "mongodb": ("uri",)}
BATCH = 1000
PASSWORD_SLOT = re.compile(r"<(db_)?password>")  # as Atlas writes it


class StorageError(Exception):
    """Its message is safe to show and to log."""


def settings() -> dict:
    kind = sources.get_key("DB_TYPE")
    values = {name: sources.get_key(key) or default for name, (key, _, default) in SETTINGS.items()}
    flags = {"auto": sources.get_key("DB_AUTO") == "1", "slim": sources.get_key("DB_SLIM") == "1"}
    return {**values, **flags, "type": kind if kind in TYPES else ""}


def public() -> dict:
    """What the page may see: never a password, key or connection string."""
    current = settings()
    shown = {name: current[name] for name, (_, secret, _) in SETTINGS.items() if not secret}
    have = {name: bool(current[name]) for name, (_, secret, _) in SETTINGS.items() if secret}
    flags = {name: current[name] for name in ("type", "auto", "slim")}
    return {**shown, "have": have, "address": address(current["uri"]), **flags}


def address(uri: str) -> str:
    """Which server is saved, without user or password; "" when that is not certain."""
    try:
        parts = urlsplit(uri)
    except ValueError:  # e.g. a lone "[": the page must still open, to fix the string
        return ""
    _, at, host = parts.netloc.rpartition("@")
    plain = r"[\w.-]+(:\d+)?(,[\w.-]+(:\d+)?)*"
    # an "@" that is not in the server part means a password cut the address in two
    if parts.scheme not in ("mongodb", "mongodb+srv") or ("@" in uri and not at):
        return ""
    return f"{parts.scheme}://{host}" if re.fullmatch(plain, host) else ""


def save(form: dict) -> None:
    """Keep what the form says; an empty box keeps the stored value."""
    values = {}
    if "type" in form:
        values["DB_TYPE"] = form["type"] if form["type"] in TYPES else "none"
    for flag in ("auto", "slim"):
        if flag in form:
            values[f"DB_{flag.upper()}"] = "1" if form[flag] else "0"
    for name, (key, _, _) in SETTINGS.items():
        values[key] = str(form.get(name) or "")
    # encoded here, so any character survives the settings file and the address
    password = SETTINGS["password"][0]
    values[password] = quote(values[password].strip(), safe="")
    sources.set_keys(values)


def in_docker() -> bool:
    return Path("/.dockerenv").exists()


def reachable(url: str) -> str:
    """The same address works from the container and from the Mac.

    Inside Docker "localhost" is the container itself; outside it the bundled
    services "minio" and "mongo" are on localhost, at the ports compose publishes.
    """
    parts = urlsplit(url)
    userinfo, _, hostport = parts.netloc.rpartition("@")
    host, colon, port = hostport.partition(":")
    if in_docker() and host in ("localhost", "127.0.0.1"):
        host = "host.docker.internal"
    elif not in_docker() and host in BUNDLED:
        host, colon, port = "localhost", ":", BUNDLED[host]
    netloc = f"{userinfo}@{host}{colon}{port}" if userinfo else f"{host}{colon}{port}"
    return urlunsplit(parts._replace(netloc=netloc))


def with_password(uri: str, encoded: str) -> str:
    """Fill the "<db_password>" gap of a string copied from Atlas."""
    if encoded:
        uri = PASSWORD_SLOT.sub(lambda _: encoded, uri)
    if PASSWORD_SLOT.search(uri):
        raise StorageError("chuỗi kết nối còn chữ <db_password>: nhập mật khẩu vào ô Mật khẩu database")
    if "<" in uri or ">" in uri:  # never quote it: what is inside may be the password
        raise StorageError("chuỗi kết nối còn dấu < >: thay cả cụm <...> bằng giá trị thật, bỏ dấu ngoặc")
    return uri


def unique_rows(out_dir: Path, chosen: list | None):
    """One row per ad from data/raw, with every country it was listed for.

    Two passes, so that tens of thousands of long descriptions are never all in memory.
    """
    files = sorted(Path(out_dir).glob("*.jsonl"))
    today = date.today().isoformat()
    best, places = {}, {}
    for number, path in enumerate(files):
        for line, row in enumerate(read_jsonl(path)):
            url = row.get("job_url")
            if not url or (row.get("expires") or today) < today:
                continue
            code = row.get("country", "VN")  # rows without the field are the old VN crawlers'
            if code:
                places.setdefault(url, set()).add(code)
            score = (bool(row.get("description")), sum(v not in (None, "", []) for v in row.values()))
            if url not in best or score > best[url][0]:
                best[url] = (score, number, line)
    wanted = {(number, line) for _, number, line in best.values()}
    for number, path in enumerate(files):
        for line, row in enumerate(read_jsonl(path)):
            if (number, line) not in wanted:
                continue
            countries = sorted(places.get(row["job_url"], ()))
            row = fields.pick(row, chosen)
            row["country"] = row.get("country", "VN") or (countries[0] if countries else None)
            row["countries"] = countries
            yield row


# --- MinIO, or anything else that speaks S3 -------------------------------------

class MinioStore:
    def __init__(self, config: dict, quick: bool = False):
        import certifi
        import urllib3
        from minio import Minio

        address = config["endpoint"].strip().rstrip("/")
        parts = urlsplit(reachable(address if "//" in address else f"http://{address}"))
        if not parts.netloc or parts.path:
            raise StorageError("địa chỉ MinIO phải có dạng http://máy:9000 (cổng API, không phải cổng web)")
        self.host, self.bucket = parts.netloc, config["bucket"]
        http = urllib3.PoolManager(
            timeout=urllib3.Timeout(connect=5, read=10 if quick else 300),
            retries=urllib3.Retry(total=0 if quick else 3, backoff_factor=1),
            cert_reqs="CERT_REQUIRED", ca_certs=certifi.where(),  # for https addresses
        )
        self.client = Minio(
            parts.netloc, access_key=config["access_key"], secret_key=config["secret_key"],
            secure=parts.scheme == "https", http_client=http,
        )

    def check(self) -> str:
        exists = self.client.bucket_exists(self.bucket)
        return f"Kết nối được MinIO tại {self.host}; bucket '{self.bucket}' " + (
            "đã có." if exists else "sẽ được tạo khi đẩy dữ liệu."
        )

    def push(self, rows) -> int:
        """latest/<source>.jsonl.gz, plus a copy under snapshots/<today>/."""
        from minio.commonconfig import CopySource

        if not self.client.bucket_exists(self.bucket):
            self.client.make_bucket(self.bucket)
        total = 0
        with tempfile.TemporaryDirectory() as folder:
            writers = {}
            try:
                for row in rows:
                    site = "".join(c for c in str(row.get("site")) if c.isalnum() or c in "-_") or "other"
                    if site not in writers:
                        writers[site] = gzip.open(Path(folder) / site, "wt", encoding="utf-8")
                    writers[site].write(json.dumps(row, ensure_ascii=False) + "\n")
                    total += 1
            finally:
                for writer in writers.values():
                    writer.close()
            today = date.today().isoformat()
            for site in sorted(writers):
                name = f"latest/{site}.jsonl.gz"
                self.client.fput_object(
                    self.bucket, name, str(Path(folder) / site), content_type="application/gzip"
                )
                self.client.copy_object(
                    self.bucket, f"snapshots/{today}/{site}.jsonl.gz", CopySource(self.bucket, name)
                )
                print(f"[minio] đã tải lên {self.bucket}/{name}", flush=True)
        return total


# --- MongoDB --------------------------------------------------------------------

def as_date(value):
    """ISO text -> a real date, so the database can sort and group by it."""
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return value
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def mongo_update(row: dict, now: datetime) -> tuple[dict, dict]:
    """(filter, update) for one ad. Fields not sent keep their stored values."""
    values = {k: v for k, v in row.items() if k not in ("job_url", "countries", "country")}
    if values.get("date_posted"):
        values["date_posted"] = as_date(values["date_posted"])
    values["last_seen"] = now
    first = {"first_seen": now}
    (values if row.get("country") else first)["country"] = row.get("country")
    update = {"$set": values, "$setOnInsert": first,
              "$addToSet": {"countries": {"$each": row.get("countries") or []}}}
    return {"job_url": row["job_url"]}, update


class MongoStore:
    def __init__(self, config: dict, quick: bool = False):
        from pymongo import MongoClient

        uri = with_password(config["uri"], config.get("password", ""))
        try:
            self.client = MongoClient(
                reachable(uri), serverSelectionTimeoutMS=5000 if quick else 15000,
                appname="job-crawler",
            )
        except Exception:  # noqa: BLE001 - the library's message may quote the URI
            raise StorageError(
                "chuỗi kết nối MongoDB không hợp lệ, hoặc không tìm thấy tên máy chủ"
            ) from None
        self.database, self.collection = config["database"], config["collection"]

    def check(self) -> str:
        self.client.admin.command("ping")
        count = self.client[self.database][self.collection].estimated_document_count()
        return f"Kết nối được MongoDB; {self.database}.{self.collection} đang có {count} tin."

    def push(self, rows) -> int:
        from pymongo import UpdateOne

        target = self.client[self.database][self.collection]
        target.create_index("job_url", unique=True)
        now, batch, total = datetime.now(timezone.utc), [], 0
        for row in rows:
            batch.append(UpdateOne(*mongo_update(row, now), upsert=True))
            if len(batch) == BATCH:
                total += self._send(target, batch)
                print(f"[mongodb] đã đẩy {total} tin", flush=True)
                batch = []
        if batch:
            total += self._send(target, batch)
        # A source requires expired ads to be removed.
        target.delete_many({"site": "himalayas", "expires": {"$lt": date.today().isoformat()}})
        return total

    @staticmethod
    def _send(target, batch: list) -> int:
        target.bulk_write(batch, ordered=False)
        return len(batch)


STORES = {"minio": MinioStore, "mongodb": MongoStore}


def explain(exc: Exception) -> str:
    """A safe, plain reason. Library messages are not passed through."""
    code = getattr(exc, "code", None)
    name = type(exc).__name__
    if code in ("InvalidAccessKeyId", "SignatureDoesNotMatch", "AccessDenied", 18, 13):
        return "sai tài khoản/mật khẩu (access key, secret key) hoặc không đủ quyền"
    # Other refusals by MongoDB. Hosted services reuse codes, so name every likely cause.
    if name in ("OperationFailure", "BulkWriteError"):
        return (f"máy chủ MongoDB từ chối (mã {code}): kiểm tra tài khoản/mật khẩu, quyền ghi, "
                "và dung lượng còn trống (Atlas gói miễn phí chỉ 512 MB)")
    cause = f"{name} {type(getattr(exc, 'reason', None)).__name__} {exc}"
    if "CERTIFICATE_VERIFY_FAILED" in cause:
        return "lỗi HTTPS/TLS: không xác minh được chứng chỉ của máy chủ (tự ký?)"
    if name == "ServerSelectionTimeoutError":  # Atlas turns away an unlisted IP during TLS
        return ("không kết nối được: kiểm tra địa chỉ, cổng, máy chủ đã chạy chưa; "
                "với Atlas, thêm IP của bạn vào Network Access")
    if "SSL" in cause:
        return "lỗi HTTPS: chứng chỉ không hợp lệ (tự ký?) hoặc máy chủ dùng http, không phải https"
    if name in ("MaxRetryError", "NewConnectionError", "AutoReconnect", "ConnectTimeoutError"):
        return "không kết nối được: kiểm tra địa chỉ, cổng, và máy chủ đã chạy chưa"
    if name in ("ModuleNotFoundError", "ImportError"):
        return "thiếu thư viện: cài lại bằng requirements.txt"
    return f"{name}{f' ({code})' if code else ''}"


def open_store(quick: bool = False):
    config = settings()
    if not config["type"]:
        raise StorageError("chưa chọn database (nút Database trên trang)")
    missing = [SETTINGS[n][0] for n in NEEDED[config["type"]] if not config[n]]
    if missing:
        raise StorageError(f"chưa nhập: {', '.join(missing)}")
    return STORES[config["type"]](config, quick)


def check() -> str:
    try:
        return open_store(quick=True).check()
    except StorageError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise StorageError(explain(exc)) from None


def push(out_dir: Path, chosen: list | None) -> int:
    """Everything that is saved, unless the user asked for the chosen fields only.

    Otherwise unticking a box for a crawl would replace the full files in the store.
    """
    if not settings()["slim"]:
        chosen = None
    try:
        return open_store().push(unique_rows(out_dir, chosen))
    except StorageError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise StorageError(explain(exc)) from None


def init_minio() -> None:
    """Make a password for the bundled MinIO and point the crawler at it."""
    data = paths.home() / "data"
    data.mkdir(parents=True, exist_ok=True)
    server_file = data / "minio.env"
    if not server_file.exists():
        server_file.touch(mode=0o600)
        server_file.write_text(
            f"MINIO_ROOT_USER=jobcrawler\nMINIO_ROOT_PASSWORD={secrets.token_urlsafe(18)}\n",
            encoding="utf-8",
        )
    server = dict(line.split("=", 1) for line in server_file.read_text("utf-8").split("\n") if "=" in line)
    current = settings()
    if current["endpoint"] and current["endpoint"] != "http://minio:9000":
        print("Đã có cấu hình MinIO khác trong data/.env.local, giữ nguyên.")
        return
    save({"type": "minio", "endpoint": "http://minio:9000",
          "access_key": server["MINIO_ROOT_USER"], "secret_key": server["MINIO_ROOT_PASSWORD"]})
    print("Xong. Tài khoản đăng nhập MinIO nằm trong data/minio.env.\n"
          "Chạy:  docker compose --profile minio up -d\n"
          "Web:   http://localhost:9001")


if __name__ == "__main__":
    if sys.argv[1:] != ["init-minio"]:
        sys.exit(__doc__)
    init_minio()
