"""Create an encrypted SQLite snapshot or recover it into a new directory."""
import argparse
from contextlib import closing
from getpass import getpass
import hmac
from pathlib import Path
import shutil
import tempfile

from key_vault import Locked
import secure_db
from service_secrets import read_secret

DATABASE = "association.sqlite3"
AUTH = "snapshot.hmac"


def authenticator(path, root):
    mac = hmac.new(secure_db.subkey(root, b"backup/v1"), digestmod="sha256")
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(256 * 1024), b""):
            mac.update(chunk)
    return mac.hexdigest()


def new_directory(folder):
    folder = folder.resolve()
    if folder.is_relative_to(Path(__file__).resolve().parent):
        raise ValueError("请选择仓库以外的独立目录。")
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    return folder


def backup(data, destination):
    source = data / DATABASE
    root = secure_db.root_key(source)
    with closing(secure_db.connect(source, root=root, stream_reader=True)) as db:
        db.execute("BEGIN")
        secure_db.verify(db)
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='users'").fetchone():
            raise Locked("源文件不是协会数据库。")
        folder = new_directory(destination)
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            copy = Path(temp) / DATABASE
            with closing(secure_db.connect(copy, root=root, create=True)) as target:
                db.backup(target, pages=128)
                target.execute("PRAGMA journal_mode=DELETE")
            with closing(secure_db.connect(copy, root=root)) as check:
                secure_db.verify(check)
            (folder / AUTH).write_text(authenticator(copy, root), encoding="ascii")
            copy.rename(folder / DATABASE)


def restore(archive, destination, *, recovery=None, phrase=None):
    if recovery is None:
        if read_secret("ASSOCIATION_DB_KEY") is None:
            raise Locked("请先提供配套的外部数据库密钥，或指定 Windows 恢复文件。")
        root = secure_db.root_key(archive / DATABASE)
    else:
        if read_secret("ASSOCIATION_DB_KEY") is not None:
            raise Locked("请只选用一种数据库密钥来源。")
        root = secure_db.recovery_key(recovery, phrase)
    expected = (archive / AUTH).read_text(encoding="ascii")
    folder = new_directory(destination)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        copy = Path(temp) / DATABASE
        shutil.copyfile(archive / DATABASE, copy)
        if not hmac.compare_digest(expected, authenticator(copy, root)):
            raise Locked("密钥不匹配或备份文件已改变。")
        with closing(secure_db.connect(copy, root=root)) as db:
            secure_db.verify(db)
            # Invalidate transient authorizations only in the verified working copy.
            # Older snapshots may predate verification codes and write receipts.
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {"users", "sessions"} <= tables:
                raise Locked("备份缺少账号或会话表。")
            with db:
                for table in ("sessions", "registration_codes", "write_receipts"):
                    if table in tables:
                        db.execute(f"DELETE FROM {table}")
            secure_db.verify(db)
        if recovery is not None:
            secure_db.save_root(folder / DATABASE, root)
        copy.rename(folder / DATABASE)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["backup", "restore"])
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--recovery", type=Path, help="Windows 加密恢复文件，仅用于还原")
    args = parser.parse_args()
    try:
        if args.action == "backup":
            if args.recovery:
                parser.error("备份不接受恢复文件，请将其与备份分开保管。")
            backup(args.source, args.destination)
        else:
            restore(args.source, args.destination, recovery=args.recovery,
                    phrase=getpass("恢复口令 ") if args.recovery else None)
            print("旧会话、验证码和临时写入记录已清除，请重新登录。")
        print("已校验加密数据库，输出目录为", args.destination)
    except FileExistsError:
        parser.error("输出目录已经存在，请选择新目录。")
    except (Locked, ValueError, OSError, secure_db.sqlite3.Error):
        parser.error("未完成，请核对目录、权限、配套密钥和备份完整性。")
