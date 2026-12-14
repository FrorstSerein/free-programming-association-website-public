"""Single-use email registration codes delivered through Alibaba Cloud DirectMail."""
from dataclasses import dataclass, field
from email.message import EmailMessage
from functools import partial
import hashlib
import hmac
import os
import re
import secrets
import smtplib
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
        except Exception:
            # Provider exceptions may contain the destination, code or credentials.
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


def send_email(destination, code, *, host, sender, password):
    message = EmailMessage()
    message["From"] = sender
    message["To"] = destination
    message["Subject"] = "自由编程协会 · 注册验证码"
    message.set_content(
        f"你的注册验证码是 {code}，{LIFETIME // 60} 分钟内有效。\n请勿转发验证码。如非本人操作，请忽略这封邮件。"
    )
    with smtplib.SMTP_SSL(host, 465, timeout=8, context=ssl.create_default_context()) as smtp:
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
    if not valid_mailbox(sender) or not password:
        raise ValueError("Set the DirectMail sender address and SMTP password")
    if os.environ.get("ASSOCIATION_SMTP_FROM", sender).strip().lower() != sender.lower():
        raise ValueError("The DirectMail sender address must match the SMTP username")
    return Verification(secret, partial(send_email, host=host, sender=sender, password=password))
