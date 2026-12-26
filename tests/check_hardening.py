"""Security regressions use only a throwaway encrypted database and local mocks."""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
import os
from pathlib import Path
import secrets
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from PIL import Image, PngImagePlugin

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import account_admin
import entries
import security_controls as security
import upload_guard
import xiaoyou
from association import SiteConfig, SiteRequest, initialize, database, insert_user
from association_api import configuration
from request_errors import RequestError
from registration import Verification


class SecurityTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, ASSOCIATION_DB_KEY=secrets.token_hex(32), XIAOYOU_MODE="offline"))
        os.environ.pop("ASSOCIATION_DB_KEY_FILE", None)
        self.path = self.home / "association.sqlite3"
        self.inbox = {}
        self.cfg = SiteConfig(self.path, "https://club.test", True,
                              Verification(secrets.token_bytes(32), lambda address, code, batch: self.inbox.update({address: code})))
        initialize(self.path)
        self.password = secrets.token_urlsafe(24)
        with database(self.path) as db:
            self.admin = insert_user(db, account_admin.ADMIN_NAMES[0], self.password, "admin")
            self.member = insert_user(db, "sample", self.password, "member")

    def request(self, path, body=None, *, cookie="", status=200):
        request = SiteRequest(self.cfg, "GET" if body is None else "POST", path, {
            "Host": "club.test", "Origin": "https://club.test", "Cookie": cookie, "Content-Type": "application/json",
        })
        request.prepare()
        result = request.dispatch(json.dumps(body).encode() if body is not None else b"")
        self.assertEqual(result.status, status, path)
        return result

    def login(self, account):
        result = self.request("/api/login", {"username": account["username"], "password": self.password})
        return result.headers["Set-Cookie"].split(";", 1)[0]

    def test_registration_admission_and_audit(self):
        admin = self.login(self.admin)
        details = {"username": "applicant", "contact": "example@example.test"}
        self.request("/api/register", {**details, "action": "send-code"})
        code = self.inbox[details["contact"]]
        password = secrets.token_hex(4)
        for pw, expected in ((password[:7], 400), (password, 201)):
            result = self.request("/api/register", {**details, "password": pw, "confirmPassword": pw,
                                                   "code": code, "role": "admin", "pending": True}, status=expected)
        applicant = json.loads(result.data)["user"]
        self.assertEqual(applicant["role"], "member")
        self.assertFalse(applicant.get("pending"))
        cookie = result.headers["Set-Cookie"].split(";", 1)[0]
        self.request("/member.html", cookie=cookie)
        self.assertIn(b"member-roster-grid", self.request("/index.html", cookie=cookie).data)
        self.request("/api/entries", cookie=cookie)
        self.request("/api/admin/security-events", cookie=cookie, status=403)
        listing = self.request("/api/admin/accounts?page=1&role=pending", cookie=admin)
        self.assertEqual(json.loads(listing.data)["accounts"], [])
        logs = self.request("/api/admin/security-events", cookie=admin).data.decode()
        self.assertIn("注册成功", logs)
        for private in (details["contact"], details["username"], password, cookie):
            self.assertNotIn(private, logs)

    def test_legacy_pending_accounts(self):
        admin = self.login(self.admin)
        member = self.login(self.member)
        with database(self.path) as db:
            uid = entries.publish(db, {"kind": "resource", "category": "算法训练", "title": "示例",
                                      "attachment": {"name": "notes.md", "data": memoryview(b"demo")}},
                                  self.member)["id"]
            applicant = insert_user(db, "old_applicant", self.password, "member")
            db.execute("INSERT INTO pending_members VALUES (?)", (applicant["id"],))
        pending = self.login(applicant)
        self.assertIn(b"member-roster-grid", self.request("/index.html", cookie=member).data)
        page = self.request("/index.html", cookie=pending).data
        self.assertNotIn(b"member-roster-grid", page)
        self.assertIn(b"data-review-logout", page)
        self.assertIn(b'id="exercise"', page)
        self.request("/member.html", cookie=pending, status=303)
        self.request("/api/entries", cookie=pending, status=403)
        self.request("/api/entries", {"kind": "post"}, cookie=pending, status=403)
        self.request(f"/api/attachments/{uid}", cookie=pending, status=403)
        self.request("/api/admin/security-events", cookie=member, status=403)
        listing = self.request("/api/admin/accounts?page=1&role=pending", cookie=admin)
        row, = json.loads(listing.data)["accounts"]
        self.assertEqual(row["id"], applicant["id"])
        endpoint = f"/api/admin/accounts/{row['id']}"
        approve = {"revision": row["revision"], "action": "approve"}
        self.request(endpoint, approve, cookie=member, status=403)
        self.request(endpoint, approve, cookie=admin)
        self.request(endpoint, approve, cookie=admin, status=409)
        self.request("/member.html", cookie=pending)
        self.assertIn(b"member-roster-grid", self.request("/index.html", cookie=pending).data)
        self.request("/api/entries", cookie=pending)
        logs = self.request("/api/admin/security-events", cookie=admin).data.decode()
        self.assertIn("通过入会审核", logs)
        for private in (applicant["username"], self.password, pending):
            self.assertNotIn(private, logs)

    def test_sign_in_cooldown_does_not_revoke_active_session(self):
        cookie = self.login(self.member)
        with database(self.path) as db:
            for _ in range(security.FAIL_LIMIT):
                security.failed_login(db, "Sample", self.member)
        credentials = {"username": "sample", "password": self.password}
        self.request("/api/login", credentials, status=429)
        self.request("/member.html", cookie=cookie)
        with database(self.path) as db:
            db.execute("UPDATE login_failures SET retry_at=0")
        self.request("/api/login", credentials)
        with database(self.path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM login_failures").fetchone()[0], 0)

    def test_daily_site_and_personal_limit_is_atomic(self):
        def attempt(account):
            with database(self.path) as db:
                return security.reserve_model_call(db, account["id"])
        with patch.dict(os.environ, XIAOYOU_DAILY_ACCOUNT_LIMIT="2", XIAOYOU_DAILY_SITE_LIMIT="3"):
            with ThreadPoolExecutor(4) as pool:
                self.assertEqual(sum(pool.map(attempt, [self.member] * 5)), 2)
            initialize(self.path)
            self.assertTrue(attempt(self.admin))
            self.assertFalse(attempt(self.admin))
            with patch("security_controls.time.time", return_value=4102444800):
                self.assertTrue(attempt(self.member))

    def test_private_question_and_quota_stay_offline(self):
        session = self.login(self.member)
        def ask(text, **extra):
            result = self.request("/api/guide/chat", {"question": text, **extra}, cookie=session)
            return json.loads(result.data)
        with patch.object(xiaoyou, "configured_keys", return_value={"qwen": secrets.token_hex(12)}), \
             patch.object(xiaoyou, "complete") as call, patch.dict(os.environ, XIAOYOU_DAILY_SITE_LIMIT="0"):
            self.assertEqual(ask("验证码是" + "123456")["reason"], "sensitive")
            self.assertEqual(ask("你好", offline=True)["source"], "offline")
            self.assertEqual(ask("你好")["reason"], "daily")
            call.assert_not_called()
        turn = xiaoyou.prepare({"question": "回信 demo@example.test",
            "history": [{"question": "学号 " + "12345678", "answer": "OK"},
                        {"question": "验证码为" + "888888", "answer": "omit"}]}, None)
        sent = json.dumps(xiaoyou.payload(turn, "qwen"))
        for fragment in ("demo@example.test", "12345678", "888888", "omit"):
            self.assertNotIn(fragment, sent)

    def test_upload_reencoding_archive_and_quota(self):
        source = BytesIO()
        notes = PngImagePlugin.PngInfo()
        notes.add_text("Comment", "test-metadata")
        Image.new("RGB", (8, 7), "red").save(source, "PNG", pnginfo=notes)
        clean = upload_guard.image_bytes(".png", source.getvalue(), 4096)
        with Image.open(BytesIO(clean)) as check:
            self.assertEqual(check.size, (8, 7))
            self.assertNotIn("Comment", check.info)
        with self.assertRaises(RequestError):
            upload_guard.image_bytes(".png", source.getvalue()[:12], 4096)
        with patch.object(upload_guard, "MAX_PIXELS", 20), self.assertRaises(RequestError):
            upload_guard.image_bytes(".png", source.getvalue(), 4096)
        for name in ("folder/example.txt", "unsafe.exe", "../invalid.txt"):
            archive = BytesIO()
            with ZipFile(archive, "w") as package:
                package.writestr(name, b"sample")
            if name.startswith("folder"):
                upload_guard.inspect_archive(archive.getvalue(), ".zip")
            else:
                with self.assertRaises(RequestError):
                    upload_guard.inspect_archive(archive.getvalue(), ".zip")
        with patch.object(upload_guard, "MEMBER_STORAGE", 6), database(self.path) as db:
            resource = {"kind": "resource", "category": "课程资料", "title": "资料",
                        "attachment": {"name": "sample.txt", "data": memoryview(b"demo")}}
            entries.publish(db, resource, self.member)
            with self.assertRaises(RequestError):
                entries.publish(db, resource, self.member)
            entries.publish(db, resource, self.admin)

    def test_remote_origin_requires_https(self):
        with patch.dict(os.environ, ASSOCIATION_DATA_DIR=str(self.home), ASSOCIATION_REGISTRATION_OPEN="0"):
            os.environ["ASSOCIATION_PUBLIC_ORIGIN"] = "http://club.test"
            with self.assertRaises(ValueError):
                configuration()
            os.environ["ASSOCIATION_PUBLIC_ORIGIN"] = "https://club.test"
            self.assertTrue(configuration().secure_cookies)
            os.environ["ASSOCIATION_PUBLIC_ORIGIN"] = "http://127.0.0.1:1234"
            self.assertFalse(configuration().secure_cookies)


if __name__ == "__main__":
    unittest.main(verbosity=2)
