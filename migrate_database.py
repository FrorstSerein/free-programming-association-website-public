"""Offline-only migration. Validate the encrypted replacement before switching files."""
import argparse
from contextlib import closing
from itertools import zip_longest
import os
from pathlib import Path
import shutil
import tempfile

from key_vault import Locked, SITE_DATA
from service_secrets import read_secret
from secure_db import (cipher_key, connect, is_plain, key_path, root_key, sqlite3,
                       upgrade_fields, verify)


def compare(source, target, *, fields=False):
    """Check every retained value including attachments, without printing any user content."""
    def tables(db):
        return {row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}

    names = tables(source)
    if names != tables(target) or "users" not in names:
        raise Locked("迁移表结构不匹配。")
    count = 0
    for name in sorted(names):
        quoted = '"' + name.replace('"', '""') + '"'
        columns = [row[1] for row in source.execute(f"PRAGMA table_info({quoted})")]
        select = ['"' + col.replace('"', '""') + '"' for col in columns]
        if fields and name in {"users", "vjudge_accounts"}:
            col, field = ("username", "member") if name == "users" else ("handle", "judge")
            select[columns.index(col)] = f"{field}_name({col}_box)"
            if target.execute(f"SELECT 1 FROM {quoted} WHERE {col} != {field}_tag({field}_name({col}_box))").fetchone():
                raise Locked("账号查找索引校验失败。")
        original = source.execute(f"SELECT * FROM {quoted} ORDER BY rowid")
        migrated = target.execute(f"SELECT {','.join(select)} FROM {quoted} ORDER BY rowid")
        for left, right in zip_longest(original, migrated):
            if left is None or right is None or tuple(left) != tuple(right):
                raise Locked("逐行校验失败，未替换原库。")
            count += 1
    return len(names), count


def migrate(path, backup):
    path, backup = Path(path).resolve(strict=True), Path(backup).resolve()
    if not is_plain(path):
        raise Locked("仅接受旧版明文 SQLite，未覆盖现有文件。")
    if backup.exists():
        raise Locked("请选择尚不存在的专用备份目录。")
    external = read_secret("ASSOCIATION_DB_KEY")
    if os.name != "nt" and external is None:
        raise Locked("服务器迁移需要预先提供 ASSOCIATION_DB_KEY。")
    root = root_key(path, create=True)
    with tempfile.TemporaryDirectory(dir=path.parent, prefix=".protecting-") as staging:
        output = Path(staging) / path.name
        with closing(sqlite3.connect(str(path), timeout=2)) as source:
            source.execute("PRAGMA trusted_schema = OFF")
            source.execute("PRAGMA temp_store = MEMORY")
            if not source.execute("PRAGMA cipher_version").fetchone():
                raise Locked("缺少 SQLCipher。")
            if source.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
                raise Locked("旧库仍在使用，请先停止服务。")
            source.execute("PRAGMA locking_mode=EXCLUSIVE")
            source.execute("ATTACH DATABASE ? AS encrypted KEY ?", (str(output), cipher_key(root)))
            source.execute("BEGIN EXCLUSIVE")
            if source.execute("PRAGMA main.integrity_check").fetchone()[0] != "ok":
                raise Locked("旧库完整性校验失败。")
            version = source.execute("PRAGMA main.user_version").fetchone()[0]
            source.execute("SELECT sqlcipher_export('encrypted')").fetchall()
            source.execute(f"PRAGMA encrypted.user_version={int(version)}")
            source.commit()
            source.execute("DETACH DATABASE encrypted")
            if is_plain(output):
                raise Locked("加密导出校验失败。")
            with closing(connect(output, root=root)) as db:
                verify(db)
                compare(source, db)
                # Preserve the exact pre-upgrade records in a separately verified encrypted copy.
                backup.mkdir(mode=0o700, parents=True)
                copy = backup / path.name
                shutil.copyfile(output, copy)
                if external is None:
                    shutil.copyfile(key_path(path), key_path(copy))
                with closing(connect(copy)) as saved:
                    verify(saved)
                    compare(source, saved)
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    upgrade_fields(db, "users", "username", "member")
                    if db.execute("SELECT 1 FROM sqlite_master WHERE name='vjudge_accounts'").fetchone():
                        upgrade_fields(db, "vjudge_accounts", "handle", "judge")
                verify(db)
                result = compare(source, db, fields=True)
            before = path.stat()
        # The service must remain stopped across this short handoff on Windows.
        now = path.stat()
        if ((before.st_size, before.st_mtime_ns) != (now.st_size, now.st_mtime_ns)
                or any(Path(str(path) + suffix).exists() for suffix in ("-wal", "-shm", "-journal"))):
            raise Locked("原库仍有活动或新的写入，未替换。")
        with output.open("rb+") as file:
            os.fsync(file.fileno())
        os.replace(output, path)
    with closing(connect(path)) as live:
        verify(live)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=SITE_DATA)
    parser.add_argument("--backup", type=Path, required=True)
    args = parser.parse_args()
    tables, rows = migrate(args.data_dir / "association.sqlite3", args.backup)
    print(f"Encrypted and verified {tables} tables, {rows} rows. Encrypted backup verified.")
