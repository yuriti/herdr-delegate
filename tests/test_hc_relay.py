"""hc-relay journal: started line early, final line on exit, on kill, with parent_session and how it ended."""
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

BIN = Path(__file__).resolve().parent.parent / "bin"

FAKE_HC = r'''#!/usr/bin/env python3
import json, os, sys, time
a = sys.argv[1:]
if a[0] == "get":
    print(json.dumps({"address": "h1", "name": "t1-w", "state": "live", "cwd": "/x", "created_ms": 1,
                      "labels": {"session": "claude:sess-1", "model": "claude-haiku-5-5", "effort": "low", "depth": "1"},
                      "argv": ["claude", "task text\n---\nending"]}))
elif a[0] == "events":
    print(json.dumps({"params": {"type": "status", "data": {}}}), flush=True)
    if os.environ.get("FAKE_END"):
        print(json.dumps({"params": {"type": os.environ["FAKE_END"]}}), flush=True)
    else:
        time.sleep(30)
'''


class Relay(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        (t / "bin").mkdir()
        (t / "bin" / "hc").write_text(FAKE_HC)
        (t / "bin" / "hc").chmod(0o755)
        (t / "home").mkdir()
        self.env = dict(os.environ, PATH=f"{t}/bin:{os.environ['PATH']}", HC_DELEGATE_HOME=str(t / "home"))
        self.journal = t / "home" / "costs.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def spawn(self, **env):
        return subprocess.Popen([sys.executable, str(BIN / "hc-relay"), "h1", "t1", "t1-w", "--parent-session", "claude:p-sess"],
                                env=dict(self.env, **env), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def lines(self):
        return [json.loads(l) for l in self.journal.read_text().splitlines()]

    def test_finished_writes_started_then_final(self):
        self.assertEqual(self.spawn(FAKE_END="finished").wait(20), 0)
        started, final = self.lines()
        self.assertEqual(started["event"], "started")
        self.assertEqual(started["session"], {"kind": "claude", "session": "sess-1"})
        self.assertEqual(started["parent_session"], "claude:p-sess")
        self.assertNotIn("event", final)
        self.assertEqual(final["ended"], "finished")
        self.assertTrue(final["end_ts"])
        self.assertEqual(final["task"], "task text")
        self.assertEqual(final["session"], started["session"])
        for entry in (started, final):
            self.assertNotIn("ask", entry)

    def test_killed_relay_still_journals(self):
        p = self.spawn()
        for _ in range(100):
            if self.journal.exists() and self.journal.read_text().strip():
                break
            time.sleep(0.1)
        p.send_signal(signal.SIGTERM)
        p.wait(20)
        started, final = self.lines()
        self.assertEqual(started["event"], "started")
        self.assertEqual(final["ended"], "relay-terminated")
        self.assertEqual(final["parent_session"], "claude:p-sess")


if __name__ == "__main__":
    unittest.main()
