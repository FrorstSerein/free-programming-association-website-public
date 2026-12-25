"""Run the installed hooks on synthetic files in disposable Git repositories."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import privacy


class PrivacyChecks(unittest.TestCase):
    def setUp(self):
        sandbox = TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.folder = Path(sandbox.name)
        self.work = self.folder / "work"
        self.work.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0")
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "tester@example.test")
        self.git("config", "core.hooksPath", ".githooks")
        shutil.copytree(ROOT / ".githooks", self.work / ".githooks")
        (self.work / "tools").mkdir()
        shutil.copyfile(ROOT / "tools/privacy.py", self.work / "tools/privacy.py")
        self.stage("sample.txt", "example")

    def git(self, *args, rejected=False, notice=b"Privacy check stopped Git"):
        result = subprocess.run(["git", *args], cwd=self.work, env=self.env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if rejected:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(notice, result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result.stderr.decode("utf8", "replace"))
        return result.stdout + result.stderr

    def stage(self, name, value):
        file = self.work / name
        file.parent.mkdir(exist_ok=True, parents=True)
        file.write_text(value, encoding="utf8")
        self.git("add", "--", name)

    def test_index_not_worktree_and_no_secret_in_output(self):
        sample = "ghp" + "_" + "A" * 36
        self.stage("sample.txt", sample)
        (self.work / "sample.txt").write_text("safe")
        self.assertNotIn(sample.encode(), self.git("commit", "-qm", "check", rejected=True))
        self.git("add", "sample.txt")
        (self.work / "sample.txt").write_text(sample)
        self.git("commit", "-qm", "staged safe copy")

    def test_sensitive_paths_message_and_identity(self):
        self.stage("data/preview.sqlite3", "test")
        self.git("commit", "-qm", "test", rejected=True)
        self.git("rm", "-q", "--cached", "data/preview.sqlite3")
        self.git("commit", "-qm", "example contact " + "139" + "01234567", rejected=True)
        self.git("config", "user.email", "person@" + "private.invalid")
        self.git("commit", "-qm", "test", rejected=True)

    def test_major_version_needs_chinese_notes(self):
        for prefix in ("【重大优化】", "【重大重构】", "【重大更新】", "【重大安全重构】"):
            with self.subTest(prefix=prefix):
                self.git("commit", "-qm", prefix + "Search", rejected=True, notice="标题".encode())
                self.git("commit", "-qm", prefix + "改进搜索\n\n改动 分页\n影响 搜索页\n# 验证 通过",
                         rejected=True, notice="验证".encode())
        for missing in ("改动", "影响", "验证"):
            body = "\n".join(s + (" TBD" if s == missing else " 中文说明") for s in ("改动", "影响", "验证"))
            with self.subTest(missing=missing), self.assertRaisesRegex(SystemExit, missing):
                privacy.check_message("【重大更新】改进搜索\n\n" + body)

    def test_tag_keeps_chinese_message_and_hourly_numbering(self):
        self.env["GIT_COMMITTER_DATE"] = "2026-12-20T08:10:00+00:00"
        note = "【重大重构】拆分搜索模块\n\n改动 提取分页逻辑\n影响 搜索页\n验证 分页测试通过"
        self.git("commit", "-qm", note)
        tag = "2026122016"
        obj = self.git("rev-parse", "refs/tags/" + tag)
        self.git("hook", "run", "post-commit")
        self.assertEqual(self.git("rev-parse", "refs/tags/" + tag), obj)
        contents = self.git("tag", "--list", "--format=%(contents)", tag).decode().strip()
        self.assertEqual(contents, tag + " · " + note)
        self.git("commit", "--allow-empty", "-qm", "补充文档")
        self.assertEqual(self.git("tag", "--points-at", "HEAD").decode().strip(), tag + "-02")
        self.assertEqual(self.git("rev-parse", "refs/tags/" + tag), obj)

    def test_refuse_unreviewed_image_and_private_history(self):
        self.stage("assets/picture.png", "unreviewed")
        self.git("commit", "-qm", "test", rejected=True)
        self.git("rm", "-q", "--cached", "assets/picture.png")
        self.git("commit", "-qm", "private history")
        remote = (self.folder / "fixture-public.git").as_posix()
        self.git("init", "--bare", "-q", remote)
        self.git("remote", "add", "origin", remote)
        self.git("config", "association.audience", "public")
        self.git("commit", "--allow-empty", "-qm", "missing export", rejected=True)
        self.stage(privacy.MARKER, privacy.fingerprint({"sample.txt": b"example"}) + "\n")
        self.git("commit", "-qm", "clean tip")
        self.git("push", "origin", "main", rejected=True)
        self.assertEqual(self.git("ls-remote", "origin"), b"")

    def test_protected_refs(self):
        zero, oid = "0" * 40, "a" * 40
        for public, ref, new, old in ((False, "refs/heads/main", oid, zero),
                                      (True, "refs/heads/feature", oid, zero),
                                      (False, "refs/heads/feature", zero, oid),
                                      (True, "refs/tags/fixture", oid, oid)):
            with self.assertRaises(ValueError):
                privacy.protect_ref(public, ref, new, old)
        # Exercise the hook in Git's own working directory and environment.
        remote = (self.folder / "fixture.git").as_posix()
        self.git("init", "--bare", "-q", remote)
        self.git("remote", "add", "origin", remote)
        self.git("commit", "-qm", "第一次")
        self.git("push", "origin", "HEAD:refs/heads/feature")
        self.git("commit", "--allow-empty", "-qm", "第二次")
        self.git("push", "origin", "HEAD:refs/heads/feature")
        self.git("push", "origin", "+HEAD~1:refs/heads/feature", rejected=True)
        self.git("push", "origin", ":refs/heads/feature", rejected=True)
        self.git("push", "origin", "HEAD:refs/heads/main", rejected=True)
        self.assertTrue(self.git("ls-remote", "origin", "refs/heads/feature").startswith(
            self.git("rev-parse", "HEAD").splitlines()[0]))

    def test_bound_private_main(self):
        self.git("commit", "-qm", "旧主线")
        remote = (self.folder / "primary.git").as_posix()
        self.git("clone", "--bare", "-q", ".", remote)
        self.git("remote", "add", "origin", remote)
        self.git("commit", "--allow-empty", "-qm", "新主线")
        self.git("config", "association.audience", "private")
        self.git("push", "origin", "main", rejected=True)
        self.git("config", "association.pushUrl", remote)
        self.git("branch", "feature")
        self.git("push", "origin", "feature:main", rejected=True)
        self.git("push", "origin", "main")
        self.git("branch", "older", "main~1")
        self.git("switch", "-q", "feature")
        self.git("branch", "-f", "main", "older")
        self.git("push", "origin", "+main:main", rejected=True)
        self.assertTrue(self.git("ls-remote", "origin", "refs/heads/main").startswith(
            self.git("rev-parse", "feature").splitlines()[0]))

    def test_sensitive_patterns(self):
        for value in ("sk-" + "x" * 29, "Bearer " + "z" * 35, "-----BEGIN " + "PRIVATE KEY-----",
                      "student@" + "school.invalid", "1" + "3" * 10, "学号" + "：" + "2" * 10,
                      "SMTP_PASSWORD=" + repr("never-real"), "https://user" + ":pass@example.test/"):
            with self.subTest(kind=value[:3]):
                self.assertTrue(list(privacy.findings(value)))
        self.assertFalse(list(privacy.findings("fake@example.test")))
        self.assertFalse(list(privacy.findings("user@users.noreply.github.com")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
