import base64
import binascii
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
import hashlib
import hmac
from http.cookies import CookieError, SimpleCookie
from io import BytesIO
import json
import logging
from pathlib import Path
import re
import secrets
import sqlite3
import time
from unicodedata import category as unicode_category, normalize
from urllib.parse import parse_qs, quote, unquote, urlsplit
from zipfile import ZIP_STORED, ZipFile

import account_admin
import registration
import site_content
import xiaoyou
from image_metadata import images_by_parent


SITE = Path(__file__).resolve().parent
SESSION_COOKIE = "association_session"
SESSION_SECONDS = 7 * 24 * 60 * 60
IMAGE_LIMIT = 4 * 1024 * 1024
FILE_LIMIT = 8 * 1024 * 1024
REQUEST_LIMIT = (FILE_LIMIT + 2) // 3 * 4 + 65536
PASSWORD_ROUNDS = 600_000
USERNAME = re.compile(r"[a-zA-Z0-9_\-\u4e00-\u9fff]{3,24}")
POST_CATEGORIES = {"学习交流", "竞赛经验", "项目实践", "协会日常"}
RESOURCE_CATEGORIES = {"课程资料", "算法训练", "项目参考", "其他资料"}
IMAGE_TYPES = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".webp": "image/webp", ".gif": "image/gif",
}
RESOURCE_TYPES = {
    ".pdf", ".docx", ".pptx", ".xlsx", ".zip", ".txt", ".md", ".csv",
    ".py", ".c", ".cpp", ".h", ".java", ".json", *IMAGE_TYPES,
}
PUBLIC_FILES = {
    "/login.html": "text/html; charset=utf-8",
    "/styles.css": "text/css; charset=utf-8",
    "/xiaoyou.css": "text/css; charset=utf-8",
    "/xiaoyou.js": "text/javascript; charset=utf-8",
    "/script.js": "text/javascript; charset=utf-8",
    "/agi-robot.js": "text/javascript; charset=utf-8",
    "/site-build/community.js": "text/javascript; charset=utf-8",
    "/site-build/portal.js": "text/javascript; charset=utf-8",
    "/favicon.ico": "image/x-icon",
    "/assets/association-logo.png": "image/png",
    "/assets/association-logo-144.png": "image/png",
    "/assets/login-gate.webp": "image/webp",
}
MEMBER_PAGES = {
    "/index.html", "/about.html", "/activities.html", "/competitions.html",
    "/honors.html", "/featured.html", "/archive.html", "/member.html",
    "/red-culture.html", "/agi.html",
}
ASSET = re.compile(r"/assets/(?:archive/|carousel/)?[a-z0-9-]+\.(?:webp|png)")
STATIC_LINK = re.compile(rb'\b(?:src|href)="([a-zA-Z0-9./_-]+)"')
ENTRY_COLUMNS = """
    entries.id, kind, category, title, body, created_at, owner_id,
    username AS author, filename, hidden, featured
"""


class RequestError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


@contextmanager
def database(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    try:
        with db:
            yield db
    finally:
        db.close()


def initialize(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with database(path) as db:
        db.execute("PRAGMA journal_mode = WAL")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY, username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                salt BLOB NOT NULL, password BLOB NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('member', 'admin'))
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
                expires_at INTEGER NOT NULL, last_seen INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS entries (
                id INTEGER PRIMARY KEY, owner_id INTEGER NOT NULL REFERENCES users(id),
                kind TEXT NOT NULL CHECK (kind IN ('post', 'resource')),
                category TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL,
                created_at INTEGER NOT NULL, filename TEXT, media_type TEXT, attachment BLOB,
                hidden INTEGER NOT NULL DEFAULT 0, featured INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS entry_sequence (
                id INTEGER PRIMARY KEY CHECK (id = 1), last_id INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS entry_images (
                entry_id INTEGER NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
                position INTEGER NOT NULL CHECK (position > 0),
                filename TEXT NOT NULL, media_type TEXT NOT NULL, attachment BLOB NOT NULL,
                PRIMARY KEY (entry_id, position)
            );
            INSERT OR IGNORE INTO entry_sequence (id, last_id) VALUES (1, 0);
        """)
        account_admin.initialize(db)
        registration.initialize(db)
        site_content.initialize(db, SITE / "site-content-seed.json")


def hash_password(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PASSWORD_ROUNDS)


def validate_username(username):
    if not isinstance(username, str) or not USERNAME.fullmatch(username):
        raise RequestError(400, "用户名需为 3–24 个字符，可使用中文、字母、数字、短横线和下划线。")


def validate_account(username, password):
    validate_username(username)
    if not isinstance(password, str) or not 8 <= len(password) <= 128:
        raise RequestError(400, "密码长度需为 8–128 个字符。")
    try:
        password.encode("utf-8")
    except UnicodeEncodeError as error:
        raise RequestError(400, "密码包含不支持的字符。") from error


def insert_user(db, username, password, role):
    if role == "admin" and username.lower() not in account_admin.ADMIN_NAMES:
        raise RequestError(400, "管理员账号仅限 demo001 至 demo008。")
    salt = secrets.token_bytes(16)
    try:
        result = db.execute(
            "INSERT INTO users (username, salt, password, role) VALUES (?, ?, ?, ?)",
            (username, salt, hash_password(password, salt), role),
        )
    except sqlite3.IntegrityError as error:
        raise RequestError(409, "这个用户名已被使用。") from error
    return {"id": result.lastrowid, "username": username, "role": role}


def provision_admins(path, password):
    usernames = account_admin.ADMIN_NAMES
    validate_account(usernames[0], password)
    credentials = []
    for username in usernames:
        salt = secrets.token_bytes(16)
        credentials.append((username, salt, hash_password(password, salt)))
    with database(path) as db:
        db.executemany("""
            INSERT INTO users (username, salt, password, role) VALUES (?, ?, ?, 'admin')
            ON CONFLICT (username) DO UPDATE SET username = excluded.username, role = 'admin',
                salt = excluded.salt, password = excluded.password
        """, credentials)
        db.execute(f"""
            DELETE FROM sessions WHERE user_id IN (
                SELECT id FROM users WHERE username IN ({','.join('?' for _ in usernames)})
            )
        """, usernames)
        # A provisioned username may previously have been a restricted member.
        db.execute(f"""
            INSERT OR REPLACE INTO account_access (user_id)
            SELECT id FROM users WHERE username IN ({','.join('?' for _ in usernames)})
        """, usernames)


def token_key(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def image_matches(suffix, data):
    if suffix in {".jpg", ".jpeg"}:
        return data.startswith(b"\xff\xd8\xff")
    if suffix == ".png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if suffix == ".gif":
        return data.startswith((b"GIF87a", b"GIF89a"))
    return data.startswith(b"RIFF") and data[8:12] == b"WEBP"


def read_package(files, *, bundle=False):
    if not isinstance(files, list) or not files:
        raise RequestError(400, "请先选择要上传的文件或文件夹。")
    root = None
    paths = {}
    archive = BytesIO()
    archive_size = 22  # ZIP end-of-central-directory record.
    with ZipFile(archive, "w", compression=ZIP_STORED) as package:
        for item in files:
            if not isinstance(item, dict) or not isinstance(item.get("path"), str):
                raise RequestError(400, "无法读取文件夹内的路径。")
            path = item["path"]
            parts = path.split("/")
            if ((not bundle and len(parts) < 2) or len(parts[0]) > (160 if len(parts) == 1 else 156) or
                    any(not part or part.endswith((".", " ")) for part in parts) or
                    any(char in '<>:"\\|?*' or unicode_category(char) in {"Cc", "Cs"} for char in path)):
                raise RequestError(400, "文件夹内含有不支持的文件路径。")
            if bundle and len(parts) == 1 and Path(parts[-1]).suffix.lower() not in RESOURCE_TYPES:
                raise RequestError(400, "资料包内含有不支持的文件格式。")
            if bundle and any(re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³]", part.split(".", 1)[0].rstrip(), re.I)
                              for part in parts):
                raise RequestError(400, "资料包内含有不支持的文件路径。")
            path_length = len(path.encode("utf-8"))
            if path_length > 65535:
                raise RequestError(400, "文件夹内的文件路径太长。")
            if root is None:
                root = parts[0]
            if not bundle and parts[0] != root:
                raise RequestError(400, "每次只能上传一个文件夹。")

            directory = paths
            for part in parts[:-1]:
                key = normalize("NFC", part).casefold() if bundle else part.casefold()
                name, children = directory.setdefault(key, (part, {}))
                if children is None or (bundle and part != name):
                    raise RequestError(400, "文件夹内有重复或冲突的路径。")
                directory = children
            key = normalize("NFC", parts[-1]).casefold() if bundle else parts[-1].casefold()
            if key in directory:
                raise RequestError(400, "文件夹内有重复或冲突的路径。")
            directory[key] = (parts[-1], None)

            encoded = item.get("data")
            if not isinstance(encoded, str):
                raise RequestError(400, "无法读取文件夹内的文件。")
            try:
                data = base64.b64decode(encoded, validate=True)
            except (ValueError, binascii.Error) as error:
                raise RequestError(400, "无法读取文件夹内的文件。") from error
            if bundle and len(parts) == 1 and not data:
                raise RequestError(400, "单独上传的资料文件不能为空。")
            # A stored ZIP entry adds two headers and two copies of its path.
            archive_size += 76 + 2 * path_length + len(data)
            if archive_size > FILE_LIMIT:
                raise RequestError(400, "文件夹打包后的大小上限为 8 MB。")
            package.writestr(path, data)

    if archive.tell() > FILE_LIMIT:
        raise RequestError(400, "文件夹打包后的大小上限为 8 MB。")
    return ("资料包.zip" if bundle else f"{root}.zip"), None, archive.getvalue()


def read_attachment(value, kind):
    if value is None and kind == "post":
        return None, None, None
    if not isinstance(value, dict):
        raise RequestError(400, "请先选择要上传的文件。")
    if kind == "resource":
        if "bundle" in value or "items" in value:
            if value.get("bundle") is not True or "files" in value:
                raise RequestError(400, "资料包格式无效。")
            return read_package(value.get("items"), bundle=True)
        if "files" in value:
            return read_package(value["files"])
    filename, encoded = value.get("name"), value.get("data")
    if not isinstance(filename, str) or not re.fullmatch(r"[^\x00-\x1f\x7f/\\:]{1,160}", filename):
        raise RequestError(400, "文件名包含不支持的字符，或长度超过 160 个字符。")
    suffix = Path(filename).suffix.lower()
    allowed = IMAGE_TYPES if kind == "post" else RESOURCE_TYPES
    if suffix not in allowed:
        raise RequestError(400, "当前不支持这种文件格式。")
    if not isinstance(encoded, str):
        raise RequestError(400, "无法读取文件。")
    try:
        data = base64.b64decode(encoded, validate=True)
        filename.encode("utf-8")
    except (ValueError, binascii.Error) as error:
        raise RequestError(400, "无法读取文件。") from error
    limit = IMAGE_LIMIT if kind == "post" else FILE_LIMIT
    if not data or len(data) > limit:
        raise RequestError(400, f"文件不能为空，大小上限为 {limit // (1024 * 1024)} MB。")
    media_type = None
    if kind == "post":
        if not image_matches(suffix, data):
            raise RequestError(400, "图片内容与文件格式不符。")
        media_type = IMAGE_TYPES[suffix]
    return filename, media_type, data


def read_images(value):
    if "attachments" not in value:
        return read_attachment(value.get("attachment"), "post"), []
    raw = value["attachments"]
    if not isinstance(raw, list) or value.get("attachment") is not None:
        raise RequestError(400, "图片列表格式无效。")
    images = []
    total = 0
    for item in raw:
        if not isinstance(item, dict):
            raise RequestError(400, "图片列表格式无效。")
        image = read_attachment(item, "post")
        total += len(image[2])
        if total > FILE_LIMIT:
            raise RequestError(400, "同批图片总大小上限为 8 MB。")
        images.append(image)
    return (images[0], images[1:]) if images else ((None, None, None), [])


def entry_payload(row, more):
    entry = dict(row)
    filename = entry.pop("filename")
    entry["attachment"] = {"name": filename, "url": f"/api/attachments/{entry['id']}"} if filename else None
    if entry["kind"] == "post":
        entry["images"] = [{"id": 0, **entry["attachment"]}] if filename else []
        entry["images"].extend(
            {"id": image["position"], "name": image["filename"],
             "url": f"/api/attachments/{entry['id']}/{image['position']}"} for image in more
        )
    entry["hidden"] = bool(entry["hidden"])
    entry["featured"] = bool(entry["featured"])
    return entry


@dataclass(frozen=True)
class SiteConfig:
    db_path: Path
    public_origin: str
    registration_open: bool = False
    verification: registration.Verification | None = None

    @property
    def can_register(self):
        if not self.registration_open or not self.verification:
            return False
        return not self.verification.simulated or urlsplit(self.public_origin).hostname == "127.0.0.1"

    @property
    def expected_host(self):
        return urlsplit(self.public_origin).netloc

    @property
    def secure_cookies(self):
        return self.public_origin.startswith("https://")


@dataclass(frozen=True)
class SiteResponse:
    status: int
    data: bytes
    headers: dict


def response(status, data=b"", content_type=None, **headers):
    default_headers = {
        "Content-Length": str(len(data)),
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Content-Security-Policy": (
            "default-src 'none'; script-src 'self'; style-src 'self'; "
            "img-src 'self'; connect-src 'self'; form-action 'self'; base-uri 'none'; "
            "frame-ancestors 'none'"
        ),
        "Cache-Control": "no-store",
    }
    if content_type:
        default_headers["Content-Type"] = content_type
    return SiteResponse(status, data, {**default_headers, **headers})


def asset_version(data):
    return hashlib.sha256(data).hexdigest()[:16]


@lru_cache(maxsize=64)
def file_version(file, mtime_ns, size):
    # Invalidate the digest when an asset is rebuilt during local development.
    return asset_version(file.read_bytes())


def version_link(match):
    path = "/" + match[1].decode("ascii").lstrip("/")
    if path not in PUBLIC_FILES or path.endswith(".html"):
        return match[0]
    file = SITE / path[1:]
    if not file.is_file() or not file.resolve().is_relative_to(SITE):
        return match[0]
    stat = file.stat()
    version = file_version(file, stat.st_mtime_ns, stat.st_size)
    return match[0][:-1] + b"?v=" + version.encode("ascii") + b'"'


def json_response(status, value, **headers):
    data = json.dumps(value, ensure_ascii=False).encode("utf-8")
    return response(status, data, "application/json; charset=utf-8", **headers)


class SiteRequest:
    def __init__(self, config, method, target, headers):
        self.config = config
        self.method = method
        self.target = target
        self.headers = headers
        self.path = "/"
        self.query = ""

    def prepare(self):
        try:
            target = urlsplit("/" + self.target.lstrip("/") if self.target.startswith("/") else self.target)
            self.path = unquote(target.path)
            self.query = target.query
        except ValueError as error:
            raise RequestError(400, "请求地址无效。") from error
        if self.headers.get("Host", "").lower() != self.config.expected_host.lower():
            raise RequestError(403, "请使用服务配置的访问地址。")
        if self.method not in {"GET", "HEAD", "POST"}:
            raise RequestError(405, "不支持此请求方法。")
        if self.method == "POST":
            origin = self.config.public_origin
            if self.headers.get("Origin", origin) != origin:
                raise RequestError(403, "当前页面无法提交此请求。")
            content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            if content_type != "application/json":
                raise RequestError(415, "仅支持 JSON 请求。")

    @property
    def body_limit(self):
        if self.path in {"/api/register", "/api/session/heartbeat"} or self.path.startswith("/api/admin/accounts/"):
            return 8192
        return xiaoyou.MAX_BODY if self.path == "/api/guide/chat" else REQUEST_LIMIT

    def declared_size(self):
        length = self.headers.get("Content-Length")
        if length is None:
            return None
        if not length.isascii() or not length.isdigit() or len(length) > 9:
            raise RequestError(400, "请求内容无效。")
        size = int(length)
        if size > self.body_limit:
            raise RequestError(413, "上传文件太大。")
        return size

    def error_response(self, error):
        if self.path.startswith("/api/"):
            return json_response(error.status, {"error": str(error)})
        return response(error.status, str(error).encode("utf-8"), "text/plain; charset=utf-8")

    def dispatch(self, body=b""):
        try:
            if self.method == "POST":
                return self.post(self.path, body)
            return self.get(self.path, parse_qs(self.query, max_num_fields=20))
        except ValueError:
            return json_response(400, {"error": "请求地址无效。"})
        except (RequestError, registration.VerificationError, account_admin.AccountError) as error:
            return self.error_response(error)
        except sqlite3.Error:
            logging.getLogger(__name__).exception("Database error")
            return json_response(503, {"error": "数据暂时无法访问，请稍后重试。"})

    @staticmethod
    def redirect(location):
        return response(303, Location=location)

    def serve_file(self, path, content_type, is_public=False, db=None, *, is_admin=False, return_page=None):
        file = SITE / path.lstrip("/")
        if not file.is_file() or not file.resolve().is_relative_to(SITE):
            raise RequestError(404, "没有找到这个页面或文件。")
        data = file.read_bytes()
        headers = {}
        if path.endswith(".html"):
            # Only rewrite our template, never HTML generated from member content.
            data = STATIC_LINK.sub(version_link, data)
        elif is_public:
            versioned = self.query == "v=" + asset_version(data)
            headers["Cache-Control"] = "public, max-age=31536000, immutable" if versioned else "no-cache"
        if db is not None:
            data = site_content.render_page(db, path, data, is_admin=is_admin)
        if path in MEMBER_PAGES or path == "/admin.html":
            data = data.replace(b"<body ", b"<body data-session-watch ", 1)
        if path == "/login.html":
            if return_page:
                data = data.replace(b'data-page="login"', b'data-page="login" data-return-page="' + return_page.encode() + b'"')
            if not self.config.can_register:
                data = data.replace(b"data-registration-only", b"data-registration-only hidden")
            if self.config.can_register and self.config.verification.simulated:
                data = data.replace(b'data-page="login"', b'data-page="login" data-simulated')
            else:
                data = data.replace(b"data-demo-note", b"data-demo-note hidden")
                data = data.replace(b"data-page=\"login\"", b"data-page=\"login\" data-production")
        return response(200, data, content_type, **headers)

    @staticmethod
    def read_json(body):
        try:
            value = json.loads(body.decode("utf-8"))
        except (ValueError, RecursionError) as error:
            raise RequestError(400, "请求内容无效。") from error
        if not isinstance(value, dict):
            raise RequestError(400, "请求内容无效。")
        return value

    def cookie_token(self):
        try:
            cookie = SimpleCookie(self.headers.get("Cookie", "")).get(SESSION_COOKIE)
        except CookieError:
            return ""
        value = cookie.value if cookie else ""
        return value if re.fullmatch(r"[a-zA-Z0-9_-]{43}", value) else ""

    def session_user(self, db):
        token = self.cookie_token()
        if not token:
            return None
        now = int(time.time())
        user = db.execute("""
            SELECT users.id, username, role FROM sessions JOIN users ON users.id = sessions.user_id
            JOIN account_access a ON a.user_id = users.id
            WHERE token = ? AND expires_at > ? AND a.blocked = 0 AND a.restricted_until <= ?
        """, (token_key(token), now, now)).fetchone()
        return dict(user) if user else None

    def revoke_session(self, db):
        token = self.cookie_token()
        if token:
            db.execute("DELETE FROM sessions WHERE token = ?", (token_key(token),))

    def make_session(self, db, user):
        self.revoke_session(db)
        now = int(time.time())
        db.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
        # Only a successful login/registration reaches here, under the write transaction.
        if user["role"] == "member":
            db.execute("DELETE FROM sessions WHERE user_id = ?", (user["id"],))
        token = secrets.token_urlsafe(32)
        db.execute("INSERT INTO sessions (token, user_id, expires_at, last_seen) VALUES (?, ?, ?, ?)",
                   (token_key(token), user["id"], now + SESSION_SECONDS, now))
        return self.session_cookie(token, SESSION_SECONDS)

    def heartbeat(self, db, value):
        # Count a browser session once, regardless of how many tabs it has open.
        db.execute("BEGIN IMMEDIATE")
        user = self.session_user(db)
        if not user:
            raise RequestError(401, "登录已失效，请重新登录。")
        monitor = value.get("monitor") is True
        if monitor:
            self.require_admin(user)
        now = int(time.time())
        db.execute("UPDATE sessions SET last_seen = ? WHERE token = ? AND last_seen < ?",
                   (now, token_key(self.cookie_token()), now - 2))
        if not monitor:
            return {"ok": True}
        return account_admin.presence(db, user, now, current_only=value.get("currentOnly") is True)

    def session_cookie(self, token, max_age):
        secure = "; Secure" if self.config.secure_cookies else ""
        return f"{SESSION_COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={max_age}{secure}"

    def account(self, db, path, value):
        if path == "/api/logout":
            self.revoke_session(db)
            cookie = self.session_cookie("", 0)
            return 200, {"user": None}, {"Set-Cookie": cookie}
        if path == "/api/register" and not self.config.can_register:
            raise RequestError(403, "目前未开放自助注册，请联系协会管理员。")
        username = value.get("username")
        username = username.strip() if isinstance(username, str) else username
        if path == "/api/register" and value.get("action") == "send-code":
            # The same endpoint keeps both steps under the gateway's registration rate limit.
            validate_username(username)
            if db.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
                raise RequestError(409, "这个用户名已被使用，请返回修改。")
            receipt = self.config.verification.issue(db, username, value)
            payload = {"retryAfter": registration.COOLDOWN}
            if self.config.verification.simulated:
                payload["demoCode"] = receipt
            return 200, payload, {}
        password = value.get("password")
        validate_account(username, password)
        if path == "/api/register":
            if value.get("confirmPassword") != password:
                raise RequestError(400, "两次输入的密码不一致。")
            self.config.verification.consume(db, username, value)
            user = insert_user(db, username, password, "member")
            status = 201
        else:
            row = db.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
            calculated = hash_password(password, row["salt"] if row else bytes(16))
            if not row or not hmac.compare_digest(row["password"], calculated):
                raise RequestError(401, "用户名或密码不正确。")
            # Provisioning can reset a password while the old password is being verified.
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT * FROM users WHERE id = ?", (row["id"],)).fetchone()
            if not current or current["salt"] != row["salt"] or current["password"] != row["password"]:
                raise RequestError(401, "用户名或密码不正确。")
            account_admin.check_login(db, current["id"])
            user = {key: current[key] for key in ("id", "username", "role")}
            status = 200
        return status, {"user": user}, {"Set-Cookie": self.make_session(db, user)}

    @staticmethod
    def list_entries(db, path, query, user):
        filters = []
        parameters = []
        if path != "/api/admin/entries":
            kind = query.get("kind", ["post"])[0]
            scope = query.get("scope", ["all"])[0]
            if scope not in {"all", "mine", "featured", "projects"} or (scope == "projects" and kind != "post"):
                raise RequestError(400, "内容筛选条件无效。")
            if kind in {"post", "resource"}:
                filters.append("kind = ?")
                parameters.append(kind)
            elif kind != "all" or scope != "mine":
                raise RequestError(400, "内容筛选条件无效。")
            if scope == "mine":
                filters.append("owner_id = ?")
                parameters.append(user["id"])
            else:
                filters.append("hidden = 0")
            if scope == "featured":
                filters.append("featured = 1")
            elif scope == "projects":
                filters.append("category = ?")
                parameters.append("项目实践")
        # The portal opts in to cursor paging. Keep the complete list for administrative search.
        size = query.get("limit", [None])[0]
        limit = None
        if size is not None:
            if not re.fullmatch(r"[1-9][0-9]?", size):
                raise RequestError(400, "分页大小无效。")
            limit = int(size)
        if "before" in query:
            before = query["before"][0]
            if not re.fullmatch(r"[1-9][0-9]{0,18}", before) or int(before) >= 2**63:
                raise RequestError(400, "分页位置无效。")
            filters.append("entries.id < ?")
            parameters.append(int(before))
        where = f"WHERE {' AND '.join(filters)}" if filters else ""
        rows = db.execute(f"""
            SELECT {ENTRY_COLUMNS} FROM entries JOIN users ON users.id = owner_id
            {where} ORDER BY entries.id DESC LIMIT ?
        """, [*parameters, limit + 1 if limit else -1]).fetchall()
        more = bool(limit and len(rows) > limit)
        rows = rows[:limit]
        post_ids = [row["id"] for row in rows if row["kind"] == "post"]
        photos = images_by_parent(db, "entry_images", post_ids)
        result = {"entries": [entry_payload(row, photos.get(row["id"], ())) for row in rows]}
        if limit:
            result["next"] = rows[-1]["id"] if more else None
        return result

    @staticmethod
    def publish(db, value, user):
        kind, category = value.get("kind"), value.get("category")
        if kind not in ("post", "resource"):
            raise RequestError(400, "请选择发布类型。")
        categories = POST_CATEGORIES if kind == "post" else RESOURCE_CATEGORIES
        if not isinstance(category, str) or category not in categories:
            raise RequestError(400, "请选择内容分类。")
        title, body = value.get("title"), value.get("body", "")
        if not isinstance(title, str) or not 1 <= len(title.strip()) <= 80:
            raise RequestError(400, "标题需为 1–80 个字符。")
        if not isinstance(body, str) or len(body.strip()) > 4000:
            raise RequestError(400, "正文最多 4,000 个字符。")
        try:
            title.encode("utf-8")
            body.encode("utf-8")
        except UnicodeEncodeError as error:
            raise RequestError(400, "内容包含不支持的字符。") from error
        if kind == "post":
            (filename, media_type, attachment), more_images = read_images(value)
        else:
            if "attachments" in value:
                raise RequestError(400, "资料文件格式无效。")
            filename, media_type, attachment = read_attachment(value.get("attachment"), kind)
            more_images = []
        if kind == "post" and not body.strip() and not attachment:
            raise RequestError(400, "请填写正文或添加一张图片。")
        # Keep attachment URLs unique even when the entry with the largest ID was deleted.
        entry_id = db.execute("""
            UPDATE entry_sequence SET last_id = MAX(last_id, COALESCE((SELECT MAX(id) FROM entries), 0)) + 1
            WHERE id = 1 RETURNING last_id
        """).fetchone()["last_id"]
        db.execute("""
            INSERT INTO entries (id, owner_id, kind, category, title, body, created_at, filename, media_type, attachment)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (entry_id, user["id"], kind, category, title.strip(), body.strip(),
              int(time.time()), filename, media_type, attachment))
        db.executemany("""
            INSERT INTO entry_images (entry_id, position, filename, media_type, attachment) VALUES (?, ?, ?, ?, ?)
        """, ((entry_id, position, *image) for position, image in enumerate(more_images, start=1)))
        return {"id": entry_id}

    @staticmethod
    def moderate(db, entry_id, value):
        action = value.get("action")
        changes = {
            "feature": "featured = 1",
            "unfeature": "featured = 0",
            "hide": "hidden = 1, featured = 0",
            "restore": "hidden = 0",
        }
        if action == "delete":
            result = db.execute("DELETE FROM entries WHERE id = ?", (entry_id,))
            if not result.rowcount:
                raise RequestError(404, "没有找到可操作的内容。")
            db.execute("UPDATE entry_sequence SET last_id = MAX(last_id, ?) WHERE id = 1", (entry_id,))
            return {"id": entry_id}
        if not isinstance(action, str) or action not in changes:
            raise RequestError(400, "请选择有效的管理操作。")
        constraint = " AND kind = 'post' AND hidden = 0" if action == "feature" else ""
        result = db.execute(f"UPDATE entries SET {changes[action]} WHERE id = ?{constraint}", (entry_id,))
        if not result.rowcount:
            raise RequestError(404, "没有找到可操作的内容。")
        return {"id": entry_id}

    def serve_attachment(self, db, entry_id, user, position=None):
        if position is None:
            row = db.execute("""
                SELECT owner_id, filename, media_type, attachment, hidden FROM entries WHERE id = ?
            """, (entry_id,)).fetchone()
        else:
            row = db.execute("""
                SELECT owner_id, i.filename, i.media_type, i.attachment, hidden FROM entries
                JOIN entry_images i ON i.entry_id = entries.id WHERE entries.id = ? AND i.position = ?
            """, (entry_id, position)).fetchone()
        if not row or not row["attachment"] or (
            row["hidden"] and user["role"] != "admin" and user["id"] != row["owner_id"]
        ):
            raise RequestError(404, "没有找到这个附件。")
        headers = {}
        if not row["media_type"]:
            filename = quote(row["filename"], safe="")
            headers = {"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"}
        return response(200, row["attachment"], row["media_type"] or "application/octet-stream", **headers)

    @staticmethod
    def require_admin(user):
        if user["role"] != "admin":
            raise RequestError(403, "管理端仅向管理员开放。")

    @staticmethod
    def publish_site_content(db, value):
        kind, title, body, record_date = (value.get(field) for field in ("kind", "title", "body", "date"))
        if kind not in ("activity", "honor"):
            raise RequestError(400, "请选择活动回顾或荣誉成果。")
        if not isinstance(title, str) or not 1 <= len(title.strip()) <= 80:
            raise RequestError(400, "标题需为 1–80 个字符。")
        if not isinstance(body, str) or not 1 <= len(body.strip()) <= 4000:
            raise RequestError(400, "正文需为 1–4,000 个字符。")
        try:
            title.encode("utf-8")
            body.encode("utf-8")
        except UnicodeEncodeError as error:
            raise RequestError(400, "内容包含不支持的字符。") from error
        if record_date not in (None, ""):
            try:
                if not isinstance(record_date, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", record_date):
                    raise ValueError
                date.fromisoformat(record_date)
            except ValueError as error:
                raise RequestError(400, "请选择有效日期。") from error
        (filename, media_type, image), more_images = read_images(value)
        result = db.execute("""
            INSERT INTO site_content (kind, title, body, record_date, filename, media_type, attachment)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (kind, title.strip(), body.strip(), record_date or None, filename, media_type, image))
        record_id = result.lastrowid
        db.executemany("""
            INSERT INTO site_content_images (content_id, position, filename, media_type, attachment)
            VALUES (?, ?, ?, ?, ?)
        """, ((record_id, position, *image) for position, image in enumerate(more_images, start=1)))
        return {"id": record_id, "record": site_content.get_admin_record(db, record_id)}

    @staticmethod
    def remove_site_content(db, record_id, value):
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT archive_data, filename FROM site_content WHERE id = ?", (record_id,)).fetchone()
        if row is None:
            raise RequestError(404, "没有找到可操作的官网内容。")
        archive = json.loads(row["archive_data"]) if row["archive_data"] else {}
        action = value.get("action")
        if action == "delete":
            if "gallery" in archive:
                raise RequestError(400, "请展开图集并逐项删除原图。")
            db.execute("DELETE FROM site_content WHERE id = ?", (record_id,))
            return {"id": record_id}
        if action == "delete-photo" and "gallery" in archive:
            url = value.get("url")
            photos = [photo for photo in archive["gallery"] if photo["url"] != url]
            if len(photos) == len(archive["gallery"]):
                raise RequestError(404, "没有找到这张原图。")
            archive["gallery"] = photos
            if archive.get("cover") == url:
                archive["cover"] = photos[0]["url"] if photos else None
        elif action == "delete-image" and "gallery" not in archive:
            image_id = value.get("image_id")
            if image_id == "archive" and archive.get("photo"):
                del archive["photo"]
            elif type(image_id) is int and image_id == 0 and row["filename"]:
                db.execute("UPDATE site_content SET filename = NULL, media_type = NULL, attachment = NULL WHERE id = ?",
                           (record_id,))
            elif type(image_id) is int and 0 < image_id < 2**63:
                result = db.execute("DELETE FROM site_content_images WHERE content_id = ? AND position = ?",
                                    (record_id, image_id))
                if not result.rowcount:
                    raise RequestError(404, "没有找到这张配图。")
            else:
                raise RequestError(404, "没有找到这张配图。")
        else:
            raise RequestError(400, "请选择有效的管理操作。")
        if row["archive_data"] is not None:
            db.execute("UPDATE site_content SET archive_data = ? WHERE id = ?",
                       (json.dumps(archive, ensure_ascii=False), record_id))
        return {"id": record_id, "record": site_content.get_admin_record(db, record_id)}

    @staticmethod
    def change_competition(db, value):
        record_id = value.get("id")
        if record_id is not None and (type(record_id) is not int or not 0 < record_id < 2**63):
            raise RequestError(400, "赛事编号无效。")
        action = value.get("action")
        if action == "delete" and record_id:
            changed = db.execute("DELETE FROM competitions WHERE id = ?", (record_id,))
        elif action == "save":
            def text(name, limit):
                raw = value.get(name)
                if not isinstance(raw, str) or not 1 <= len(raw.strip()) <= limit:
                    raise RequestError(400, f"请填写完整的赛事信息，字段最多 {limit} 个字符。")
                try:
                    raw.encode()
                except UnicodeEncodeError as error:
                    raise RequestError(400, "赛事内容包含不支持的字符。") from error
                return raw.strip()

            title, body = text("title", 80), text("body", 2000)
            deadline = signup_url = None
            if value.get("mode") == "signup":
                deadline = text("deadline", 10)
                try:
                    parsed_date = date.fromisoformat(deadline)
                    if parsed_date.isoformat() != deadline:
                        raise ValueError
                except ValueError as error:
                    raise RequestError(400, "请选择有效的报名截止日期。") from error
                year = parsed_date.year
                signup_url = text("signup_url", 1024)
                try:
                    url = urlsplit(signup_url)
                    if (url.scheme != "https" or not url.hostname or url.username is not None
                            or url.port == 0 or "\\" in signup_url or any(ord(c) < 33 for c in signup_url)):
                        raise ValueError
                except ValueError as error:
                    raise RequestError(400, "请填写完整的 HTTPS 报名链接。") from error
            elif value.get("mode") == "history":
                year = value.get("year")
                if type(year) is not int or not 1000 <= year <= 9999:
                    raise RequestError(400, "请填写四位赛事年份。")
            else:
                raise RequestError(400, "请选择赛事类型。")
            fields = (title, body, year, deadline, signup_url)
            if record_id:
                changed = db.execute("""
                    UPDATE competitions SET title=?, body=?, year=?, deadline=?, signup_url=? WHERE id=?
                """, (*fields, record_id))
            else:
                changed = db.execute("""
                    INSERT INTO competitions (title, body, year, deadline, signup_url) VALUES (?, ?, ?, ?, ?)
                """, fields)
        else:
            raise RequestError(400, "请选择有效的赛事操作。")
        if not changed.rowcount:
            raise RequestError(404, "此赛事已删除，请刷新列表。")
        return {"competitions": site_content.competitions(db)}

    @staticmethod
    def save_member_count(db, value):
        count = value.get("count")
        if type(count) is not int or not 0 <= count <= 9_007_199_254_740_991:
            raise RequestError(400, "人数需为可保存的非负整数。")
        db.execute("""
            INSERT INTO site_settings (key, value) VALUES ('member_count', ?)
            ON CONFLICT (key) DO UPDATE SET value = excluded.value
        """, (count,))
        return {"member_count": count}

    def get(self, path, query):
        if path in PUBLIC_FILES and path != "/login.html":
            return self.serve_file(path, PUBLIC_FILES[path], is_public=True)
        path_is_asset = bool(ASSET.fullmatch(path))
        with database(self.config.db_path) as db:
            db.execute("BEGIN")
            user = self.session_user(db)
            if path == "/":
                path = "/member.html" if user else "/login.html"
            if path == "/login.html":
                # Only return to known member pages. Browsers carry the fragment across a redirect.
                requested = "/" + query.get("next", [""])[0]
                destination = requested if requested in MEMBER_PAGES or requested == "/admin.html" else None
                if user:
                    if destination == "/admin.html" and user["role"] != "admin":
                        destination = None
                    return self.redirect(destination or "/member.html")
                return self.serve_file(path, PUBLIC_FILES[path], return_page=destination)
            elif path in MEMBER_PAGES or path == "/admin.html":
                if not user:
                    return self.redirect("/login.html?next=" + path[1:])
                if path == "/admin.html":
                    self.require_admin(user)
                return self.serve_file(path, "text/html; charset=utf-8", db=db, is_admin=user["role"] == "admin")
            elif path_is_asset:
                if not user:
                    raise RequestError(401, "请登录后查看原图。")
                return self.serve_file(path, "image/webp" if path.endswith(".webp") else "image/png")
            elif path == "/api/session":
                return json_response(200, {"user": user})
            elif path.startswith("/api/"):
                return self.get_api(db, path, query, user)
            else:
                raise RequestError(404, "没有找到这个页面或文件。")

    def get_api(self, db, path, query, user):
        if not user:
            raise RequestError(401, "请先登录。")
        if path.startswith("/api/admin/"):
            self.require_admin(user)
        if path == "/api/admin/accounts":
            return json_response(200, account_admin.list_accounts(db, user["id"]))
        if path in {"/api/entries", "/api/admin/entries"}:
            return json_response(200, self.list_entries(db, path, query, user))
        if path == "/api/guide/status":
            return json_response(200, {"online": xiaoyou.online()})
        if path == "/api/guide/competitions":
            active = [
                {key: row[key] for key in ("id", "title", "deadline")}
                for row in site_content.competitions(db) if row["accepting"]
            ]
            return json_response(200, {"competitions": active})
        if path == "/api/admin/competitions":
            return json_response(200, {"competitions": site_content.competitions(db)})
        if path == "/api/admin/site-content":
            return json_response(200, site_content.admin_data(db))
        file = re.fullmatch(r"/api/(attachments|site-images)/([0-9]{1,19})(?:/([1-9][0-9]{0,18}))?", path)
        if file and int(file[2]) < 2**63 and int(file[3] or 0) < 2**63:
            item_id, position = int(file[2]), int(file[3]) if file[3] else None
            if file[1] == "attachments":
                return self.serve_attachment(db, item_id, user, position)
            if position is None:
                row = db.execute("SELECT attachment, media_type FROM site_content WHERE id = ?", (item_id,)).fetchone()
            else:
                row = db.execute("""
                    SELECT attachment, media_type FROM site_content_images WHERE content_id = ? AND position = ?
                """, (item_id, position)).fetchone()
            if not row or not row["attachment"]:
                raise RequestError(404, "没有找到这张图片。")
            return response(200, row["attachment"], row["media_type"])
        raise RequestError(404, "没有找到这个接口。")

    def post(self, path, body):
        if len(body) > self.body_limit:
            raise RequestError(413, "上传文件太大。")
        value = self.read_json(body)
        if path == "/api/guide/chat":
            with database(self.config.db_path) as db:
                user = self.session_user(db)
                if not user:
                    raise RequestError(401, "请先登录。")
                turn = xiaoyou.prepare(value, db)
            # Release the SQLite connection before waiting on an inference provider.
            return json_response(200, xiaoyou.answer(turn, user["id"]))
        with database(self.config.db_path) as db:
            if path == "/api/session/heartbeat":
                return json_response(200, self.heartbeat(db, value))
            if path in {"/api/register", "/api/login", "/api/logout"}:
                status, payload, headers = self.account(db, path, value)
            else:
                # Account changes and member publishing must not race a session revocation.
                if path == "/api/entries" or path.startswith("/api/admin/accounts/"):
                    db.execute("BEGIN IMMEDIATE")
                user = self.session_user(db)
                if not user:
                    raise RequestError(401, "请先登录。")
                headers = {}
                if path == "/api/entries":
                    status, payload = 201, self.publish(db, value, user)
                elif path.startswith("/api/admin/"):
                    self.require_admin(user)
                    status, payload = self.post_admin(db, path, value, user)
                else:
                    raise RequestError(404, "没有找到这个接口。")
        return json_response(status, payload, **headers)

    def post_admin(self, db, path, value, user):
        account = re.fullmatch(r"/api/admin/accounts/([1-9][0-9]{0,18})", path)
        if account and int(account[1]) < 2**63:
            account_admin.change(db, int(account[1]), value)
            return 200, account_admin.list_accounts(db, user["id"])
        entry = re.fullmatch(r"/api/admin/entries/([0-9]{1,19})", path)
        if entry and int(entry[1]) < 2**63:
            return 200, self.moderate(db, int(entry[1]), value)
        if path == "/api/admin/site-content":
            return 201, self.publish_site_content(db, value)
        if path == "/api/admin/competitions":
            return 200, self.change_competition(db, value)
        if path == "/api/admin/member-count":
            return 200, self.save_member_count(db, value)
        item = re.fullmatch(r"/api/admin/site-content/([0-9]{1,19})", path)
        if item and int(item[1]) < 2**63:
            return 200, self.remove_site_content(db, int(item[1]), value)
        raise RequestError(404, "没有找到这个接口。")
