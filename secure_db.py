"""SQLCipher storage, account identifiers and user-controlled key recovery."""
from contextlib import closing
import hmac
import os
from pathlib import Path
import re
import secrets
from threading import BoundedSemaphore

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
from sqlcipher3 import dbapi2 as sqlite3

from key_vault import DB_PURPOSE, Locked, atomic_write, protect, unprotect
from service_secrets import read_secret


PLAIN_HEADER = b"SQLite format 3\0"
RECOVERY_HEADER = b"Association/Recovery/1\0"
_hash_slots = BoundedSemaphore(4)


def derive_password(password, salt):
    with _hash_slots:
        return Argon2id(salt=salt, length=32, iterations=3, lanes=1,
                        memory_cost=65536).derive(password.encode("utf-8"))


def is_plain(path):
    with path.open("rb") as file:
        return file.read(16) == PLAIN_HEADER


def key_path(path):
    return path.with_suffix(path.suffix + ".dpapi")


def save_root(path, root, *, replace=False):
    wrapped = protect(root, DB_PURPOSE)
    if not hmac.compare_digest(unprotect(wrapped, DB_PURPOSE), root):
        raise Locked("无法验证数据库密钥。")
    atomic_write(key_path(path), wrapped, replace=replace)


def root_key(path, *, create=False):
    """A wrong, unreadable or missing existing key must never trigger a reset."""
    external = read_secret("ASSOCIATION_DB_KEY")
    if external is not None:
        if not re.fullmatch(r"[a-fA-F0-9]{64}", external):
            raise Locked("ASSOCIATION_DB_KEY 需要 32 字节随机密钥的 64 位十六进制表示。")
        return bytes.fromhex(external)
    if os.name != "nt":
        raise Locked("请通过服务器密钥管理器提供 ASSOCIATION_DB_KEY。")
    try:
        envelope = key_path(path).read_bytes()
    except FileNotFoundError:
        if not create:
            raise Locked("数据库密钥缺失，请先恢复。未新建或覆盖数据库。") from None
        try:
            save_root(path, secrets.token_bytes(32))
        except FileExistsError:
            pass  # Another worker completed the first write.
        envelope = key_path(path).read_bytes()
    root = unprotect(envelope, DB_PURPOSE)
    if len(root) != 32:
        raise Locked("数据库密钥文件无效。")
    return root


def subkey(root, purpose):
    return hmac.digest(root, b"association/v1/" + purpose, "sha256")


def cipher_key(root):
    # SQLCipher's raw-key syntax. Only the internally derived 32-byte value is formatted.
    return "x'" + subkey(root, b"sqlcipher").hex() + "'"


def register_fields(db, root, field):
    """Randomized names for display, independent case-insensitive indexes for lookup."""
    aad = b"association/v1/" + field.encode()
    box = AESGCM(subkey(root, aad + b"/value"))
    lookup = subkey(root, aad + b"/lookup")

    def tag(value):
        return hmac.digest(lookup, value.lower().encode(), "sha256")

    def seal(value):
        nonce = secrets.token_bytes(12)
        return nonce + box.encrypt(nonce, value.encode(), aad)

    def reveal(data):
        if data is None:
            return None
        return box.decrypt(data[:12], data[12:], aad).decode()

    db.create_function(field + "_tag", 1, tag)
    db.create_function(field + "_seal", 1, seal)
    db.create_function(field + "_name", 1, reveal)


def upgrade_fields(db, table, column, field):
    # Called only with fixed schema identifiers during initialization.
    box = column + "_box"
    if not any(row[1] == box for row in db.execute(f"PRAGMA table_info({table})")):
        db.execute(f"ALTER TABLE {table} ADD COLUMN {box} BLOB")
        db.execute(f"UPDATE {table} SET {box} = {field}_seal({column}), {column} = {field}_tag({column})")
    if db.execute(f"SELECT 1 FROM {table} WHERE {box} IS NULL LIMIT 1").fetchone():
        raise Locked("账号加密状态不完整，请使用升级前的备份检查。")


def connect(path, *, root=None, create=False, stream_reader=False):
    if not create and not path.is_file():
        raise Locked("数据库不存在。")
    if root is None:
        root = root_key(path, create=create and (not path.exists() or not path.stat().st_size))
    # Starlette may schedule consecutive reads on different workers. Only a
    # single response iterator owns this connection and it cannot perform writes.
    db = sqlite3.connect(str(path), timeout=8, check_same_thread=not stream_reader)
    try:
        if not db.execute("PRAGMA cipher_version").fetchone():
            raise Locked("SQLCipher 未加载，已停止打开数据库。")
        db.execute('PRAGMA key = "' + cipher_key(root) + '"')
        db.execute("PRAGMA trusted_schema = OFF")
        db.execute("PRAGMA temp_store = MEMORY")
        db.execute("PRAGMA secure_delete = ON")
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("SELECT count(*) FROM sqlite_master").fetchone()
        register_fields(db, root, "member")
        register_fields(db, root, "judge")
        db.row_factory = sqlite3.Row
        if stream_reader:
            db.execute("PRAGMA query_only = ON")
        return db
    except BaseException:
        db.close()
        raise


def verify(db):
    if (db.execute("PRAGMA cipher_integrity_check").fetchone()
            or db.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
            or db.execute("PRAGMA foreign_key_check").fetchone()):
        raise Locked("数据库完整性检查未通过。")


def export_recovery(path, destination, phrase):
    if len(phrase) < 12:
        raise ValueError("恢复口令至少 12 个字符。")
    root = root_key(path)
    with closing(connect(path, root=root)) as db:
        verify(db)
    salt, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
    content = AESGCM(derive_password(phrase, salt)).encrypt(nonce, root, RECOVERY_HEADER)
    atomic_write(destination, RECOVERY_HEADER + salt + nonce + content, replace=False)


def recovery_key(source, phrase):
    try:
        data = source.read_bytes()
        header = len(RECOVERY_HEADER)
        if not data.startswith(RECOVERY_HEADER) or len(data) != header + 76:
            raise ValueError
        salt, nonce, sealed = data[header:header+16], data[header+16:header+28], data[header+28:]
        return AESGCM(derive_password(phrase, salt)).decrypt(nonce, sealed, RECOVERY_HEADER)
    except Exception:
        raise Locked("恢复口令或文件无效。") from None


def restore_recovery(path, source, phrase):
    if read_secret("ASSOCIATION_DB_KEY") is not None:
        raise Locked("当前数据库由外部密钥管理，不能覆盖。")
    try:
        root = recovery_key(source, phrase)
        with closing(connect(path, root=root)) as db:
            verify(db)
    except Exception:
        raise Locked("恢复口令、恢复文件或目标数据库不匹配。原密钥未修改。") from None
    save_root(path, root, replace=True)
