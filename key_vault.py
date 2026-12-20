"""Windows user-bound secrets. No configuration or decryption HTTP endpoints."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import tempfile

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


VAULT_FILE = "xiaoyou.vault"
SITE_DATA = Path(__file__).resolve().parent / ".preview-data"
API_PURPOSE = b"association/xiaoyou/v1"
DB_PURPOSE = b"association/database/v1"


class Locked(RuntimeError):
    """Safe for display. Never interpolate raw OS or provider error messages."""


def protect(data, purpose):
    try:
        import win32crypt
        return win32crypt.CryptProtectData(data, None, purpose, None, None, 1)
    except Exception:
        raise Locked("无法使用当前 Windows 账户加密数据。") from None


def unprotect(data, purpose):
    try:
        import win32crypt
        return win32crypt.CryptUnprotectData(data, purpose, None, None, 1)[1]
    except Exception:
        raise Locked("解密失败。请检查 Windows 账户和文件完整性。") from None


def atomic_write(path, data, *, replace=True):
    """Publish only complete, flushed ciphertext. Do not clobber a competing first write."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".protecting-", suffix=path.suffix)
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        if replace:
            os.replace(name, path)
        else:
            os.link(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def credential_name(identity):
    return "FreeProgrammingAssociation/Xiaoyou/" + identity.hex()


def new_master(identity):
    import win32cred
    master = secrets.token_bytes(32)
    win32cred.CredWrite({
        "TargetName": credential_name(identity),
        "Type": win32cred.CRED_TYPE_GENERIC, "UserName": "Xiaoyou",
        "CredentialBlob": master.hex(), "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
    }, 0)
    return master


def read_master(identity):
    import win32cred
    record = win32cred.CredRead(credential_name(identity), win32cred.CRED_TYPE_GENERIC, 0)
    return bytes.fromhex(record["CredentialBlob"].decode("utf-16-le"))


def validate(keys):
    if not isinstance(keys, dict) or keys.keys() - {"qwen", "deepseek"}:
        raise ValueError("不支持的模型。")
    for key in keys.values():
        if not isinstance(key, str) or not re.fullmatch(r"[!-~]{8,1024}", key):
            raise ValueError("请只粘贴完整的 API Key，不含空格、换行或 Bearer 前缀。")


def _read(path):
    try:
        blob = path.read_bytes()
    except FileNotFoundError:
        return None, None, None
    except OSError:
        raise Locked("无法读取小由密钥文件。") from None
    try:
        inner = unprotect(blob, API_PURPOSE)
        identity, nonce = inner[:16], inner[16:28]
        data = AESGCM(read_master(identity)).decrypt(nonce, inner[28:], API_PURPOSE + identity)
        keys = json.loads(data)
        validate(keys)
        return keys, hashlib.sha256(blob).digest(), identity
    except Exception:
        raise Locked("无法解锁小由密钥。请检查 Windows 账户、凭据管理器和密钥文件。") from None


def load(directory):
    keys, revision, _ = _read(Path(directory) / VAULT_FILE)
    return keys, revision


@contextmanager
def _writer(directory):
    import msvcrt
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / ".xiaoyou.lock").open("a+b") as lock:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            yield
        finally:
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def save(directory, keys, revision):
    validate(keys)
    path = Path(directory) / VAULT_FILE
    try:
        with _writer(path.parent):
            _, current, identity = _read(path)
            if current != revision:
                raise Locked("配置已在另一个窗口修改，请重新打开工具。")
            if identity is None:
                identity = secrets.token_bytes(16)
                master = new_master(identity)
            else:
                master = read_master(identity)
            nonce = secrets.token_bytes(12)
            sealed = AESGCM(master).encrypt(nonce, json.dumps(keys).encode(), API_PURPOSE + identity)
            blob = protect(identity + nonce + sealed, API_PURPOSE)
            # Check that this account can reopen both layers before replacing a working file.
            reopened = unprotect(blob, API_PURPOSE)
            if json.loads(AESGCM(read_master(identity)).decrypt(
                    reopened[16:28], reopened[28:], API_PURPOSE + identity)) != keys:
                raise Locked("密钥回读校验失败。")
            atomic_write(path, blob)
            return hashlib.sha256(blob).digest()
    except Locked:
        raise
    except Exception:
        raise Locked("保存失败，请检查目录权限、凭据管理器或其他配置窗口。") from None
