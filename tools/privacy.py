"""Inspect Git objects, never the unstaged versions of files. No matching values in logs."""
import hashlib
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys


MARKER = ".public-snapshot"
SENSITIVE_FILES = re.compile(
    r"(^|/)(?:\.env(?:\..*)?|\.preview-data|\.ssh|\.aws|node_modules|__pycache__|"
    r"credentials?(?:\..*)?|secrets?(?:\..*)?|\.npmrc|\.netrc|\.pypirc|\.git-credentials|id_rsa|id_ed25519)(?:/|$)"
    r"|\.(?:db|db3|sqlite3?|sql|dump)(?:-(?:shm|wal|journal))?$"
    r"|\.(?:dpapi|vault|recovery|encdb|pem|der|key|p12|pfx|jks|kdbx|har|log|bak|zip|gz|7z|rar|tar|csv|xlsx?|docx?|pdf|pyc)$", re.I,
)
RULES = {
    "private key": re.compile(r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----"),
    "access token": re.compile(
        r"(?<![a-zA-Z0-9])(?:gh[pousr]_[A-Za-z0-9_]{26,}|github_pat_[A-Za-z0-9_]{32,}|"
        r"sk-[a-zA-Z0-9_-]{16,}|(?:AKIA|ASIA)[A-Z0-9]{16}|LTAI[A-Za-z0-9]{16,}|"
        r"Bearer\s+[a-zA-Z0-9_./+=-]{20,}|eyJ[\w-]{8,}\.eyJ[\w-]{8,}\.[\w-]{8,})"
    ),
    "embedded credentials": re.compile(r"\b(?:https?|postgres(?:ql)?|mysql|redis|mongodb)://[^/\s<>]+:[^/@\s]+@", re.I),
    "secret assignment": re.compile(
        r"""(?ix)(?<![\w-])(?:\w+_)?(?:api[_-]?key|access[_-]?key(?:[_-]?secret)?|"""
        r"""password|passwd|secret|token|client[_-]?secret|auth[_-]?token)["']?\s*[:=]\s*"""
        r"""(?:["'][^"'\s]{8,}["']|[a-z0-9+/=_-]{16,}(?=\s*(?:$|[#;,])))""", re.M,
    ),
    "personal email": re.compile(
        r"(?<![\w.])[\w.+-]+@(?!(?:[\w.-]+\.)?(?:example\.(?:org|com|net|test)|[\w.-]+\.test|"
        r"users\.noreply\.github\.com)\b)[a-z0-9.-]+\.[a-z]{2,}", re.I | re.ASCII,
    ),
    "phone": re.compile(r"(?<![A-Za-z0-9])(?:\+?86[- ]?)?1[3-9]\d[- ]?\d{4}[- ]?\d{4}(?![A-Za-z0-9])"),
    "identity number": re.compile(r"(?<![A-Za-z0-9])\d{6}(?:19|20)\d{9}[\dXx](?![A-Za-z0-9])"),
    "personal identifier": re.compile(r"(?:学号|身份证号?|QQ号?|微信号)\s*[:：=]\s*[\w-]{5,}", re.I),
    "local path or temporary tunnel": re.compile(
        r"(?:[a-z]:[/\\]+(?:Users|AI|Codex)[/\\]+|/(?:home|Users)/[^/\s]+/|[\w-]+\.trycloudflare\.com)", re.I,
    ),
}
# Only non-working protocol fixtures in the offline tests may match this rule.
FIXTURES = {
    "tests/check_xiaoyou.py": {"test-deepseek", "test-qwen"},
}


def git(*args):
    return subprocess.check_output(["git", *args])


def findings(text, path=""):
    for label, pattern in RULES.items():
        for match in pattern.finditer(text):
            if label == "secret assignment" and any(
                match.group().endswith(quote + val + quote)
                for val in FIXTURES.get(path, ()) for quote in ('"', "'")
            ):
                continue
            yield label, text.count("\n", 0, match.start()) + 1
            break


def check_text(text, path=""):
    issues = list(findings(text, path))
    if issues:
        details = ", ".join(f"{label} (line {line})" for label, line in issues)
        raise ValueError(f"{path or 'Git metadata'} — {details}")


def check_message(message):
    check_text(message)
    lines = [s.strip() for s in message.splitlines() if s.strip() and not s.lstrip().startswith("#")]
    if not lines or not lines[0].startswith(("【重大优化】", "【重大重构】", "【重大更新】", "【重大安全重构】")):
        return
    if not re.search(r"[一-鿿]", lines[0].split("】", 1)[1]):
        raise SystemExit("重大版本的标题须用中文说明模块和改动。")
    for field in ("改动", "影响", "验证"):
        if not any(re.match(rf"^(?:[-*]\s*)?{field}[\s:：]+.*[一-鿿]", line) for line in lines[1:]):
            raise SystemExit(f"重大版本的正文缺少中文说明「{field}」，请参照 README 的提交示例。")


def fingerprint(contents):
    """Bind names and file bytes to a single independently exported snapshot."""
    result = hashlib.sha256()
    for path in sorted(contents):
        if path != MARKER:
            result.update(path.encode() + b"\0" + hashlib.sha256(contents[path]).digest())
    return result.hexdigest()


def read_tree(tree):
    paths = {}
    for record in git("ls-tree", "-rz", tree).split(b"\0")[:-1]:
        meta, raw = record.split(b"\t", 1)
        mode, kind, oid = meta.split()
        path = raw.decode("utf8")
        if kind != b"blob" or mode not in (b"100644", b"100755"):
            raise ValueError("Unreviewed link or submodule")
        if SENSITIVE_FILES.search(path) or next(findings(path), None):
            raise ValueError("Sensitive filename in staged tree. Inspect git diff --cached --name-only")
        paths[path] = oid
    result = {}
    with subprocess.Popen(["git", "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        for path, oid in paths.items():
            proc.stdin.write(oid + b"\n")
            proc.stdin.flush()
            obj, kind, size = proc.stdout.readline().split()
            if obj != oid or kind != b"blob":
                raise ValueError("Git object unavailable")
            result[path] = proc.stdout.read(int(size))
            if proc.stdout.read(1) != b"\n":
                raise ValueError("Incomplete Git object")
        proc.stdin.close()
    if proc.returncode:
        raise ValueError("Could not inspect the complete tree")
    return result


def check_tree(contents, public):
    if public:
        if contents.get(MARKER) != (fingerprint(contents) + "\n").encode():
            raise ValueError("Public files do not match the sanitized export. Regenerate before committing")
    elif MARKER in contents:
        raise ValueError("Public snapshot in the private workspace")
    for name, data in contents.items():
        if (name.startswith("assets/") and PurePosixPath(name).suffix in (".png", ".webp")) or name == "favicon.ico":
            continue
        if b"\0" in data:
            raise ValueError(f"Unreviewed binary file: {name}")
        check_text(data.decode("utf8"), name)


def check_private_media(contents):
    # A text scanner cannot review faces, certificates, or image metadata.
    changed = git("diff", "--cached", "--no-renames", "--diff-filter=AM", "--name-only", "-z")
    for name in changed.decode().split("\0")[:-1]:
        if name.startswith("assets/") or name == "favicon.ico":
            digest = hashlib.sha256(contents[name]).hexdigest()
            if setting("association.media" + digest) != "reviewed":
                raise ValueError(f"Review this image before staging: {name} (SHA-256 {digest})")


def setting(key):
    value = subprocess.run(["git", "config", "--local", "--get", key], stdout=subprocess.PIPE)
    if value.returncode not in (0, 1):
        raise ValueError("Cannot read repository privacy settings")
    return value.stdout.decode().strip()


def protect_ref(public, ref, oid, old, *, local_ref=None, bound_private=False):
    if not ref.startswith(("refs/heads/", "refs/tags/")):
        raise ValueError("仅允许推送分支和附注标签")
    if not oid.strip("0"):
        raise ValueError("禁止通过项目钩子删除分支或标签")
    if ref.startswith("refs/tags/"):
        if old.strip("0") or git("cat-file", "-t", oid).strip() != b"tag":
            raise ValueError("只允许新增附注标签，禁止覆盖历史编号")
        return
    if public and ref != "refs/heads/main":
        raise ValueError("公开演示只更新 main")
    if not public and ref == "refs/heads/main":
        if not bound_private or local_ref != ref or not old.strip("0"):
            raise ValueError("私有主线只允许从本地 main 更新已绑定仓库的现有 main")
    if old.strip("0") and subprocess.run(["git", "merge-base", "--is-ancestor", old, oid],
                                         stderr=subprocess.DEVNULL).returncode:
        raise ValueError("禁止非快进推送，请先同步远端历史")


def check_push(url):
    pinned = setting("association.pushUrl")
    destination = pinned or setting("remote.origin.url")
    if not destination or url != destination:
        raise ValueError("Push target differs from the approved repository")
    audience = setting("association.audience")
    public = audience == "public" or url.removesuffix(".git").endswith("-public")
    bound_private = audience == "private" and pinned == url
    seen = set()
    for line in sys.stdin:
        local_ref, oid, remote_ref, old = line.split()
        protect_ref(public, remote_ref, oid, old, local_ref=local_ref, bound_private=bound_private)
        check_text(remote_ref)
        if git("cat-file", "-t", oid).strip() == b"tag":
            check_text(git("cat-file", "tag", oid).decode("utf8"))
        tip = git("rev-parse", "--verify", oid + "^{commit}").decode().strip()
        # A public push must never bring across earlier, private commits, even through tags.
        revs = [tip] if public else [tip, "--not", "--remotes=origin"]
        for commit in [tip, *git("rev-list", *revs).decode().splitlines()]:
            if commit in seen:
                continue
            seen.add(commit)
            check_text(git("show", "-s", "--format=%an <%ae>%n%cn <%ce>%n%B", commit).decode("utf8"))
            check_tree(read_tree(commit), public)


def main():
    match sys.argv[1:]:
        case ["revision"]:
            tree = read_tree("HEAD")
            check_tree(tree, MARKER in tree)
            check_message(git("show", "-s", "--encoding=UTF-8", "--format=%B", "HEAD").decode("utf8"))
        case ["staged"]:
            for identity in ("GIT_AUTHOR_IDENT", "GIT_COMMITTER_IDENT"):
                check_text(git("var", identity).decode("utf8"))
            contents = read_tree(git("write-tree").decode().strip())
            public = setting("association.audience") == "public" or MARKER in contents
            check_tree(contents, public)
            if not public:
                check_private_media(contents)
        case ["message", path]:
            check_message(Path(path).read_text(encoding="utf8"))
        case ["push", url]:
            check_push(url)
        case _:
            raise ValueError("Use revision, staged, message <file> or push <url>")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        reason = str(error) if type(error) is ValueError else "Inspection failed"
        raise SystemExit(f"Privacy check stopped Git: {reason}. Remove sensitive data and retry.") from None
