"""Only disposable databases, credentials and local responses. No provider calls."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import secrets
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from association import SiteConfig, SiteRequest, database, initialize
import key_vault as vault
from migrate_database import migrate
import secure_db
import backup_database
import entries
import practice
from association import insert_user, verify_password
import xiaoyou


class Storage(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, XIAOYOU_MODE="auto", DASHSCOPE_WORKSPACE_ID=""))
        for name in ("ASSOCIATION_DB_KEY", "DASHSCOPE_API_KEY", "DEEPSEEK_API_KEY"):
            os.environ.pop(name, None)
            os.environ.pop(name + "_FILE", None)
        if os.name != "nt":
            os.environ["ASSOCIATION_DB_KEY"] = secrets.token_hex(32)
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.home / "association.sqlite3"
        self.backup = self.home / "backup"

    def test_encrypted_snapshot_keeps_wal_and_rejects_wrong_key_or_damage(self):
        key = secrets.token_hex(32)
        os.environ["ASSOCIATION_DB_KEY"] = key
        initialize(self.path)
        password = secrets.token_urlsafe(24)
        data = secrets.token_bytes(128 * 1024)
        with database(self.path) as db:
            user = insert_user(db, "demo_backup", password, "member")
            entries.publish(db, {"kind": "resource", "category": "课程资料", "title": "备份测试",
                                 "attachment": {"name": "sample.txt", "data": memoryview(data)}}, user)
            question = practice.exercise(db, user["id"], {"topic": "intro", "action": "open"})
            db.execute("INSERT INTO sessions VALUES ('fixture', ?, 2000000000, 0)", (user["id"],))
            db.execute("INSERT INTO registration_codes (recipient,sent_at,window_start,sent_count,attempts,digest) "
                       "VALUES (x'01',1,1,1,1,x'02')")
            db.execute("INSERT INTO write_receipts VALUES (?, '/test','fixture',x'03',200,'{}',1)", (user["id"],))
            db.commit()
            self.assertTrue(Path(str(self.path) + "-wal").is_file())
            backup_database.backup(self.home, self.backup)
            db.execute("UPDATE entries SET title='edited'")
        snapshot = self.backup / self.path.name
        self.assertEqual({p.name for p in self.backup.iterdir()}, {snapshot.name, "snapshot.hmac"})
        self.assertFalse(secure_db.is_plain(snapshot))
        self.assertNotIn(data[:256], snapshot.read_bytes())
        with patch.dict(os.environ, ASSOCIATION_DB_KEY=secrets.token_hex(32)):
            with self.assertRaises(vault.Locked):
                backup_database.restore(self.backup, self.home / "wrong")
            self.assertFalse((self.home / "wrong" / self.path.name).exists())
        restored = self.home / "restored"
        backup_database.restore(self.backup, restored)
        with self.assertRaises(FileExistsError):
            backup_database.restore(self.backup, restored)
        with database(restored / self.path.name) as db:
            for table in ("sessions", "registration_codes", "write_receipts"):
                self.assertEqual(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)
            self.assertTrue(verify_password(db.execute("SELECT * FROM users").fetchone(), password))
            row = db.execute("SELECT title,attachment FROM entries").fetchone()
            self.assertEqual((row["title"], row["attachment"]), ("备份测试", data))
            self.assertEqual(practice.exercise(db, user["id"], {"topic":"intro", "action":"open"})["token"],
                             question["token"])
            self.assertEqual(db.execute("SELECT badge FROM achievements").fetchone()[0], "resource")
        with snapshot.open("ab") as stream:
            stream.write(b"x")
        with self.assertRaises(vault.Locked):
            backup_database.restore(self.backup, self.home / "damaged")
        self.assertFalse((self.home / "damaged" / self.path.name).exists())

    def legacy(self):
        self.password = secrets.token_urlsafe(22)
        salt = secrets.token_bytes(16)
        digest = hashlib.pbkdf2_hmac("sha256", self.password.encode(), salt, 600000)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                    salt BLOB NOT NULL, password BLOB NOT NULL, role TEXT NOT NULL);
                CREATE TABLE vjudge_accounts(user_id INTEGER PRIMARY KEY REFERENCES users(id),
                    handle TEXT NOT NULL COLLATE NOCASE UNIQUE, updated_at INTEGER NOT NULL);
                CREATE TABLE sample (id INTEGER PRIMARY KEY, content BLOB NOT NULL);
            """)
            db.execute("INSERT INTO users VALUES(1,'TestMember',?,?,'member')", (salt, digest))
            db.execute("INSERT INTO vjudge_accounts VALUES(1,'SampleLearner',123)")
            db.execute("INSERT INTO sample VALUES (7,?)", (b"sample attachment" * 1000,))

    def login(self, value):
        site = SiteConfig(self.path, "https://club.test", False)
        req = SiteRequest(site, "POST", "/api/login", {"Host": "club.test", "Content-Type": "application/json"})
        req.prepare()
        return req.dispatch(json.dumps({"username": "testmember", "password": value}).encode())

    def test_migration_backup_fields_login_and_legacy_hash_upgrade(self):
        self.legacy()
        with self.assertRaises(vault.Locked):
            initialize(self.path)
        self.assertEqual(migrate(self.path, self.backup), (3, 3))
        for path in (self.path, self.backup / self.path.name):
            self.assertFalse(secure_db.is_plain(path))
            self.assertNotIn(b"sample attachment", path.read_bytes())
            with closing(sqlite3.connect(path)) as plain, self.assertRaises(sqlite3.DatabaseError):
                plain.execute("SELECT * FROM users").fetchone()
            with database(path) as db:
                secure_db.verify(db)
                self.assertEqual(db.execute("SELECT length(content) FROM sample").fetchone()[0], 17000)
        initialize(self.path)
        self.assertEqual(self.login(secrets.token_hex(16)).status, 401)
        with database(self.path) as db:
            row = db.execute("SELECT username, username_box, password FROM users").fetchone()
            self.assertEqual(len(row["password"]), 32)
            self.assertNotIn(b"TestMember", row["username"] + row["username_box"])
            self.assertEqual(db.execute("SELECT judge_name(handle_box) FROM vjudge_accounts "
                                        "WHERE handle=judge_tag('samplelearner')").fetchone()[0], "SampleLearner")
        first = self.login(self.password)
        self.assertEqual(first.status, 200)
        self.assertEqual(json.loads(first.data)["user"]["username"], "TestMember")
        initialize(self.path)
        self.assertEqual(self.login(self.password).status, 200)
        with database(self.path) as db:
            digest = db.execute("SELECT password FROM users").fetchone()[0]
            self.assertEqual((len(digest), digest[:1]), (33, b"\x01"))
            db.execute("INSERT INTO sample VALUES(9,?)", (b"secret-in-wal" * 1000,))
            db.commit()
            self.assertNotIn(b"secret-in-wal", Path(str(self.path) + "-wal").read_bytes())
        with self.assertRaises(vault.Locked):
            migrate(self.path, self.home / "again")

    def test_migration_aborts_before_replacement(self):
        self.legacy()
        with patch("migrate_database.compare", side_effect=vault.Locked("test")):
            with self.assertRaises(vault.Locked):
                migrate(self.path, self.backup)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT username FROM users").fetchone()[0], "TestMember")
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_wrong_server_key_does_not_recreate_db(self):
        with patch.dict(os.environ, ASSOCIATION_DB_KEY=secrets.token_hex(32)):
            initialize(self.path)
            before = self.path.read_bytes()
            with patch.dict(os.environ, ASSOCIATION_DB_KEY=secrets.token_hex(32)):
                with self.assertRaises(secure_db.sqlite3.DatabaseError):
                    initialize(self.path)
            self.assertTrue(before == self.path.read_bytes())
            with database(self.path) as db:
                secure_db.verify(db)

    @unittest.skipUnless(os.name == "nt", "Windows DPAPI")
    def test_portable_recovery_does_not_overwrite_wrong_database(self):
        initialize(self.path)
        phrase = secrets.token_urlsafe(24)
        recovery = self.home / "test.recovery"
        secure_db.export_recovery(self.path, recovery, phrase)
        original = secure_db.root_key(self.path)
        self.assertTrue(original not in recovery.read_bytes())
        other = self.home / "other.sqlite3"
        initialize(other)
        saved = secure_db.key_path(other).read_bytes()
        with self.assertRaises(vault.Locked):
            secure_db.restore_recovery(other, recovery, phrase)
        self.assertTrue(saved == secure_db.key_path(other).read_bytes())
        secure_db.key_path(self.path).unlink()
        with self.assertRaises(vault.Locked):
            initialize(self.path)
        with self.assertRaises(vault.Locked):
            secure_db.restore_recovery(self.path, recovery, phrase + "!")
        self.assertFalse(secure_db.key_path(self.path).exists())
        secure_db.restore_recovery(self.path, recovery, phrase)
        self.assertTrue(original == secure_db.root_key(self.path))
        initialize(self.path)

    @unittest.skipUnless(os.name == "nt", "Windows DPAPI and Credential Manager")
    def test_api_vault_two_layers_reload_tamper_and_removal(self):
        import win32cred
        keys = {name: secrets.token_hex(20) for name in ("qwen", "deepseek")}
        rev = vault.save(self.home, keys, None)
        path = self.home / vault.VAULT_FILE
        sealed = path.read_bytes()
        inner = vault.unprotect(sealed, vault.API_PURPOSE)
        self.addCleanup(win32cred.CredDelete, vault.credential_name(inner[:16]), 1, 0)
        for value in keys.values():
            self.assertTrue(value.encode() not in inner and value.encode() not in sealed)
        self.assertTrue(xiaoyou.configured_keys(self.home) == keys)
        with patch.dict(os.environ, XIAOYOU_MODE="offline"):
            self.assertFalse(xiaoyou.configured_keys(self.home))
        with self.assertRaises(vault.Locked):
            vault.save(self.home, {}, None)
        for broken in (sealed[:-1], vault.protect(inner[:-1] + bytes([inner[-1] ^ 1]), vault.API_PURPOSE)):
            path.write_bytes(broken)
            with patch.dict(os.environ, DEEPSEEK_API_KEY=secrets.token_hex(16)), patch.object(xiaoyou, "complete") as send:
                result = xiaoyou.answer(xiaoyou.prepare({"question": "你好"}, None), 1, self.home)
                self.assertTrue(result["locked"])
                self.assertEqual(result["reason"], "locked")
                send.assert_not_called()
            with self.assertRaises(vault.Locked):
                vault.save(self.home, {}, rev)
        path.write_bytes(sealed)
        rev = vault.save(self.home, {"deepseek": keys["deepseek"]}, rev)
        self.assertEqual(xiaoyou.status(directory=self.home)["providers"], ["deepseek"])
        vault.save(self.home, {}, rev)
        self.assertFalse(xiaoyou.status(directory=self.home)["online"])

    def test_connection_check_is_explicit_get_only(self):
        with patch.object(xiaoyou, "build_opener") as factory:
            endpoint = factory.return_value.open
            endpoint.return_value.__enter__.return_value.read.return_value = b'{"data":[]}'
            for route in ("qwen", "deepseek"):
                self.assertEqual(xiaoyou.check_connection(route, secrets.token_hex(20)), "ok")
                req = endpoint.call_args.args[0]
                self.assertEqual(req.get_method(), "GET")
                self.assertTrue(req.full_url.startswith("https://") and req.full_url.endswith("/models"))
                self.assertIsNone(req.data)


if __name__ == "__main__":
    unittest.main(verbosity=2)
