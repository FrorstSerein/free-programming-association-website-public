"""Verify email-only registration without sending real email."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
import json
import os
from pathlib import Path
import secrets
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
        verification = registration.Verification(secrets.token_bytes(32), self.inbox.__setitem__)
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
        self.assertEqual(json.loads(response.data), {"retryAfter": 60})
        code = self.inbox[details["contact"]]
        self.assertRegex(code, r"^[0-9]{6}$")
        return {**self.credentials, **details, "code": code}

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
        self.assertEqual(self.request(data).status, 400)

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
            self.assertEqual(self.request(first).status, 400)
        with patch("registration.time.time", return_value=1360):
            self.assertEqual(self.request(second).status, 400)

    def test_failed_attempts_survive_errors(self):
        data = self.issue(self.email)
        wrong = f"{(int(data['code']) + 1) % 1000000:06d}"
        for _ in range(5):
            self.assertEqual(self.request({**data, "code": wrong}).status, 400)
        self.assertEqual(self.request(data).status, 400)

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
        def fail(recipient, code):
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
            registration.live_verification().send("a@example.test", "012345")
        self.assertEqual(smtp.call_args.args, ("smtpdm.aliyun.com", 465))
        connection = smtp.return_value.__enter__.return_value
        connection.login.assert_called_once_with("club@example.test", "dummy")
        message = connection.send_message.call_args.args[0]
        self.assertEqual(message["From"], "club@example.test")
        self.assertEqual(message["To"], "a@example.test")
        self.assertIn("012345", message.get_content())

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
