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
    print(json.dumps(next((k for k in state["kids"] if k["address"] == a[-1]), state["me"])))
elif a[0] in ("kill", "rm"):
    for k in state["kids"][:]:
        if k["address"] != a[-1]:
            continue
        if a[0] == "kill":
            k["state"] = "finished"
        elif not k.get("stuck"):
            state["kids"].remove(k)
    with open(os.environ["FAKE_HC_STATE"], "w") as f:
        json.dump(state, f)
elif a[0] == "ls":
    kids = state.get("kids", [])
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
        self.claude_json = t / "claude.json"

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args, me=None, kids=(), config=None):
        state = {"me": me or {"address": "t1", "labels": {}}, "kids": list(kids)}
        (Path(self.tmp.name) / "state.json").write_text(json.dumps(state))
        if config is not None:
            (self.home / "config.json").write_text(config if isinstance(config, str) else json.dumps(config))
        env = dict(os.environ, PATH=f"{self.tmp.name}/fakebin:{os.environ['PATH']}", HC_TERMINAL_ID="t1",
                   HC_DELEGATE_HOME=str(self.home), FAKE_HC_STATE=f"{self.tmp.name}/state.json", FAKE_HC_LOG=str(self.log),
                   HC_DELEGATE_CLAUDE_JSON=str(self.claude_json))
        env.pop("CODEX_THREAD_ID", None)
        env.pop("CODEX_SESSION_ID", None)
        env.update(getattr(self, "extra_env", {}))
        return subprocess.run([sys.executable, str(BIN / "hc-delegate"), *args], capture_output=True, text=True,
                              cwd=getattr(self, "cwd", None), env=env)

    def calls(self):
        return [json.loads(l) for l in self.log.read_text().splitlines()] if self.log.exists() else []


class Acceptance(Base):
    def helper(self, **changes):
        return dict({"address": "t9", "parent": "t1", "name": "t1-work", "state": "live",
                     "status": {"state": "done"}, "labels": {"delegate": "1"}}, **changes)

    def actions(self):
        return [c for c in self.calls() if c[0] in ("kill", "rm")]

    def test_accept_checks_removal_by_address_and_leaves_relay_to_exit(self):
        (self.home / "codex-only").touch()
        relay = self.helper(address="t10", parent="t9", name="t1-work-r")
        r = self.run_cli("accept", "t1-work", kids=[self.helper(), relay])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.actions(), [["kill", "--json", "t9"], ["rm", "--json", "t9"]])
        self.assertEqual(self.calls()[-1], ["ls", "--json", "--all"])

    def test_finished_only_needs_removal(self):
        r = self.run_cli("accept", "t1-work", kids=[self.helper(state="finished", status=None)])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.actions(), [["rm", "--json", "t9"]])

    def test_refuses_unrelated_or_busy_helpers(self):
        for kids in ([], [self.helper(parent="t2")], [self.helper(labels={})],
                     [self.helper(labels={"delegate": "1", "ask": "1"})],
                     [self.helper(status={"state": "working"})], [self.helper(status=None)],
                     [self.helper(), self.helper(address="t10", parent="t9", name="sub")]):
            with self.subTest(kids=kids):
                r = self.run_cli("accept", "t1-work", kids=kids)
                self.assertNotEqual(r.returncode, 0)
                self.assertEqual(self.actions(), [])

    def test_does_not_claim_success_when_rm_leaves_terminal(self):
        r = self.run_cli("accept", "t1-work", kids=[self.helper(stuck=True)])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("still present", r.stderr)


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

    def test_removed_option_cannot_launch_a_helper(self):
        for profile in ("default", "codex-only"):
            if profile == "codex-only":
                (self.home / profile).touch()
            self.assertNotIn("--ask", self.run_cli("--help").stdout)
            for args in (("q", "--ask", "why?"), ("sol", "q", "--ask", "why?"),
                         ("sol", "q", "--ask")):
                with self.subTest(profile=profile, args=args):
                    self.assertNotEqual(self.run_cli(*args).returncode, 0)
                    self.assertFalse(self.calls())

    def test_ls_empty(self):
        self.assertIn("no helpers", self.run_cli("ls").stdout)


class Limits(Base):
    def kid(self, n):
        return {"address": f"k{n}", "parent": "t1", "state": "live"}

    def test_depth_limit(self):
        r = self.run_cli("haiku", "x", "task", me={"address": "t1", "labels": {"depth": "3"}})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("depth limit", r.stderr)

    def test_live_limit(self):
        r = self.run_cli("haiku", "x", "task", kids=[self.kid(i) for i in range(3)])
        self.assertIn("3 live helpers", r.stderr)

    def test_below_live_limit(self):
        self.assertEqual(self.run_cli("haiku", "x", "task", kids=[self.kid(i) for i in range(2)]).returncode, 0)

    def test_one_live_helper_list(self):
        result = self.run_cli("ls", kids=[self.kid(1), self.kid(2)])
        self.assertIn("k1", result.stdout)
        self.assertIn("k2", result.stdout)
        self.assertEqual([c for c in self.calls() if c[0] == "ls"],
                         [["ls", "--json", "--label", "delegate=1"]])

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


class Revive(Base):
    def journal(self, *recs):
        (self.home / "costs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs))

    def rec(self, **kw):
        base = {"ts": "2026-01-01T10:00:00", "name": "t1-work", "parent": "t1", "model": "claude-haiku-5-5", "effort": "low",
                "depth": "1", "cwd": self.tmp.name, "task": "do work", "session": {"kind": "claude", "session": "sess-old"},
                "ended": "finished"}
        base.update(kw)
        return base

    def runs(self):
        return [c for c in self.calls() if c[0] == "run"]

    def test_picks_latest_entry_full_and_short_name(self):
        self.journal(self.rec(session={"kind": "claude", "session": "sess-old"}),
                     self.rec(name="t1-other", session={"kind": "claude", "session": "sess-other"}),
                     self.rec(ts="2026-01-02", session={"kind": "claude", "session": "sess-new"}))
        for name in ("work", "t1-work"):
            self.log.unlink(missing_ok=True)
            r = self.run_cli("revive", name)
            self.assertEqual(r.returncode, 0, r.stderr)
            argv = self.runs()[0]
            self.assertEqual(argv[argv.index("--") + 1:][:3], ["claude", "--resume", "sess-new"])

    def test_claude_argv_labels_cwd(self):
        self.journal(self.rec())
        self.assertEqual(self.run_cli("revive", "work").returncode, 0)
        run = self.runs()[0]
        self.assertEqual(run[run.index("--") + 1:], ["claude", "--resume", "sess-old", "--model", "claude-haiku-5-5",
                                                       "--effort", "low", "--permission-mode", "auto"])
        self.assertIn("t1-work", run)
        self.assertIn("model=claude-haiku-5-5", run)
        self.assertIn("depth=1", run)
        self.assertEqual(run[run.index("--cwd") + 1], self.tmp.name)
        relay = self.runs()[1]
        self.assertIn("hc-relay", " ".join(relay))
        self.assertIn("t1-work", relay)
        self.assertIn("do work", relay)

    def test_codex_argv(self):
        self.journal(self.rec(model="gpt-6.1-terra", session={"kind": "codex", "prefix": "019abc"}))
        self.assertEqual(self.run_cli("revive", "work").returncode, 0)
        run = self.runs()[0]
        tail = run[run.index("--") + 1:]
        self.assertEqual(tail[:3], ["codex", "resume", "019abc"])
        self.assertIn("gpt-6.1-terra", tail)

    def test_refuses_live(self):
        self.journal(self.rec())
        r = self.run_cli("revive", "work", kids=[{"address": "k1", "parent": "t1", "state": "live", "name": "t1-work"}])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("still live", r.stderr)
        self.assertEqual(self.runs(), [])

    def test_refuses_missing_folder(self):
        self.journal(self.rec(cwd=f"{self.tmp.name}/gone"))
        r = self.run_cli("revive", "work")
        self.assertIn("folder", r.stderr)
        self.assertIn("gone", r.stderr)
        self.assertEqual(self.runs(), [])

    def test_unknown_name_and_no_session(self):
        self.journal(self.rec(session=None))
        self.assertIn("no journal entry", self.run_cli("revive", "work").stderr)
        self.assertIn("no journal entry", self.run_cli("revive", "nope").stderr)

    def test_respects_max_live(self):
        self.journal(self.rec())
        kids = [{"address": f"k{i}", "parent": "t1", "state": "live", "name": f"x{i}"} for i in range(3)]
        self.assertIn("3 live helpers", self.run_cli("revive", "work", kids=kids).stderr)

    def test_parent_option_and_session_pick(self):
        self.journal(self.rec(session={"kind": "claude", "session": "sess-a"}),
                     self.rec(ts="2026-01-02", session={"kind": "claude", "session": "sess-b"}))
        r = self.run_cli("revive", "work", "--parent", "t77", "--session", "sess-a")
        self.assertEqual(r.returncode, 0, r.stderr)
        run = self.runs()[0]
        self.assertEqual(run[run.index("--parent") + 1], "t77")
        self.assertIn("sess-a", run)
        self.assertEqual(self.runs()[1][self.runs()[1].index("t77") - 0], "t77")  # relay reports to the new parent

    def test_parent_session_recorded_by_relay_args(self):
        self.journal(self.rec())
        me = {"address": "t1", "labels": {"session": "claude:parent-sess"}}
        self.assertEqual(self.run_cli("revive", "work", me=me).returncode, 0)
        relay = self.runs()[1]
        self.assertEqual(relay[relay.index("--parent-session") + 1], "claude:parent-sess")

    def test_start_passes_parent_session(self):
        me = {"address": "t1", "labels": {"session": "codex:abc123"}}
        self.assertEqual(self.run_cli("haiku", "x", "task", me=me).returncode, 0)
        relay = self.runs()[1]
        self.assertEqual(relay[relay.index("--parent-session") + 1], "codex:abc123")

    def test_ls_dead(self):
        self.journal(self.rec(), self.rec(name="t1-crash", event="started", ended=None),
                     self.rec(name="t1-alive"), self.rec(name="t9-foreign", parent="t9"),
                     self.rec(name="t1-resumed", parent="tOLD", parent_session="claude:parent-sess", ended="lost"))
        me = {"address": "t1", "labels": {"session": "claude:parent-sess"}}
        r = self.run_cli("ls", "--dead", me=me, kids=[{"address": "k", "parent": "t1", "state": "live", "name": "t1-alive"}])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("hc-delegate revive t1-work", r.stdout)
        self.assertIn("hc-delegate revive t1-crash", r.stdout)
        self.assertIn("hc-delegate revive t1-resumed", r.stdout)
        self.assertNotIn("t1-alive", r.stdout)
        self.assertNotIn("t9-foreign", r.stdout)
        self.assertIn("died", r.stdout)


class Trust(Base):
    """A Claude helper in a new folder under a trusted parent must not stop at the folder-trust prompt."""

    def projects(self):
        return json.loads(self.claude_json.read_text())["projects"]

    def start_in(self, cwd):
        env = dict(os.environ, PATH=f"{self.tmp.name}/fakebin:{os.environ['PATH']}", HC_TERMINAL_ID="t1",
                   HC_DELEGATE_HOME=str(self.home), FAKE_HC_STATE=f"{self.tmp.name}/state.json",
                   FAKE_HC_LOG=str(self.log), HC_DELEGATE_CLAUDE_JSON=str(self.claude_json))
        (Path(self.tmp.name) / "state.json").write_text(json.dumps({"me": {"address": "t1", "labels": {}}, "kids": []}))
        return subprocess.run([sys.executable, str(BIN / "hc-delegate"), "haiku", "x", "do it"],
                              capture_output=True, text=True, env=env, cwd=cwd)

    def setUp(self):
        super().setUp()
        self.parent = Path(os.path.realpath(self.tmp.name)) / "sites"
        self.child = self.parent / "newproj"
        self.child.mkdir(parents=True)

    def test_inherits_from_trusted_parent(self):
        self.claude_json.write_text(json.dumps({"other": 1, "projects": {str(self.parent): {"hasTrustDialogAccepted": True}}}))
        r = self.start_in(self.child)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIs(self.projects()[str(self.child)]["hasTrustDialogAccepted"], True)
        self.assertEqual(json.loads(self.claude_json.read_text())["other"], 1)

    def test_no_trusted_parent_leaves_file(self):
        before = json.dumps({"projects": {str(self.parent): {"hasTrustDialogAccepted": False}}})
        self.claude_json.write_text(before)
        self.assertEqual(self.start_in(self.child).returncode, 0)
        self.assertEqual(self.claude_json.read_text(), before)

    def test_explicit_distrust_kept(self):
        self.claude_json.write_text(json.dumps({"projects": {
            str(self.parent): {"hasTrustDialogAccepted": True}, str(self.child): {"hasTrustDialogAccepted": False}}}))
        self.start_in(self.child)
        self.assertIs(self.projects()[str(self.child)]["hasTrustDialogAccepted"], False)

    def test_missing_config_is_fine(self):
        self.assertEqual(self.start_in(self.child).returncode, 0)
        self.assertFalse(self.claude_json.exists())


class CodexOnly(Base):
    sid = "019abcde-1111-2222-3333-444444444444"

    def setUp(self):
        super().setUp()
        (self.home / "codex-only").touch()
        self.cwd = self.home

    def runs(self):
        return [c for c in self.calls() if c[0] == "run"]

    def test_denies_other_runner_even_with_damaged_config(self):
        for config in ("{", {"models":{"sol":{"runner":"claude","model":"test","rank":1}}}):
            r = self.run_cli("sol" if isinstance(config, dict) else "haiku", "x", "test", config=config)
            self.assertNotEqual(r.returncode, 0)
        self.assertFalse(self.calls())

    def test_read_only_review(self):
        r = self.run_cli("sol", "y", "review", "--read-only")
        self.assertEqual(r.returncode, 0, r.stderr)
        start, relay = self.runs()
        self.assertEqual(start[start.index("--")+1], "codex")
        self.assertIn("gpt-6.2-sol", start)
        self.assertIn("read-only", start)
        self.assertNotIn("Claude", start[-1])
        self.assertIn("read_only=1", start)
        self.assertIn("DONE y", start[-1])
        self.assertNotIn("--ask", relay)
        self.assertFalse((self.home / ".claude").exists())

    def test_legacy_user_session_is_not_a_work_helper(self):
        record = {"name": "t1-old", "parent": "t1", "cwd": str(self.cwd), "ask": True,
                  "model": "gpt-6.2-sol", "session": {"kind": "codex", "session": self.sid}}
        (self.home / "costs.jsonl").write_text(json.dumps(record))
        self.assertIn("no dead helpers", self.run_cli("ls", "--dead").stdout)
        self.assertIn("no journal entry", self.run_cli("revive", "old").stderr)
        self.assertFalse(self.runs())

    def test_no_write_without_repo(self):
        self.assertNotEqual(self.run_cli("terra","test","write").returncode, 0)
        self.assertFalse(self.runs())

    def test_isolation_from_linked_checkout_and_collision(self):
        def git(*args):
            return subprocess.check_output(["git", "-C", self.cwd, *args], text=True, stderr=subprocess.PIPE).strip()
        git("init", "-b", "main")
        git("-c","user.name=Test","-c","user.email=test@example.org","commit","--allow-empty","-m","base")
        parent = self.home / ".claude/worktrees/parent"
        git("worktree","add","-b","parent",parent)
        self.cwd = parent
        git("-c","user.name=Test","-c","user.email=test@example.org","commit","--allow-empty","-m","parent")
        base = git("rev-parse","HEAD")
        (parent/"dirty").write_text("parent only")
        r = self.run_cli("terra","work","test")
        self.assertEqual(r.returncode, 0, r.stderr)
        start = self.runs()[0]
        self.cwd = Path(start[start.index("--cwd")+1])
        self.assertEqual(self.cwd.resolve(), (parent.parent/"t1-work").resolve())
        self.assertEqual(git("branch","--show-current"), "delegate/t1-work")
        self.assertEqual(git("rev-parse","HEAD"), base)
        self.assertFalse((self.cwd/"dirty").exists())
        self.assertEqual(start[start.index("--parent")+1], "t1")
        self.assertNotEqual(self.run_cli("terra","work","again").returncode, 0)
        self.assertEqual(len(self.runs()), 2)

    def test_revive_only_codex(self):
        record = {"name":"t1-run","parent":"t1","cwd":str(self.cwd),"model":"gpt-6.2-sol","read_only":True}
        for kind in ("claude", "codex"):
            record["session"] = {"kind":kind,"session":self.sid}
            (self.home/"costs.jsonl").write_text(json.dumps(record))
            r = self.run_cli("revive","run")
            if kind == "claude":
                self.assertIn("codex-only",r.stderr)
                self.assertFalse(self.runs())
            else:
                self.assertEqual(r.returncode,0,r.stderr)
                start=self.runs()[0]
                self.assertEqual(start[start.index("--")+1:][:3],["codex","resume",self.sid])
                self.assertIn("read-only",start)

    def test_daemon_terminal_mapping(self):
        self.extra_env = {"CODEX_THREAD_ID": self.sid}
        me = {"address":"t2","title":"project | " + self.sid[:29] + "..."}
        kids = [{"agent":"codex","address":"t2","state":"live"}]
        r = self.run_cli("sol","q","review","--read-only",me=me,kids=kids)
        self.assertEqual(r.returncode,0,r.stderr)
        start=self.runs()[0]
        self.assertEqual(start[start.index("--parent")+1],"t2")
        kids.append({"agent":"codex","address":"t3","state":"live"})
        r = self.run_cli("sol","q","review","--read-only",me=me,kids=kids)
        self.assertIn("uniquely",r.stderr)
        self.assertEqual(len(self.runs()),2)


    def test_refuse_non_codex_parent(self):
        r = self.run_cli("sol", "q", "review", "--read-only", me={"address":"t1","status":{"app":"claude-code"}})
        self.assertIn("codex-only",r.stderr)
        self.assertFalse(self.runs())

    def test_no_relay_after_start_is_reported(self):
        path = self.home.parent / "fakebin/hc"
        path.write_text(FAKE_HC.replace('elif a[0] == "run":', 'elif "--outlive-parent" in a: sys.exit(1)\nelif a[0] == "run":'))
        r = self.run_cli("sol", "q", "review", "--read-only")
        self.assertNotEqual(r.returncode,0)
        self.assertIn("running but relay failed", r.stderr)
