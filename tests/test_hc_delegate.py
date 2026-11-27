"""hc-delegate: argument parsing, limits and config, against a fake `hc` on PATH."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BIN = Path(__file__).resolve().parent.parent / "bin"

FAKE_HC = r'''#!/usr/bin/env python3
import json, os, sys
state = json.load(open(os.environ["FAKE_HC_STATE"]))
a = sys.argv[1:]
with open(os.environ["FAKE_HC_LOG"], "a") as f:
    f.write(json.dumps(a) + "\n")
if a[0] == "get":
    print(json.dumps(state["me"]))
elif a[0] == "ls":
    label = a[a.index("--label") + 1] if "--label" in a else ""
    kids = state.get("kids", [])
    if label == "ask=1":
        kids = [k for k in kids if k.get("ask")]
    print(json.dumps({"terminals": kids}))
elif a[0] == "run":
    print(json.dumps({"address": "t9"}))
'''


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        (t / "fakebin").mkdir()
        hc = t / "fakebin" / "hc"
        hc.write_text(FAKE_HC)
        hc.chmod(0o755)
        self.home = t / "home"
        self.home.mkdir()
        self.log = t / "calls.log"

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args, me=None, kids=(), config=None):
        state = {"me": me or {"address": "t1", "labels": {}}, "kids": list(kids)}
        (Path(self.tmp.name) / "state.json").write_text(json.dumps(state))
        if config is not None:
            (self.home / "config.json").write_text(config if isinstance(config, str) else json.dumps(config))
        env = dict(os.environ, PATH=f"{self.tmp.name}/fakebin:{os.environ['PATH']}", HC_TERMINAL_ID="t1",
                   HC_DELEGATE_HOME=str(self.home), FAKE_HC_STATE=f"{self.tmp.name}/state.json", FAKE_HC_LOG=str(self.log))
        return subprocess.run([sys.executable, str(BIN / "hc-delegate"), *args], capture_output=True, text=True, env=env)

    def calls(self):
        return [json.loads(l) for l in self.log.read_text().splitlines()] if self.log.exists() else []


class Parsing(Base):
    def test_help(self):
        r = self.run_cli("--help")
        self.assertEqual(r.returncode, 0)
        self.assertIn("hc-delegate", r.stdout)

    def test_wrong_arg_count(self):
        self.assertEqual(self.run_cli("sonnet", "x").returncode, 2)

    def test_unknown_model(self):
        r = self.run_cli("nope", "x", "task")
        self.assertEqual(r.returncode, 2)
        self.assertIn("unknown model", r.stderr)

    def test_bad_effort(self):
        r = self.run_cli("haiku", "x", "task", "--effort", "extreme")
        self.assertIn("effort must be", r.stderr)

    def test_effort_missing_value(self):
        self.assertIn("--effort needs a value", self.run_cli("haiku", "x", "task", "--effort").stderr)

    def test_bad_name(self):
        self.assertIn("name:", self.run_cli("haiku", "Bad Name", "task").stderr)

    def test_start_claude(self):
        r = self.run_cli("haiku", "doc", "do it", "--effort", "high")
        self.assertEqual(r.returncode, 0, r.stderr)
        run = [c for c in self.calls() if c[0] == "run"][0]
        self.assertIn("claude-haiku-5-5", run)
        self.assertIn("depth=1", run)
        self.assertIn("effort=high", run)
        self.assertIn("claude", run[run.index("--") + 1])

    def test_start_codex(self):
        r = self.run_cli("terra", "doc", "do it")
        self.assertEqual(r.returncode, 0, r.stderr)
        run = [c for c in self.calls() if c[0] == "run"][0]
        self.assertEqual(run[run.index("--") + 1], "codex")

    def test_ask_defaults_to_sonnet(self):
        r = self.run_cli("q1", "--ask", "why?")
        self.assertEqual(r.returncode, 0, r.stderr)
        run = [c for c in self.calls() if c[0] == "run"][0]
        self.assertIn("claude-sonnet-5-5", run)
        self.assertIn("ask=1", run)

    def test_ls_empty(self):
        self.assertIn("no helpers", self.run_cli("ls").stdout)


class Limits(Base):
    def kid(self, n, ask=False):
        return {"address": f"k{n}", "parent": "t1", "state": "live", "ask": ask}

    def test_depth_limit(self):
        r = self.run_cli("haiku", "x", "task", me={"address": "t1", "labels": {"depth": "3"}})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("depth limit", r.stderr)

    def test_live_limit(self):
        r = self.run_cli("haiku", "x", "task", kids=[self.kid(i) for i in range(3)])
        self.assertIn("3 live helpers", r.stderr)

    def test_below_live_limit(self):
        self.assertEqual(self.run_cli("haiku", "x", "task", kids=[self.kid(i) for i in range(2)]).returncode, 0)

    def test_ask_limit_separate(self):
        asks = [self.kid(i, ask=True) for i in range(3)]
        self.assertIn("question sessions", self.run_cli("q", "--ask", "why?", kids=asks).stderr)
        # question sessions don't count against live helpers
        self.assertEqual(self.run_cli("haiku", "x", "task", kids=asks).returncode, 0)

    def test_not_pricier_than_self(self):
        r = self.run_cli("opus", "x", "task", me={"address": "t1", "labels": {"model": "claude-sonnet-5-5"}})
        self.assertIn("pricier", r.stderr)

    def test_config_overrides_limits(self):
        r = self.run_cli("haiku", "x", "task", kids=[self.kid(0)], config={"limits": {"max_live": 1}})
        self.assertIn("1 live helpers", r.stderr)

    def test_config_overrides_models(self):
        cfg = {"models": {"mine": {"runner": "codex", "model": "m-1", "rank": 1}}}
        self.assertEqual(self.run_cli("mine", "x", "task", config=cfg).returncode, 0)
        self.assertIn("unknown model", self.run_cli("haiku", "x", "task", config=cfg).stderr)

    def test_bad_config_falls_back(self):
        r = self.run_cli("haiku", "x", "task", config="{not json")
        self.assertEqual(r.returncode, 0)
        self.assertIn("invalid JSON", r.stderr)


if __name__ == "__main__":
    unittest.main()
