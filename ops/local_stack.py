"""Local Compose secret initialization and opt-in health monitoring. Never deploys remotely."""
import argparse
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
SERVICES = ("api", "gateway", "edge")


def initialize(folder):
    if folder == ROOT or ROOT in folder.parents:
        raise ValueError("请选择仓库外的私有目录。")
    if os.name == "nt":
        # Older Windows Python builds ignore the POSIX mkdir mode. Create the directory
        # with a protected DACL before writing even the first secret.
        import win32api
        import win32file
        import win32security as acl
        import pywintypes
        folder.parent.mkdir(parents=True, exist_ok=True)
        token = acl.OpenProcessToken(win32api.GetCurrentProcess(), 8)
        sid = acl.ConvertSidToStringSid(acl.GetTokenInformation(token, acl.TokenUser)[0])
        attrs = pywintypes.SECURITY_ATTRIBUTES()
        attrs.SECURITY_DESCRIPTOR = acl.ConvertStringSecurityDescriptorToSecurityDescriptor(
            f"D:P(A;OICI;FA;;;{sid})(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)", 1)
        try:
            win32file.CreateDirectory(str(folder), attrs)
        except pywintypes.error as exc:
            if exc.winerror == 183:
                raise FileExistsError from exc
            raise OSError("无法创建私有密钥目录") from exc
    else:
        folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name in ("database", "deepseek", "qwen"):
        path = folder / name
        with path.open("x", encoding="ascii") as file:
            if name == "database":
                file.write(secrets.token_hex(32))
        # Only the owner can traverse the host directory. The non-root service
        # receives just these read-only bind mounts, not the parent directory.
        if os.name != "nt":
            path.chmod(0o444)
    print("已创建独立测试密钥目录。请随数据库保管 database 文件，模型默认离线。")


def docker(*args):
    # Never select a remote context from the caller's current Docker configuration.
    host = "npipe:////./pipe/docker_engine" if os.name == "nt" else "unix:///var/run/docker.sock"
    env = dict(os.environ)
    env.pop("DOCKER_CONTEXT", None)
    env.pop("DOCKER_HOST", None)
    return subprocess.run(["docker", "--host", host, "compose", "-f", str(ROOT / "compose.yaml"), *args],
                          cwd=ROOT, env=env, capture_output=True, text=True, check=True, timeout=50).stdout


def health():
    raw = docker("ps", "--all", "--format", "json").strip()
    rows = json.loads(raw) if raw.startswith("[") else [json.loads(line) for line in raw.splitlines()]
    return {row["Service"]: (row.get("Health") or "unknown") if row["State"] == "running"
            else row["State"] for row in rows}


def watch(recover):
    previous = None
    last_restart = {}
    while True:
        try:
            state = health()
            if previous != state:
                for name in SERVICES:
                    status = state.get(name, "missing")
                    if previous is None or previous.get(name) != status:
                        print(time.strftime("%Y-%m-%d %H:%M:%S"), name, status,
                              file=sys.stdout if status == "healthy" else sys.stderr, flush=True)
                previous = state
            if recover:
                # Compose already requires three failed checks. Recover the first
                # failing dependency only, never a manually stopped service.
                for name in SERVICES:
                    if state.get(name) == "healthy":
                        continue
                    if state.get(name) == "unhealthy" and time.monotonic() >= last_restart.get(name, 0):
                        last_restart[name] = time.monotonic() + 300
                        print("健康检查持续失败，正在重启", name, file=sys.stderr, flush=True)
                        docker("restart", "--no-deps", name)
                    break
        except (OSError, subprocess.SubprocessError, ValueError, KeyError):
            print("无法读取本机容器状态，请检查 Docker 和密钥目录配置。", file=sys.stderr, flush=True)
        time.sleep(15)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["init", "status", "watch"])
    parser.add_argument("--recover", action="store_true", help="仅恢复连续健康检查失败的运行中容器")
    args = parser.parse_args()
    if not os.environ.get("ASSOCIATION_SECRET_DIR"):
        parser.error("请先设置 ASSOCIATION_SECRET_DIR。")
    directory = Path(os.environ["ASSOCIATION_SECRET_DIR"]).resolve()
    os.environ["ASSOCIATION_SECRET_DIR"] = str(directory)
    try:
        if args.action == "init":
            initialize(directory)
        elif args.action == "status":
            states = health()
            print(states)
            sys.exit(0 if all(states.get(name) == "healthy" for name in SERVICES) else 1)
        else:
            watch(args.recover)
    except FileExistsError:
        parser.error("目录已存在，未覆盖任何密钥。")
    except (OSError, subprocess.SubprocessError, ValueError):
        parser.error("请检查本机 Docker、密钥目录和文件权限。")
