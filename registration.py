"""Single-use email registration codes delivered through Alibaba Cloud DirectMail."""
from contextlib import closing
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from functools import partial
import hashlib
import hmac
import logging
import os
from pathlib import Path
import re
import secrets
import smtplib
import socket
import sqlite3
import ssl
import time
from typing import Callable


LIFETIME = 300
COOLDOWN = 60
MAX_TRIES = 5
DEFAULT_HOST = "smtpdm.aliyun.com"
DIRECTMAIL_HOSTS = {
    DEFAULT_HOST, "smtpdm-ap-southeast-1.aliyuncs.com",
    "smtpdm-us-east-1.aliyuncs.com", "smtpdm-eu-central-1.aliyuncs.com",
}
MAILBOX = re.compile(
    r"[a-zA-Z0-9_+%-]+(?:\.[a-zA-Z0-9_+%-]+)*@"
    r"(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}"
)
INVALID_CODE = "验证码错误或已失效，请检查后重试。"


class VerificationError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def reserve_free_mail(ledger):
    """Reserve before SMTP. Never recreate a lost ledger or refund an uncertain delivery."""
    try:
        with closing(sqlite3.connect(ledger.as_uri() + "?mode=rw", uri=True)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            now = int(time.time())
            # Allow for delivery delays around midnight. Store timestamps only.
            total, recent = db.execute(
                "SELECT count(*), count(CASE WHEN reserved_at >= ? THEN 1 END) FROM dispatches",
                (now - 86400 - 300,),
            ).fetchone()
            if total >= 2000:
                raise VerificationError(429, "免费邮件额度已用完，验证码发送已暂停。")
            if recent >= 200:
                raise VerificationError(429, "今日免费邮件额度已用完，请稍后再试。")
            db.execute("INSERT INTO dispatches (reserved_at) VALUES (?)", (now,))
    except sqlite3.Error:
        raise VerificationError(503, "暂时无法核对发信额度，验证码发送已暂停。") from None


def initialize(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS registration_codes (
            recipient BLOB PRIMARY KEY, sent_at INTEGER NOT NULL, window_start INTEGER NOT NULL,
            sent_count INTEGER NOT NULL, attempts INTEGER NOT NULL, digest BLOB
        )
    """)


def valid_mailbox(value):
    return (isinstance(value, str) and len(value) <= 254 and MAILBOX.fullmatch(value) is not None
            and len(value.split("@")[0]) <= 64)


@dataclass(frozen=True)
class Verification:
    secret: bytes = field(repr=False)
    send: Callable[[str, str], str | None] = field(repr=False)
    simulated: bool = False
    free_ledger: Path | None = None

    def recipient(self, value):
        # Older clients can still submit an explicit email channel.
        if value.get("channel", "email") != "email":
            raise VerificationError(400, "注册仅支持邮箱验证。")
        destination = value.get("contact")
        if not valid_mailbox(destination):
            raise VerificationError(400, "请填写正确的邮箱地址。")
        key = hmac.digest(self.secret, f"email:{destination.lower()}".encode(), "sha256")
        return destination, key

    def digest(self, key, username, sent_at, code):
        data = key + f":{username.lower()}:{sent_at}:{code}".encode()
        return hmac.digest(self.secret, data, hashlib.sha256)

    def issue(self, db, username, value):
        destination, key = self.recipient(value)
        now = int(time.time())
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM registration_codes WHERE sent_at <= ?", (now - 3600,))
        prior = db.execute("SELECT * FROM registration_codes WHERE recipient = ?", (key,)).fetchone()
        start, count = now, 0
        if prior:
            if now - prior["sent_at"] < COOLDOWN:
                raise VerificationError(429, "发送太频繁，请稍后再试。")
            if now - prior["window_start"] < 3600:
                start, count = prior["window_start"], prior["sent_count"]
        recent = db.execute("SELECT count(*) FROM registration_codes WHERE sent_at > ?", (now - 60,)).fetchone()[0]
        if count >= 5 or recent >= 30:
            raise VerificationError(429, "已达到发送上限，请稍后再试。")
        if self.free_ledger is not None:
            reserve_free_mail(self.free_ledger)
        # Reserve the recipient before network I/O. Failed deliveries never activate a code.
        db.execute("""
            INSERT OR REPLACE INTO registration_codes
            (recipient, sent_at, window_start, sent_count, attempts, digest)
            VALUES (?, ?, ?, ?, 0, NULL)
        """, (key, now, start, count + 1))
        db.commit()
        code = f"{secrets.randbelow(1_000_000):06d}"
        try:
            receipt = self.send(destination, code)
        except Exception as exc:
            # Never log provider response text, recipient, credentials or verification code.
            status = getattr(exc, "smtp_code", None)
            logging.getLogger(__name__).warning(
                "Registration mail failed: %s, SMTP status %s", type(exc).__name__,
                status if isinstance(status, int) else "unavailable",
            )
            raise VerificationError(503, "验证邮件发送失败，请稍后重试。") from None
        changed = db.execute("""
            UPDATE registration_codes SET attempts = ?, digest = ?
            WHERE recipient = ? AND sent_at = ?
        """, (MAX_TRIES, self.digest(key, username, now, code), key, now))
        if not changed.rowcount:
            raise VerificationError(409, "验证码已更新，请使用最新的验证码。")
        return receipt

    def consume(self, db, username, value):
        _, key = self.recipient(value)
        code = value.get("code")
        if not isinstance(code, str) or not re.fullmatch(r"[0-9]{6}", code):
            raise VerificationError(400, "请输入 6 位数字验证码。")
        # Successful consumption, account creation and session creation share one transaction.
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM registration_codes WHERE recipient = ?", (key,)).fetchone()
        if not row or not row["attempts"] or row["sent_at"] <= int(time.time()) - LIFETIME:
            raise VerificationError(400, INVALID_CODE)
        expected = self.digest(key, username, row["sent_at"], code)
        if not hmac.compare_digest(row["digest"], expected):
            db.execute("UPDATE registration_codes SET attempts = attempts - 1 WHERE recipient = ?", (key,))
            db.commit()  # An invalid attempt must survive the request error.
            raise VerificationError(400, INVALID_CODE)
        db.execute("UPDATE registration_codes SET attempts = 0, digest = NULL WHERE recipient = ?", (key,))


class LocalSMTPTransport(smtplib.SMTP_SSL):
    """Use a private Unix socket for transport. TLS still terminates at DirectMail."""

    def __init__(self, host, *, path, **kwargs):
        self.path = path
        super().__init__(host, 465, **kwargs)

    def _get_socket(self, host, port, timeout):
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(timeout)
            connection.connect(self.path)
            # wrap_socket takes ownership of the connected descriptor.
            return self.context.wrap_socket(connection, server_hostname=host)


def send_email(destination, code, *, host, sender, password, socket_path=None):
    message = EmailMessage()
    message["From"] = sender
    message["To"] = destination
    message["Subject"] = "自由编程协会 · 注册验证码"
    message["Date"] = formatdate(usegmt=True)
    message["Message-ID"] = make_msgid(domain=sender.split("@")[1])
    message.set_content(
        f"你的注册验证码是 {code}，{LIFETIME // 60} 分钟内有效。\n请勿转发验证码。如非本人操作，请忽略这封邮件。"
    )
    context = ssl.create_default_context()
    transport = (LocalSMTPTransport(host, path=socket_path, timeout=8, context=context)
                 if socket_path else smtplib.SMTP_SSL(host, 465, timeout=8, context=context))
    with transport as smtp:
        smtp.login(sender, password)
        smtp.send_message(message)


def live_verification():
    """Validate the DirectMail account before enabling self-registration."""
    secret = os.environ.get("ASSOCIATION_VERIFICATION_SECRET", "").encode()
    if len(secret) < 32:
        raise ValueError("Set a private ASSOCIATION_VERIFICATION_SECRET of at least 32 bytes")
    host = os.environ.get("ASSOCIATION_SMTP_HOST", DEFAULT_HOST).strip().lower()
    if host not in DIRECTMAIL_HOSTS or os.environ.get("ASSOCIATION_SMTP_PORT", "465") != "465":
        raise ValueError("DirectMail requires a regional SMTP endpoint and TLS port 465")
    sender = os.environ.get("ASSOCIATION_SMTP_USER", "").strip()
    password = os.environ.get("ASSOCIATION_SMTP_PASSWORD", "")
    ledger = None
    if "ASSOCIATION_SMTP_FREE_LEDGER" in os.environ:
        ledger = Path(os.environ["ASSOCIATION_SMTP_FREE_LEDGER"])
        try:
            if not ledger.is_absolute() or not ledger.is_file():
                raise ValueError("Free mail requires an existing absolute ledger path")
            # A separate systemd credential keeps older releases closed on rollback.
            password = (Path(os.environ["CREDENTIALS_DIRECTORY"]) / "free-smtp").read_text("ascii").strip()
        except (KeyError, OSError, UnicodeError):
            raise ValueError("Free mail requires the free-smtp service credential") from None
    if not valid_mailbox(sender) or not password:
        raise ValueError("Set the DirectMail sender address and SMTP password")
    if os.environ.get("ASSOCIATION_SMTP_FROM", sender).strip().lower() != sender.lower():
        raise ValueError("The DirectMail sender address must match the SMTP username")
    socket_path = os.environ.get("ASSOCIATION_SMTP_SOCKET")
    if socket_path is not None and (not hasattr(socket, "AF_UNIX") or not Path(socket_path).is_absolute()):
        raise ValueError("DirectMail requires an absolute Unix socket path")
    send = partial(send_email, host=host, sender=sender, password=password, socket_path=socket_path)
    return Verification(secret, send, free_ledger=ledger)
