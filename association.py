from contextlib import contextmanager
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
import hashlib
import hmac
from http.cookies import CookieError, SimpleCookie
import json
import logging
from pathlib import Path
import re
import secrets
import time
from urllib.parse import parse_qs, unquote, urlsplit

import account_admin
import attachments
from attachments import REQUEST_LIMIT
import entries
import site_editor
import admin_pages
from request_errors import RequestError
import practice
import registration
import secure_db
import security_controls as security
from secure_db import sqlite3
from key_vault import Locked
import site_content
import training
import vjudge_import
import xiaoyou


SITE = Path(__file__).resolve().parent
SESSION_COOKIE = "association_session"
SESSION_SECONDS = 7 * 24 * 60 * 60
PASSWORD_ROUNDS = 600_000
USERNAME = re.compile(r"[a-zA-Z0-9_\-\u4e00-\u9fff]{3,24}")
PUBLIC_FILES = {
    "/login.html": "text/html; charset=utf-8",
    "/home.css": "text/css; charset=utf-8",
    "/home.js": "text/javascript; charset=utf-8",
    "/training.js": "text/javascript; charset=utf-8",
    "/member.css": "text/css; charset=utf-8",
    "/admin.css": "text/css; charset=utf-8",
    "/training.css": "text/css; charset=utf-8",
    "/achievements.js": "text/javascript; charset=utf-8",
    "/api-client.js": "text/javascript; charset=utf-8",
    "/styles.css": "text/css; charset=utf-8",
    "/xiaoyou.css": "text/css; charset=utf-8",
    "/xiaoyou.js": "text/javascript; charset=utf-8",
    "/guide-events.js": "text/javascript; charset=utf-8",
    "/script.js": "text/javascript; charset=utf-8",
    "/photo-dialog.js": "text/javascript; charset=utf-8",
    "/discover.js": "text/javascript; charset=utf-8",
    "/secret-input.js": "text/javascript; charset=utf-8",
    "/night-sky.js": "text/javascript; charset=utf-8",
    "/reconstruct.js": "text/javascript; charset=utf-8",
    "/snake.js": "text/javascript; charset=utf-8",
    "/snake-art.js": "text/javascript; charset=utf-8",
    "/snake.css": "text/css; charset=utf-8",
    "/discover-panels.js": "text/javascript; charset=utf-8",
    "/corner-scenes.js": "text/javascript; charset=utf-8",
    "/discover-art.js": "text/javascript; charset=utf-8",
    "/login-geometry.js": "text/javascript; charset=utf-8",
    "/discover.css": "text/css; charset=utf-8",
    "/lost.js": "text/javascript; charset=utf-8",
    "/lost.css": "text/css; charset=utf-8",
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
@contextmanager
def database(path, *, create=False):
    db = secure_db.connect(path, create=create)
    try:
        with db:
            yield db
    finally:
        db.close()


def initialize(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and secure_db.is_plain(path):
        raise Locked("发现旧版明文数据库。请停服并运行 migrate_database.py 进行校验和加密迁移。")
    with database(path, create=True) as db:
        db.execute("PRAGMA journal_mode = WAL")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY, username BLOB NOT NULL UNIQUE, username_box BLOB NOT NULL,
                salt BLOB NOT NULL, password BLOB NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('member', 'admin'))
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
                expires_at INTEGER NOT NULL, last_seen INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS write_receipts (
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                path TEXT NOT NULL, request_id TEXT NOT NULL, digest BLOB NOT NULL,
                status INTEGER NOT NULL, result TEXT NOT NULL, expires INTEGER NOT NULL,
                PRIMARY KEY(user_id, path, request_id)
            );
            CREATE INDEX IF NOT EXISTS receipts_by_expiry ON write_receipts(expires);
            CREATE TABLE IF NOT EXISTS entries (
                id INTEGER PRIMARY KEY, owner_id INTEGER NOT NULL REFERENCES users(id),
                kind TEXT NOT NULL CHECK (kind IN ('post', 'resource')),
                category TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL,
                created_at INTEGER NOT NULL, filename TEXT, media_type TEXT, attachment BLOB,
                hidden INTEGER NOT NULL DEFAULT 0, featured INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS visible_featured_by_kind
                ON entries(kind, id DESC) WHERE hidden=0 AND featured=1;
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
        db.execute("BEGIN IMMEDIATE")
        secure_db.upgrade_fields(db, "users", "username", "member")
        db.commit()
        account_admin.initialize(db)
        security.initialize(db)
        registration.initialize(db)
        site_content.initialize(db, SITE / "site-content-seed.json")
        practice.initialize(db)
        training.initialize(db)
    xiaoyou.check_configuration(path.parent)


def hash_password(password, salt):
    # Legacy PBKDF2 values are exactly 32 bytes. The extra byte versions these parameters.
    return b"\x01" + secure_db.derive_password(password, salt)


def verify_password(row, password):
    if row and len(row["password"]) == 32:
        calculated = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), row["salt"], PASSWORD_ROUNDS)
    else:
        calculated = hash_password(password, row["salt"] if row else bytes(16))
    return row is not None and hmac.compare_digest(row["password"], calculated)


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
            """INSERT INTO users (username, username_box, salt, password, role)
               VALUES (member_tag(?1), member_seal(?1), ?2, ?3, ?4)""",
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
            INSERT INTO users (username, username_box, salt, password, role)
            VALUES (member_tag(?1), member_seal(?1), ?2, ?3, 'admin')
            ON CONFLICT (username) DO UPDATE SET username_box = excluded.username_box, role = 'admin',
                salt = excluded.salt, password = excluded.password
        """, credentials)
        db.execute(f"""
            DELETE FROM sessions WHERE user_id IN (
                SELECT id FROM users WHERE username IN ({','.join('member_tag(?)' for _ in usernames)})
            )
        """, usernames)
        # A provisioned username may previously have been a restricted member.
        db.execute(f"""
            INSERT OR REPLACE INTO account_access (user_id)
            SELECT id FROM users WHERE username IN ({','.join('member_tag(?)' for _ in usernames)})
        """, usernames)
        db.execute("DELETE FROM pending_members WHERE user_id IN (SELECT id FROM users WHERE role='admin')")
        db.executemany("DELETE FROM login_failures WHERE subject=member_tag(?)", [(name,) for name in usernames])
        security.log(db, "管理账号批量配置")


def token_key(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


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
    stream: Iterator[bytes] | None = None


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
        self.binary = False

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
            self.binary = (content_type == "application/octet-stream"
                           and self.path in ("/api/entries", "/api/admin/site-content"))
            if not self.binary and content_type != "application/json":
                raise RequestError(415, "仅支持 JSON 请求。")

    @property
    def body_limit(self):
        if self.binary:
            return attachments.BINARY_LIMIT
        if self.path.startswith("/api/training/"):
            return 4096
        if self.path in {"/api/register", "/api/login", "/api/logout", "/api/session/heartbeat"} or self.path.startswith("/api/admin/accounts/"):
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
        except (RequestError, registration.VerificationError, account_admin.AccountError,
                practice.PracticeError, training.TrainingError) as error:
            return self.error_response(error)
        except (sqlite3.Error, Locked):
            logging.getLogger(__name__).error("Database unavailable")
            return json_response(503, {"error": "数据暂时无法访问，请稍后重试。"})

    @staticmethod
    def redirect(location):
        return response(303, Location=location)

    def serve_file(self, path, content_type, is_public=False, db=None, *, is_admin=False, return_page=None,
                   signed_in=False, pending=False):
        file = SITE / path.lstrip("/")
        if not file.is_file() or not file.resolve().is_relative_to(SITE):
            raise RequestError(404, "没有找到这个页面或文件。")
        data = file.read_bytes()
        if pending and path == "/index.html":
            data = account_admin.restricted_home(data)
        headers = {}
        if path.endswith(".html"):
            # Only rewrite our template, never HTML generated from member content.
            data = STATIC_LINK.sub(version_link, data)
        elif is_public:
            versioned = self.query == "v=" + asset_version(data)
            headers["Cache-Control"] = "public, max-age=31536000, immutable" if versioned else "no-cache"
        if db is not None:
            data = site_content.render_page(db, path, data, is_admin=is_admin)
        if path == "/404.html" and signed_in:
            data = data.replace(b"<!-- GUIDE -->", b'<img src="/assets/xiaoyou.webp" alt="">', 1)
        if path in MEMBER_PAGES or path == "/admin.html":
            data = data.replace(b"<body ", b'<body data-session-watch data-binary-uploads data-album-module ', 1)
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
        return response(404 if path == "/404.html" else 200, data, content_type, **headers)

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
            SELECT users.id, member_name(username_box) AS username, role,
                   EXISTS(SELECT 1 FROM pending_members p WHERE p.user_id=users.id) AS pending
            FROM sessions JOIN users ON users.id = sessions.user_id
            JOIN account_access a ON a.user_id = users.id
            WHERE token = ? AND expires_at > ? AND a.blocked = 0 AND a.restricted_until <= ?
        """, (token_key(token), now, now)).fetchone()
        if not user:
            return None
        result = dict(user)
        if result.pop("pending"):
            result["pending"] = True
        return result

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
        result = account_admin.presence(db, user, now, current_only=value.get("currentOnly") is True) if monitor else {"ok": True}
        if training.pending(db, user["id"]):
            result["achievementPending"] = True
        return result

    def session_cookie(self, token, max_age):
        secure = "; Secure" if self.config.secure_cookies else ""
        return f"{SESSION_COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={max_age}{secure}"

    def account(self, db, path, value):
        if path == "/api/logout":
            current = self.session_user(db)
            self.revoke_session(db)
            if current:
                security.log(db, "退出登录", current["id"])
            cookie = self.session_cookie("", 0)
            return 200, {"user": None}, {"Set-Cookie": cookie}
        if path == "/api/register" and not self.config.can_register:
            raise RequestError(403, "目前未开放自助注册，请联系协会管理员。")
        username = value.get("username")
        username = username.strip() if isinstance(username, str) else username
        if path == "/api/register" and value.get("action") == "send-code":
            # The same endpoint keeps both steps under the gateway's registration rate limit.
            validate_username(username)
            if db.execute("SELECT 1 FROM users WHERE username = member_tag(?)", (username,)).fetchone():
                raise RequestError(409, "这个用户名已被使用，请返回修改。")
            receipt = self.config.verification.issue(db, username, value)
            payload = {"retryAfter": registration.COOLDOWN}
            if self.config.verification.simulated:
                payload["demoCode"] = receipt
            return 200, payload, {}
        password = value.get("password")
        validate_account(username, password)
        if path == "/api/register":
            if len(password) < 15:
                raise RequestError(400, "新账号密码至少需要 15 个字符。")
            if value.get("confirmPassword") != password:
                raise RequestError(400, "两次输入的密码不一致。")
            self.config.verification.consume(db, username, value)
            user = insert_user(db, username, password, "member")
            db.execute("INSERT INTO pending_members VALUES (?)", (user["id"],))
            user["pending"] = True
            security.log(db, "注册待审核", user["id"])
            status = 201
        else:
            security.allow_login(db, username)
            row = db.execute("SELECT * FROM users WHERE username = member_tag(?)", (username,)).fetchone()
            if not verify_password(row, password):
                security.failed_login(db, username, row)
                raise RequestError(401, "用户名或密码不正确。")
            if len(row["password"]) == 32:
                salt = secrets.token_bytes(16)
                upgraded = hash_password(password, salt)
            # Provisioning can reset a password while the old password is being verified.
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("""SELECT id, member_name(username_box) AS username, role, salt, password
                                    FROM users WHERE id = ? AND username = member_tag(?)""",
                                 (row["id"], username)).fetchone()
            if not current:
                raise RequestError(401, "用户名或密码不正确。")
            if current["salt"] != row["salt"] or current["password"] != row["password"]:
                if not verify_password(current, password):
                    raise RequestError(401, "用户名或密码不正确。")
            account_admin.check_login(db, current["id"])
            db.execute("DELETE FROM login_failures WHERE subject=member_tag(?)", (username,))
            security.log(db, "登录成功", current["id"])
            if len(current["password"]) == len(row["password"]) == 32:
                db.execute("UPDATE users SET salt=?, password=? WHERE id=?", (salt, upgraded, current["id"]))
            user = {key: current[key] for key in ("id", "username", "role")}
            if db.execute("SELECT 1 FROM pending_members WHERE user_id=?", (user["id"],)).fetchone():
                user["pending"] = True
            status = 200
        return status, {"user": user}, {"Set-Cookie": self.make_session(db, user)}

    @staticmethod
    def require_admin(user):
        if user["role"] != "admin":
            raise RequestError(403, "管理端仅向管理员开放。")

    def get(self, path, query):
        if path == "/health/live":
            return json_response(200, {"status": "ok"})
        if path == "/health/ready":
            with database(self.config.db_path) as db:
                db.execute("SELECT id FROM users LIMIT 1").fetchone()
                db.execute("SELECT last_id FROM entry_sequence WHERE id = 1").fetchone()
            return json_response(200, {"status": "ready"})
        if path in PUBLIC_FILES and path != "/login.html":
            return self.serve_file(path, PUBLIC_FILES[path], is_public=True)
        download = attachments.DOWNLOAD.fullmatch(path)
        if download:
            stream = attachments.open_download(self.config.db_path, self.session_user, download)
            headers = response(200, content_type=stream.media_type).headers
            headers["Content-Length"] = str(stream.size)
            if stream.disposition:
                headers["Content-Disposition"] = stream.disposition
            if self.method == "HEAD":
                stream.close()
                return SiteResponse(200, b"", headers)
            return SiteResponse(200, b"", headers, stream)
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
                if user.get("pending") and path in {"/member.html", "/featured.html"}:
                    return self.redirect("/index.html#members")
                return self.serve_file(path, "text/html; charset=utf-8", db=db, is_admin=user["role"] == "admin",
                                       pending=user.get("pending", False))
            elif path_is_asset:
                if not user:
                    raise RequestError(401, "请登录后查看原图。")
                return self.serve_file(path, "image/webp" if path.endswith(".webp") else "image/png")
            elif path == "/api/session":
                return json_response(200, {"user": user})
            elif path.startswith("/api/"):
                return self.get_api(db, path, query, user)
            elif path.endswith(".html") or "text/html" in self.headers.get("Accept", ""):
                return self.serve_file("/404.html", "text/html; charset=utf-8", signed_in=bool(user))
            else:
                raise RequestError(404, "没有找到这个页面或文件。")

    def get_api(self, db, path, query, user):
        if not user:
            raise RequestError(401, "请先登录。")
        if path.startswith("/api/admin/"):
            self.require_admin(user)
        if path == "/api/admin/security-events":
            return json_response(200, security.recent(db))
        if path == "/api/admin/accounts":
            if "page" in query:
                return json_response(200, admin_pages.accounts(db, user["id"], query))
            return json_response(200, account_admin.list_accounts(db, user["id"]))
        if path == "/api/training":
            return json_response(200, training.overview(db, user["id"], is_admin=user["role"] == "admin"))
        if path == "/api/admin/training":
            return json_response(200, {**training.roster(db), "configured": vjudge_import.configured()})
        if path in {"/api/entries", "/api/admin/entries"}:
            account_admin.require_membership(user)
            return json_response(200, entries.list_entries(db, path, query, user))
        if path == "/api/guide/status":
            if user.get("pending"):
                return json_response(200, {"online": False, "providers": [], "exhausted": []})
            return json_response(200, xiaoyou.status(directory=self.config.db_path.parent))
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
        raise RequestError(404, "没有找到这个接口。")

    def post(self, path, body):
        if len(body) > self.body_limit:
            raise RequestError(413, "上传文件太大。")
        value = attachments.unpack(body) if self.binary else self.read_json(body)
        if path == "/api/admin/training" and value.get("source") == "export":
            with database(self.config.db_path) as db:
                user = self.session_user(db)
                if not user:
                    raise RequestError(401, "请先登录。")
                self.require_admin(user)
            # Fetch outside the transaction. Check the admin session again before applying.
            value["text"] = vjudge_import.read_export()
        if path == "/api/guide/chat":
            with database(self.config.db_path) as db:
                user = self.session_user(db)
                if not user:
                    raise RequestError(401, "请先登录。")
                offline = value.pop("offline", False)
                if not isinstance(offline, bool):
                    raise RequestError(400, "请选择有效的问答模式。")
                offline = offline or bool(user.get("pending"))
                turn = xiaoyou.prepare(value, db)
            # Release the SQLite connection before waiting on an inference provider.
            if "text/event-stream" in self.headers.get("Accept", "").lower():
                headers = response(200, content_type="text/event-stream; charset=utf-8").headers
                del headers["Content-Length"]
                headers["Cache-Control"] = "no-store, no-transform"
                headers["X-Accel-Buffering"] = "no"
                return SiteResponse(200, b"", headers, xiaoyou.event_stream(turn, user["id"], self.config.db_path.parent, offline=offline))
            return json_response(200, xiaoyou.answer(turn, user["id"], self.config.db_path.parent, offline=offline))
        with database(self.config.db_path) as db:
            if path == "/api/session/heartbeat":
                return json_response(200, self.heartbeat(db, value))
            if path in {"/api/register", "/api/login", "/api/logout"}:
                status, payload, headers = self.account(db, path, value)
            else:
                # Account changes and member publishing must not race a session revocation.
                protected = path in {"/api/entries", "/api/admin/site-content", "/api/admin/competitions",
                                     "/api/training/practice"}
                if protected or path == "/api/admin/training" or path.startswith(("/api/admin/accounts/", "/api/training/")):
                    db.execute("BEGIN IMMEDIATE")
                user = self.session_user(db)
                if not user:
                    raise RequestError(401, "请先登录。")
                headers = {}
                if path.startswith("/api/admin/"):
                    self.require_admin(user)
                # Session, receipt and write share the same immediate transaction.
                request_id = self.headers.get("Idempotency-Key") if protected else None
                if request_id is not None:
                    if not re.fullmatch(r"[a-zA-Z0-9_-]{16,80}", request_id):
                        raise RequestError(400, "请求编号无效。")
                    scope = (user["id"], path, request_id)
                    digest = hashlib.sha256(body).digest()
                    now = int(time.time())
                    db.execute("DELETE FROM write_receipts WHERE expires <= ?", (now,))
                    saved = db.execute("""SELECT digest, status, result FROM write_receipts
                                          WHERE user_id=? AND path=? AND request_id=?""", scope).fetchone()
                    if saved:
                        if saved["digest"] != digest:
                            raise RequestError(409, "同一请求编号不能用于不同内容。")
                        return json_response(saved["status"], json.loads(saved["result"]), **{"Idempotency-Replayed": "true"})
                if path == "/api/entries":
                    account_admin.require_membership(user)
                    status, payload = 201, entries.publish(db, value, user)
                elif path == "/api/training/practice":
                    status, payload = 200, practice.exercise(db, user["id"], value)
                elif path == "/api/training/award":
                    status, payload = 200, training.notification(db, user["id"], value)
                elif path.startswith("/api/admin/"):
                    status, payload = self.post_admin(db, path, value, user)
                    security.admin_write(db, user["id"], path, value, payload)
                else:
                    raise RequestError(404, "没有找到这个接口。")
                if request_id is not None:
                    db.execute("INSERT INTO write_receipts VALUES(?,?,?,?,?,?,?)",
                               (*scope, digest, status, json.dumps(payload, ensure_ascii=False), now + 900))
        return json_response(status, payload, **headers)

    def post_admin(self, db, path, value, user):
        if path == "/api/admin/training":
            return 200, vjudge_import.import_records(db, value)
        account = re.fullmatch(r"/api/admin/accounts/([1-9][0-9]{0,18})", path)
        if account and int(account[1]) < 2**63:
            account_admin.change(db, int(account[1]), value)
            if value.get("compact") is True:
                return 200, {"ok": True}
            return 200, account_admin.list_accounts(db, user["id"])
        entry = re.fullmatch(r"/api/admin/entries/([0-9]{1,19})", path)
        if entry and int(entry[1]) < 2**63:
            return 200, entries.moderate(db, int(entry[1]), value)
        if path == "/api/admin/site-content":
            return 201, site_editor.publish_site_content(db, value)
        if path == "/api/admin/competitions":
            return 200, site_editor.change_competition(db, value)
        if path == "/api/admin/member-count":
            return 200, site_editor.save_member_count(db, value)
        item = re.fullmatch(r"/api/admin/site-content/([0-9]{1,19})", path)
        if item and int(item[1]) < 2**63:
            return 200, site_editor.remove_site_content(db, int(item[1]), value)
        raise RequestError(404, "没有找到这个接口。")
