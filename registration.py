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
INVALID_CODE = "请核对用户名、邮箱和最新邮件中的验证码。仍无法注册时，请重新获取验证码。"
CHANGED = "验证页面或注册信息已变化。请在最后一次发信的页面核对用户名、邮箱和邮件批次。"
EXHAUSTED = "本次验证码的 5 次尝试已用完，请重新获取。"


class VerificationError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def diagnostic(reason, message, status=400, *, smtp_status=None):
    # Only fixed reason names, a random support reference and a numeric SMTP status.
    # Never accept a reference from a browser or interpolate a provider exception.
    reference = secrets.token_hex(5).upper()
    logging.getLogger(__name__).warning(
        "registration_verification ref=%s reason=%s smtp=%s", reference, reason,
        smtp_status if type(smtp_status) is int and 100 <= smtp_status <= 599 else "-",
    )
    return VerificationError(status, f"{message}（排查号 {reference}）")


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
            sent_count INTEGER NOT NULL, attempts INTEGER NOT NULL, digest BLOB, active_at INTEGER
        )
    """)
    # sent_at limits delivery attempts. Only active_at anchors the code's original lifetime.
    if not any(row[1] == "active_at" for row in db.execute("PRAGMA table_info(registration_codes)")):
        db.execute("ALTER TABLE registration_codes ADD COLUMN active_at INTEGER")
    db.execute("UPDATE registration_codes SET active_at=sent_at WHERE active_at IS NULL AND digest IS NOT NULL")
    db.commit()


def valid_mailbox(value):
    return (isinstance(value, str) and len(value) <= 254 and MAILBOX.fullmatch(value) is not None
            and len(value.split("@")[0]) <= 64)


@dataclass(frozen=True)
class Verification:
    secret: bytes = field(repr=False)
    send: Callable[[str, str, str], str | None] = field(repr=False)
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

    def delivery_id(self, key, username, sent_at):
        # Bind detailed feedback to the page that requested this delivery, independently of the code.
        data = b"delivery:" + key + f":{username.lower()}:{sent_at}".encode()
        return hmac.digest(self.secret, data, hashlib.sha256).hex()

    def issue(self, db, username, value):
        destination, key = self.recipient(value)
        now = int(time.time())
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM registration_codes WHERE sent_at <= ?", (now - 3600,))
        prior = db.execute("SELECT * FROM registration_codes WHERE recipient = ?", (key,)).fetchone()
        start, count = now, 0
        if prior:
            if now - prior["sent_at"] < COOLDOWN:
                wait = COOLDOWN - (now - prior["sent_at"])
                raise VerificationError(429, f"请等待 {wait} 秒再发。已有有效验证码可继续使用。")
            if now - prior["window_start"] < 3600:
                start, count = prior["window_start"], prior["sent_count"]
        recent = db.execute("SELECT count(*) FROM registration_codes WHERE sent_at > ?", (now - 60,)).fetchone()[0]
        if count >= 5 or recent >= 30:
            raise VerificationError(429, "已达到发送上限，请稍后再试。")
        if self.free_ledger is not None:
            try:
                reserve_free_mail(self.free_ledger)
            except VerificationError as error:
                reason = "quota_unavailable" if error.status == 503 else "quota_limit"
                raise diagnostic(reason, str(error), error.status) from None
        # Reserve rate limits before network I/O. Do not restore an old snapshot on failure:
        # concurrent attempts or a successful registration must survive a failed resend.
        db.execute("""
            INSERT INTO registration_codes
            (recipient, sent_at, window_start, sent_count, attempts, digest)
            VALUES (?, ?, ?, ?, 0, NULL)
            ON CONFLICT(recipient) DO UPDATE SET sent_at=excluded.sent_at,
                window_start=excluded.window_start, sent_count=excluded.sent_count
        """, (key, now, start, count + 1))
        db.commit()
        code = f"{secrets.randbelow(1_000_000):06d}"
        delivery = self.delivery_id(key, username, now)
        batch = "V" + delivery[:4].upper()
        try:
            receipt = self.send(destination, code, batch)
        except Exception as exc:
            raise diagnostic("delivery_failed", "本次发信失败。原验证码若仍有效可继续使用，或等 60 秒重发。",
                             503, smtp_status=getattr(exc, "smtp_code", None)) from None
        db.execute("BEGIN IMMEDIATE")
        remaining = now + LIFETIME - int(time.time())
        if remaining <= 0:
            raise diagnostic("delivery_timeout", "邮件投递时间过长，请重新获取验证码。", 409)
        changed = db.execute("""
            UPDATE registration_codes SET attempts = ?, digest = ?, active_at = ?
            WHERE recipient = ? AND sent_at = ?
        """, (MAX_TRIES, self.digest(key, username, now, code), now, key, now))
        if not changed.rowcount:
            raise diagnostic("superseded", "已有更新的发送请求，请核对最后一次发信页面的批次。", 409)
        payload = {"retryAfter": COOLDOWN, "expiresIn": remaining, "verificationId": delivery, "batch": batch}
        if self.simulated:
            payload["demoCode"] = receipt
        return payload

    def consume(self, db, username, value):
        _, key = self.recipient(value)
        code = value.get("code")
        if not isinstance(code, str) or not re.fullmatch(r"[0-9]{6}", code):
            raise VerificationError(400, "请输入 6 位数字验证码。")
        # Successful consumption, account creation and session creation share one transaction.
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM registration_codes WHERE recipient = ?", (key,)).fetchone()
        delivery = value.get("verificationId")
        if not row or row["active_at"] is None:
            raise diagnostic("missing", CHANGED if delivery is not None else INVALID_CODE)
        active = row["active_at"]
        if delivery is not None and not (
            isinstance(delivery, str) and re.fullmatch("[0-9a-f]{64}", delivery)
            and hmac.compare_digest(delivery, self.delivery_id(key, username, active))
        ):
            raise diagnostic("delivery_changed", CHANGED)

        # Old tabs can still register, but an address alone must not reveal verification state.
        def reject(reason, message):
            raise diagnostic(reason, message if delivery else INVALID_CODE)

        if row["digest"] is None:
            reject("used", "验证码已使用。若已注册，请直接登录。")
        if not row["attempts"]:
            reject("exhausted", EXHAUSTED)
        if active <= int(time.time()) - LIFETIME:
            reject("expired", "验证码已超过 5 分钟，请重新获取。")
        expected = self.digest(key, username, active, code)
        if not hmac.compare_digest(row["digest"], expected):
            db.execute("UPDATE registration_codes SET attempts = attempts - 1 WHERE recipient = ?", (key,))
            db.commit()  # An invalid attempt must survive the request error.
            left = row["attempts"] - 1
            if not left:
                reject("exhausted", EXHAUSTED)
            reject("mismatch", f"验证码不正确，请核对邮件批次和 6 位数字。还可尝试 {left} 次。")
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


def send_email(destination, code, batch, *, host, sender, password, socket_path=None):
    message = EmailMessage()
    message["From"] = sender
    message["To"] = destination
    message["Subject"] = f"自由编程协会 · 注册验证码 · {batch}"
    message["Date"] = formatdate(usegmt=True)
    message["Message-ID"] = make_msgid(domain=sender.split("@")[1])
    message.set_content(
        f"你的注册验证码是 {code}，{LIFETIME // 60} 分钟内有效。\n"
        f"请确认注册页显示的邮件批次为 {batch}。重发成功后，之前的验证码失效。\n"
        "请勿转发验证码。如非本人操作，请忽略这封邮件。"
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
