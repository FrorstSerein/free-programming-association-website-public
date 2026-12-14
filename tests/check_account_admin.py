"""Exercise admin controls only against a fresh local server and disposable database."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
import secrets
import sys
from tempfile import TemporaryDirectory
import time
import unittest

from check_preview import Client, SITE, serve, upload

sys.path.insert(0, str(SITE))
from association import RequestError, database, initialize, insert_user


ACCOUNTS = "/api/admin/accounts"
HEARTBEAT = "/api/session/heartbeat"


class AccountAdminTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        home = Path(stack.enter_context(TemporaryDirectory()))
        self.db = home / "association.sqlite3"
        initialize(self.db)
        self.password = secrets.token_urlsafe(24)
        with database(self.db) as db:
            self.actor_id = insert_user(db, "demo001", self.password, "admin")["id"]
            self.other_id = insert_user(db, "demo002", self.password, "admin")["id"]
            self.member_id = insert_user(db, "demo000", self.password, "member")["id"]
        self.port = stack.enter_context(serve(home))
        self.admin = self.login("demo001")
        self.member = self.login("demo000")

    def login(self, username, expected=200):
        client = Client(self.port)
        client.request("/api/login", expected, {"username": username, "password": self.password})
        return client

    def row(self, user_id=None):
        result = self.admin.request(ACCOUNTS, 200)[1]
        self.assertEqual(result["currentId"], self.actor_id)
        return next(row for row in result["accounts"] if row["id"] == (user_id or self.member_id))

    def change(self, row, action, expected=200, **extra):
        return self.admin.request(f"{ACCOUNTS}/{row['id']}", expected, {
            "action": action, "revision": row["revision"], **extra,
        })[1]

    def test_visibility_and_permissions(self):
        member = self.row()
        self.assertEqual(set(member), {
            "id", "username", "role", "status", "revision", "restrictedUntil", "posts", "resources", "sessions", "online",
        })
        self.assertEqual(len(self.admin.request(ACCOUNTS, 200)[1]["accounts"]), 3)
        for client, status in ((Client(self.port), 401), (self.member, 403)):
            client.request(ACCOUNTS, status)
            client.request(f"{ACCOUNTS}/{self.member_id}", status, {"action": "block", "revision": member["revision"]})
        for user_id in (self.actor_id, self.other_id):
            target = self.row(user_id)
            for action in ("block", "restrict", "restore", "logout", "delete"):
                self.change(target, action, 403, confirmUsername=target["username"], posts=0, resources=0, hours=1)
        self.change(member, "promote", 400)
        for hours in (0, True, -1, 9999, 1.5, "24"):
            self.change(member, "restrict", 400, hours=hours)
        self.assertEqual(member, self.row())

    def test_restrict_revoke_and_expire(self):
        extra = self.login("demo000")
        row = self.row()
        self.assertEqual(row["sessions"], 1)
        self.assertIsNone(self.member.request("/api/session", 200)[1]["user"])
        self.change(row, "restrict", hours=24)
        locked = self.row()
        self.assertEqual((locked["status"], locked["sessions"]), ("restricted", 0))
        self.assertAlmostEqual(locked["restrictedUntil"] - time.time(), 86400, delta=5)
        for client in (self.member, extra):
            self.assertIsNone(client.request("/api/session", 200)[1]["user"])
            client.request("/api/entries", 401, {})
            client.request("/api/guide/status", 401)
            client.request("/member.html", 303)
        self.login("demo000", 403)
        self.change(row, "restore", 409)
        # Advance just this member's deadline without waiting or changing the system clock.
        with database(self.db) as db:
            db.execute("UPDATE account_access SET restricted_until = ? WHERE user_id = ?",
                       (int(time.time()) - 1, self.member_id))
        self.assertEqual(self.row()["status"], "active")
        self.login("demo000")
        self.assertIsNone(extra.request("/api/session", 200)[1]["user"])

    def test_member_takeover_requires_success_and_serializes_simultaneous_logins(self):
        Client(self.port).request("/api/login", 401, {"username": "demo000", "password": self.password + "x"})
        self.member.request(HEARTBEAT, 200, {})
        with ThreadPoolExecutor(max_workers=2) as pool:
            devices = list(pool.map(self.login, ("demo000", "DEMO000")))
        self.member.request(HEARTBEAT, 401, {})
        self.member.request("/api/logout", 200, {})
        users = [device.request("/api/session", 200)[1]["user"] for device in devices]
        self.assertCountEqual([u and u["id"] for u in users], [self.member_id, None])
        row = self.row()
        self.assertEqual((row["sessions"], row["online"]), (1, 1))

    def test_admin_presence_counts_distinct_active_sessions_only(self):
        second = self.login("demo001")
        monitor = {"monitor": True}
        Client(self.port).request(HEARTBEAT, 401, monitor)
        self.member.request(HEARTBEAT, 403, monitor)
        self.assertEqual(second.request(HEARTBEAT, 200, {})[1], {"ok": True})

        def count():
            return self.admin.request(HEARTBEAT, 200, monitor)[1]["usage"][str(self.actor_id)]

        self.assertEqual(count(), {"online": 2, "sessions": 2})
        # Multiple tabs share a cookie. Only the browser making the next request becomes active.
        with database(self.db) as db:
            db.execute("UPDATE sessions SET last_seen = 0 WHERE user_id = ?", (self.actor_id,))
        self.assertEqual(count(), {"online": 1, "sessions": 2})
        self.assertEqual(count(), {"online": 1, "sessions": 2})
        second.request(HEARTBEAT, 200, {})
        self.assertEqual(self.row(self.actor_id)["online"], 2)
        second.request("/api/logout", 200, {})
        self.assertEqual(count(), {"online": 1, "sessions": 1})

    def test_collapsed_account_list_only_counts_the_current_admin(self):
        self.login("demo001")
        self.login("demo002")
        summary = {"monitor": True, "currentOnly": True}
        self.member.request(HEARTBEAT, 403, summary)
        self.assertEqual(self.member.request(HEARTBEAT, 200, {"currentOnly": True})[1], {"ok": True})
        result = self.admin.request(HEARTBEAT, 200, summary)[1]
        self.assertEqual(result["window"], 15)
        self.assertEqual(result["usage"], {str(self.actor_id): {"online": 2, "sessions": 2}})
        # Existing clients and the expanded list still get all accounts with valid sessions.
        for request in ({"monitor": True}, {"monitor": True, "currentOnly": False}):
            usage = self.admin.request(HEARTBEAT, 200, request)[1]["usage"]
            self.assertEqual(set(usage), {str(self.actor_id), str(self.other_id), str(self.member_id)})
            self.assertEqual(usage[str(self.actor_id)], result["usage"][str(self.actor_id)])

    def test_upgrade_keeps_accounts_and_only_latest_member_session(self):
        with database(self.db) as db:
            with self.assertRaises(RequestError):
                insert_user(db, "demo009", self.password, "admin")
            # Recreate all twelve retired accounts with their existing credentials.
            retired_names = [f"demo{number:03}" for number in range(9, 21)]
            db.executemany("""
                INSERT INTO users (username, salt, password, role)
                SELECT ?, salt, password, 'admin' FROM users WHERE id = ?
            """, [(name, self.member_id) for name in retired_names])
            legacy = db.execute("SELECT id FROM users WHERE username = 'demo009'").fetchone()[0]
        retired = self.login("demo009")
        post = {"kind": "post", "category": "学习交流", "title": "升级前发布", "body": "保留原文"}
        retired.request("/api/entries", 201, post)
        [entry] = retired.entries(scope="mine")
        with database(self.db) as db:
            db.execute("ALTER TABLE sessions DROP COLUMN last_seen")
            db.execute("""
                INSERT INTO sessions (token, user_id, expires_at)
                SELECT 'older', user_id, expires_at - 60 FROM sessions WHERE user_id = ?
            """, (self.member_id,))
        initialize(self.db)
        initialize(self.db)
        self.assertEqual(self.row()["sessions"], 1)
        self.member.request(HEARTBEAT, 200, {})
        retired.request(HEARTBEAT, 401, {})
        downgraded = self.login("demo009")
        self.assertEqual(downgraded.request("/api/session", 200)[1]["user"],
                         {"id": legacy, "username": "demo009", "role": "member"})
        downgraded.request(ACCOUNTS, 403)
        self.assertEqual(downgraded.entries(scope="mine"), [entry])
        accounts = self.admin.request(ACCOUNTS, 200)[1]["accounts"]
        roles = {row["username"]: row["role"] for row in accounts}
        for name in retired_names:
            self.assertEqual(roles[name], "member")

    def test_block_restore_and_force_logout(self):
        self.change(self.row(), "logout")
        self.assertIsNone(self.member.request("/api/session", 200)[1]["user"])
        other_session = self.login("demo000")
        self.change(self.row(), "restrict", hours=1)
        self.change(self.row(), "restore")
        self.login("demo000")
        self.change(self.row(), "block")
        initialize(self.db)
        blocked = self.row()
        self.assertEqual((blocked["status"], blocked["restrictedUntil"], blocked["sessions"]), ("blocked", None, 0))
        self.login("demo000", 403)
        self.change(blocked, "restrict", 409, hours=24)
        self.change(blocked, "logout", 409)
        self.change(blocked, "restore")
        self.login("demo000")
        self.assertIsNone(other_session.request("/api/session", 200)[1]["user"])

    def test_delete_exact_owner_and_all_attachments(self):
        photo = (SITE / "assets/carousel/association-members-480.webp").read_bytes()
        post = {"kind": "post", "category": "项目实践", "title": "图片", "body": "测试",
                "attachments": [upload("a.webp", photo), upload("b.webp", photo)]}
        keep = self.admin.request("/api/entries", 201, post)[1]["id"]
        item = self.member.request("/api/entries", 201, post)[1]["id"]
        self.admin.request(f"/api/admin/entries/{item}", 200, {"action": "feature"})
        row = self.row()
        self.change(row, "delete", 400, confirmUsername="wrong", posts=1, resources=0)
        resource = self.member.request("/api/entries", 201, {
            "kind": "resource", "category": "算法训练", "title": "附件", "attachment": upload("a.txt", b"abc"),
        })[1]["id"]
        self.admin.request(f"/api/admin/entries/{resource}", 200, {"action": "hide"})
        self.change(row, "delete", 409, confirmUsername="demo000", posts=1, resources=0)
        self.assertEqual(self.member.request("/api/session", 200)[1]["user"]["id"], self.member_id)
        row = self.row()
        self.assertEqual((row["posts"], row["resources"]), (1, 1))
        result = self.change(row, "delete", confirmUsername="demo000", posts=1, resources=1)
        self.assertEqual({u["id"] for u in result["accounts"]}, {self.actor_id, self.other_id})
        self.member.request("/api/entries", 401)
        self.login("demo000", 401)
        for suffix in (str(item), f"{item}/1", str(resource)):
            self.admin.request("/api/attachments/" + suffix, 404)
        self.assertEqual(self.admin.request(f"/api/attachments/{keep}/1", 200)[1], photo)
        self.assertGreater(self.admin.request("/api/entries", 201, post)[1]["id"], resource)
        with database(self.db) as db:
            self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
            self.assertFalse(db.execute("SELECT 1 FROM entry_images WHERE entry_id = ?", (item,)).fetchone())
            self.assertFalse(db.execute("SELECT 1 FROM account_access WHERE user_id = ?", (self.member_id,)).fetchone())
            replacement = insert_user(db, "demo000", self.password, "member")
        self.assertEqual(replacement["id"], self.member_id)
        self.change(row, "delete", 409, confirmUsername="demo000", posts=0, resources=0)
        self.login("demo000")

    def test_concurrent_admins_cannot_overwrite_each_other(self):
        row = self.row()
        other = self.login("demo002")

        def update(client, action):
            _, result = client.request(f"{ACCOUNTS}/{self.member_id}", (200, 409), {
                "action": action, "revision": row["revision"], "hours": 24,
            })
            return "accounts" in result

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(update, (self.admin, other), ("block", "restrict")))
        self.assertEqual(sum(outcomes), 1)
        self.login("demo000", 403)


if __name__ == "__main__":
    unittest.main(verbosity=2)
