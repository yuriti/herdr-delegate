"""Use temporary local repositories, a private registry and fake Herdr."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

BIN = Path(__file__).resolve().parents[1] / 'bin'


class Cleanup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.repo = self.base / "repo"
        self.repo.mkdir()
        self.profile = self.base / "profile"
        self.profile.mkdir()
        (self.profile / "codex-only").touch()
        self.env = dict(HOME=str(self.base), PATH=str(self.base) + ":" + os.environ["PATH"],
                        HC_DELEGATE_HOME=str(self.profile), HC_TERMINAL_ID="t1", CI_WATCH_HOME=str(self.base))
        self.hc = self.base / "hc"
        self.hc.write_text("""#!/bin/sh
case "$1" in
get) echo '{"address":"t1","state":"live"}';;
ls) echo '{"terminals":[]}';;
run) echo '{"address":"t2"}';;
esac
""")
        self.hc.chmod(0o755)
        self.git("init", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.org")
        self.git("commit", "--allow-empty", "-m", "base")
        self.git("remote", "add", "origin", "https://git.example.org/team/repo.git")
        self.cli("sol", "work", "do something")
        self.path = self.repo / ".claude/worktrees/t1-work"
        self.branch = "delegate/t1-work"
        self.git("commit", "--allow-empty", "-m", "change", cwd=self.path)
        self.sha = self.git("rev-parse", "HEAD", cwd=self.path)
        self.up = "refs/remotes/origin/" + self.branch
        self.git("update-ref", self.up, self.sha)
        self.git("branch", "--set-upstream-to=origin/" + self.branch, cwd=self.path)
        self.git("update-ref", "refs/remotes/origin/main", self.sha)

    def cli(self, *args):
        r = subprocess.run([sys.executable, "-B", str(BIN/"hc-delegate"), *args], env=self.env,
                           cwd=self.repo, text=True, capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def git(self, *args, cwd=None):
        return subprocess.check_output(["git", *args], env=self.env, cwd=cwd or self.repo,
                                       stderr=subprocess.PIPE, text=True).strip()

    def kept(self):
        r = self.cli("cleanup", "--apply")
        self.assertIn("keep ", r)
        self.assertTrue(self.path.exists())
        self.assertIn(self.branch, self.git("branch", "--list"))
        return r

    def test_preview_then_remove_once(self):
        self.assertIn("eligible", self.cli("cleanup"))
        self.assertTrue(self.path.exists())
        self.assertIn("removed:", self.cli("cleanup", "--apply"))
        self.assertFalse(self.path.exists())
        self.assertNotIn(self.branch, self.git("branch", "--list"))
        self.assertEqual(self.git("rev-parse", self.up), self.sha)
        self.assertIn("No managed", self.cli("cleanup", "--apply"))
        self.assertEqual(len((self.profile/"cleanup.jsonl").read_text().splitlines()), 1)

    def test_untracked_and_staged(self):
        (self.path/"draft").write_text("keep")
        self.kept()
        self.git("add", "draft", cwd=self.path)
        self.kept()

    def test_ignored_personal_files_and_dependencies(self):
        (self.repo/".git/info/exclude").write_text(".env\nnode_modules/\n")
        (self.path/".env").write_text("local")
        self.assertIn("ignored local", self.kept())
        (self.path/".env").unlink()
        (self.path/"node_modules").mkdir()
        (self.path/"node_modules/example").write_text("generated")
        self.assertIn("eligible", self.cli("cleanup"))

    def test_manual_managed_worktree(self):
        self.cli("worktree", "independent")
        path = self.repo/".claude/worktrees/independent"
        self.assertTrue(path.is_dir())
        self.assertEqual(self.git("branch", "--show-current", cwd=path), "delegate/independent")
        self.assertIn(str(path), self.cli("cleanup"))

    def test_unpushed(self):
        self.git("commit", "--allow-empty", "-m", "local", cwd=self.path)
        self.assertIn("unpushed", self.kept())

    def test_deleted_upstream(self):
        self.git("update-ref", "-d", self.up)
        self.kept()

    def test_active(self):
        self.hc.write_text("#!/bin/sh\necho '" + json.dumps({"terminals":[{"state":"live","cwd":str(self.path)}]}) + "'\n")
        self.assertIn("live", self.kept())

    def test_missing_herdr(self):
        self.hc.write_text("#!/bin/sh\nexit 1\n")
        self.kept()

    def test_installed(self):
        bin_dir = self.base/".local/bin"
        bin_dir.mkdir(parents=True)
        (bin_dir/"my-tool").symlink_to(self.path/"tool")
        self.assertIn("installed", self.kept())

    def test_changed_owner(self):
        marker = self.repo/".git/worktrees/t1-work/hc-delegate-owner"
        marker.write_text("someone-else")
        self.kept()

    def test_lock(self):
        self.git("worktree", "lock", str(self.path))
        self.kept()

    def test_wrong_branch(self):
        self.git("switch","-c","another",cwd=self.path)
        self.kept()

    def test_squash_requires_proof(self):
        self.git("update-ref", "refs/remotes/origin/main", "main")
        self.assertIn("merge not confirmed", self.kept())
        state = self.base/"state"
        state.mkdir()
        pr = dict(number=4, head_sha=self.sha, head_branch=self.branch, base_branch="integration", state="merged")
        record = dict(hostname="git.example.org", repo="team/repo", merged_at=int(time.time()), pr=pr)
        def save():
            (state/"ci-watch.json").write_text(json.dumps({"entries":{"test":record}}))
        for field in ("head_sha","head_branch","base_branch","state"):
            old = pr[field]
            pr[field] = "wrong"
            save()
            self.kept()
            pr[field] = old
        save()
        self.assertIn("removed:", self.cli("cleanup", "--apply"))
        self.assertFalse(self.path.exists())
