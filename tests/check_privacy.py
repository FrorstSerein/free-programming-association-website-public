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

    def git(self, *args, rejected=False):
        result = subprocess.run(["git", *args], cwd=self.work, env=self.env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if rejected:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b"Privacy check stopped Git", result.stderr)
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
