import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"bin"))
import delegate_mode


class Trust(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name).resolve()
        self.config = home/"config.toml"
        self.root = home/"repo.with spaces"
        self.root.mkdir()
        def git(*args):
            subprocess.run(["git","-C",str(self.root),*args],capture_output=True,check=True)
        git("init","-b","main")
        git("-c","user.name=Test","-c","user.email=test@example.org","commit","--allow-empty","-m","base")
        self.src = self.root/".claude/worktrees/source"
        self.dst = self.src.parent/"target"
        git("worktree","add","-b","source",str(self.src))
        git("worktree","add","-b","target",str(self.dst))
        for mock in (patch.dict(os.environ, CODEX_HOME=str(home)),patch.object(delegate_mode,"CODEX_ONLY",True)):
            mock.start()
            self.addCleanup(mock.stop)

    def args(self, src=None):
        return delegate_mode.trust_args({"cwd":str(src or self.src)},self.dst)

    def test_scoped_sibling(self):
        text = f'[projects."{self.src}"]\ntrust_level="trusted"\n'
        self.config.write_text(text)
        import tomllib
        flag, config = self.args()
        self.assertEqual(flag,"-c")
        self.assertEqual(tomllib.loads(config),{"projects":{str(self.dst):{"trust_level":"trusted"}}})
        self.assertEqual(self.config.read_text(),text)

    def test_deny_wins(self):
        for blocked in (self.dst,self.src,self.root/".claude"):
            self.config.write_text(f'[projects."{self.root}"]\ntrust_level="trusted"\n[projects."{blocked}"]\ntrust_level="untrusted"')
            self.assertEqual(self.args(),[])

    def test_missing_or_unrelated(self):
        self.assertEqual(self.args(),[])
        self.config.write_text(f'[projects."{self.root.parent}"]\ntrust_level="trusted"')
        self.assertEqual(self.args(self.root.parent),[])
        self.config.write_text("invalid [")
        self.assertEqual(self.args(),[])

    def test_trusted_root(self):
        self.config.write_text(f'[projects."{self.root}"]\ntrust_level="trusted"')
        self.assertTrue(self.args(self.root))
        self.assertEqual(delegate_mode.trust_args({"cwd":str(self.root)},self.root),[])
