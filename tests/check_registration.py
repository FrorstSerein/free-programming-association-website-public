"""Verify email-only registration without sending real email."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
import json
import os
from pathlib import Path
import secrets
import smtplib
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import registration
from association import SiteConfig, SiteRequest, database, initialize
from preview import preview_verification


class FreeMailTests(unittest.TestCase):
    def test_local_transport_checks_directmail_identity(self):
        transport = registration.LocalSMTPTransport.__new__(registration.LocalSMTPTransport)
        transport.context = Mock()
        transport.path = "/run/example-mail.sock"
        with patch("socket.AF_UNIX", 1, create=True), patch("socket.socket") as create:
            channel = create.return_value.__enter__.return_value
            result = transport._get_socket(registration.DEFAULT_HOST, 465, 8)
            channel.connect.assert_called_once_with(transport.path)
            channel.settimeout.assert_called_once_with(8)
            transport.context.wrap_socket.assert_called_once_with(
                channel, server_hostname=registration.DEFAULT_HOST)
            self.assertIs(result, transport.context.wrap_socket.return_value)

    def test_free_mail_stops_before_smtp(self):
        with TemporaryDirectory() as folder:
            ledger = Path(folder).resolve() / "mail.sqlite3"
            with closing(sqlite3.connect(ledger)) as db:
                db.execute("CREATE TABLE dispatches (reserved_at INTEGER NOT NULL)")
                db.executemany("INSERT INTO dispatches VALUES (?)", [(0,)] * 1799 + [(2_000_000,)] * 199)
                db.commit()
            with patch("registration.time.time", return_value=2_000_000):
                registration.reserve_free_mail(ledger)
                with self.assertRaisesRegex(registration.VerificationError, "今日"):
                    registration.reserve_free_mail(ledger)
            registration.reserve_free_mail(ledger)
            with self.assertRaisesRegex(registration.VerificationError, "暂停"):
                registration.reserve_free_mail(ledger)
            ledger.unlink()
            with self.assertRaisesRegex(registration.VerificationError, "核对"):
                registration.reserve_free_mail(ledger)
            self.assertFalse(ledger.exists())


class RegistrationTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        db = Path(folder.name) / "accounts.sqlite3"
        initialize(db)
        self.inbox = {}
        def deliver(address, code, batch):
            self.inbox[address] = (code, batch)
        verification = registration.Verification(secrets.token_bytes(32), deliver)
        self.site = SiteConfig(db, "https://club.test", True, verification)
        password = secrets.token_urlsafe(24)
        self.credentials = {"username": "member1", "password": password, "confirmPassword": password}
        self.email = {"contact": "hello@example.test"}

    def request(self, data):
        request = SiteRequest(self.site, "POST", "/api/register", {
            "Host": "club.test", "Content-Type": "application/json", "Origin": "https://club.test",
        })
        request.prepare()
        return request.dispatch(json.dumps(data).encode())

    def issue(self, details):
        response = self.request({"action": "send-code", "username": "member1", **details})
        self.assertEqual(response.status, 200)
        result = json.loads(response.data)
        self.assertEqual(result["retryAfter"], 60)
        self.assertTrue(0 < result["expiresIn"] <= 300)
        self.assertNotIn("demoCode", result)
        code, batch = self.inbox[details["contact"]]
        self.assertEqual(result["batch"], batch)
        self.assertRegex(batch, r"^V[0-9A-F]{4}$")
        self.assertRegex(code, r"^[0-9]{6}$")
        return {**self.credentials, **details, "code": code, "verificationId": result["verificationId"]}

    def rejected(self, data, expected):
        reply = self.request(data)
        self.assertEqual(reply.status, 400)
        error = json.loads(reply.data)["error"]
        self.assertIn(expected, error)
        self.assertRegex(error, r"排查号 [0-9A-F]{10}")

    def test_confirm_binding_and_replay(self):
        data = self.issue(self.email)
        for invalid in ({"username": "member2"}, {"confirmPassword": ""}, {"contact": "second@example.test"},
                        {"code": None}, {"channel": "sms"}):
            self.assertEqual(self.request({**data, **invalid}).status, 400)
        with database(self.site.db_path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM users").fetchone()[0], 0)
        reply = self.request({**data, "role": "admin"})
        self.assertEqual(reply.status, 201)
        self.assertEqual(json.loads(reply.data)["user"]["role"], "member")
        self.assertIn("Set-Cookie", reply.headers)
        self.rejected(data, "已使用")

    def test_one_winner_under_concurrent_submission(self):
        data = self.issue(self.email)
        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(self.request, [data, data]))
        self.assertEqual(sorted(reply.status for reply in replies), [201, 400])

    def test_resend_expiry_and_cooldown(self):
        with patch("registration.time.time", return_value=1000), patch("registration.secrets.randbelow", return_value=12):
            first = self.issue(self.email)
            self.assertEqual(first["code"], "000012")
            replay = {"action": "send-code", "username": "member2", **self.email}
            self.assertEqual(self.request(replay).status, 429)
        with patch("registration.time.time", return_value=1060), patch("registration.secrets.randbelow", return_value=13):
            second = self.issue(self.email)
            self.rejected(first, "页面或注册信息已变化")
            self.rejected({**second, "code": first["code"]}, "还可尝试 4 次")
        with patch("registration.time.time", return_value=1360):
            self.rejected(second, "超过 5 分钟")

    def test_failed_attempts_survive_errors(self):
        data = self.issue(self.email)
        wrong = f"{(int(data['code']) + 1) % 1000000:06d}"
        for left in range(4, -1, -1):
            self.rejected({**data, "code": wrong}, f"还可尝试 {left} 次" if left else "已用完")
        self.rejected(data, "已用完")

    def test_failed_resend_keeps_lifetime_attempts_and_private_diagnostics(self):
        with patch("registration.time.time", return_value=1000):
            original = self.issue(self.email)
            other = self.issue({"contact": "later@example.test"})
        wrong = f"{(int(original['code']) + 1) % 1000000:06d}"

        def fail(address, code, batch):
            raise smtplib.SMTPDataError(550, f"private delivery: {address} {code} {batch}".encode())
        self.site = replace(self.site, verification=replace(self.site.verification, send=fail))
        with self.assertLogs("registration", level="WARNING") as records:
            with patch("registration.time.time", return_value=1060):
                self.rejected({**original, "code": wrong}, "还可尝试 4 次")
                for data in (original, other):
                    request = {"action": "send-code", "username": "member1", "contact": data["contact"]}
                    failed = self.request(request)
                    self.assertEqual(failed.status, 503)
                    self.assertEqual(self.request(request).status, 429)
                self.rejected({**original, "code": wrong}, "还可尝试 3 次")
                self.assertEqual(self.request(original).status, 201)
            with patch("registration.time.time", return_value=1300):
                self.rejected(other, "超过 5 分钟")
        ref = json.loads(failed.data)["error"].split("排查号 ")[1].rstrip("）")
        self.assertIn(f"ref={ref} reason=delivery_failed smtp=550", "\n".join(records.output))
        for record in records.output:
            self.assertRegex(record, r"^WARNING:registration:registration_verification ref=[0-9A-F]{10} "
                             r"reason=(delivery_failed|expired|mismatch) smtp=(-|550)$")

    def test_upgrade_keeps_legacy_code(self):
        with closing(sqlite3.connect(":memory:")) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("CREATE TABLE registration_codes(recipient BLOB PRIMARY KEY, sent_at INTEGER, "
                       "window_start INTEGER, sent_count INTEGER, attempts INTEGER, digest BLOB)")
            verify = self.site.verification
            _, key = verify.recipient(self.email)
            digest = verify.digest(key, "member1", 1000, "012345")
            db.execute("INSERT INTO registration_codes VALUES(?,1000,1000,1,3,?)", (key, digest))
            registration.initialize(db)
            with patch("registration.time.time", return_value=1033):
                verify.consume(db, "member1", {**self.email, "code": "012345"})

    def test_closed_or_unconfigured_and_bad_recipient(self):
        send = {"action": "send-code", "username": "member1", **self.email}
        for wrong in ({"contact": "1" * 11}, {"channel": "sms"}, {"channel": None},
                      {"contact": "a@example.test\r\nCc:b@example.test"}):
            self.assertEqual(self.request({**send, **wrong}).status, 400)
        self.assertFalse(self.inbox)
        original = self.site
        for site in (replace(original, verification=preview_verification()), replace(original, registration_open=False),
                     replace(original, verification=None)):
            self.site = site
            self.assertEqual(self.request(send).status, 403)
            self.assertEqual(self.request(self.credentials).status, 403)
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ValueError):
            registration.live_verification()

    def test_failed_delivery_does_not_activate_code(self):
        def fail(recipient, code, batch):
            self.inbox[recipient] = code
            raise OSError("private provider details")
        self.site = replace(self.site, verification=replace(self.site.verification, send=fail))
        response = self.request({"action": "send-code", "username": "member1", **self.email})
        self.assertEqual(response.status, 503)
        self.assertNotIn(b"private", response.data)
        guessed = self.inbox[self.email["contact"]]
        self.assertEqual(self.request({**self.credentials, **self.email, "code": guessed}).status, 400)

    def test_directmail_delivery(self):
        env = {"ASSOCIATION_VERIFICATION_SECRET": secrets.token_hex(32),
               "ASSOCIATION_SMTP_USER": "club@example.test", "ASSOCIATION_SMTP_PASSWORD": "dummy"}
        with patch.dict(os.environ, env, clear=True), patch("smtplib.SMTP_SSL") as smtp:
            registration.live_verification().send("a@example.test", "012345", "VCAFE")
        self.assertEqual(smtp.call_args.args, ("smtpdm.aliyun.com", 465))
        connection = smtp.return_value.__enter__.return_value
        connection.login.assert_called_once_with("club@example.test", "dummy")
        message = connection.send_message.call_args.args[0]
        self.assertEqual(message["From"], "club@example.test")
        self.assertEqual(message["To"], "a@example.test")
        self.assertIn("012345", message.get_content())
        self.assertIn("VCAFE", message["Subject"])
        self.assertIn("VCAFE", message.get_content())

    def test_invalid_directmail_settings_close_registration(self):
        env = {"ASSOCIATION_VERIFICATION_SECRET": secrets.token_hex(32),
               "ASSOCIATION_SMTP_USER": "club@example.test", "ASSOCIATION_SMTP_PASSWORD": "dummy"}
        for key, bad in (("HOST", "smtp.example.test"), ("PORT", "25"), ("FROM", "other@example.test"),
                         ("USER", "missing-domain"), ("PASSWORD", "")):
            with self.subTest(key=key), patch.dict(os.environ, {**env, "ASSOCIATION_SMTP_" + key: bad}, clear=True):
                with self.assertRaises(ValueError):
                    registration.live_verification()


if __name__ == "__main__":
    unittest.main(verbosity=2)
