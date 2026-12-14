"""Token and cost accounting from the agents' own logs (Claude transcripts, Codex rollouts). No model calls.

Shared by hc-relay (journal) and hc-cost (reports). Data lives in $HC_DELEGATE_HOME (default ~/.config/herdr-delegate):
costs.jsonl (journal) and prices.json (USD per 1M tokens; null = unknown, tokens are still counted). On first use
prices.json is copied from prices.example.json.
"""
from __future__ import annotations

import glob
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from delegate_mode import CODEX_ONLY
import agent_usage as amu  # noqa: E402  (session lookup: Claude by pid, Codex by the id in the title)

ROOT = Path(os.path.dirname(os.path.realpath(__file__))).parent


def home():
    return Path(os.environ.get("HC_DELEGATE_HOME") or Path.home() / ".config/herdr-delegate")


HOME = home()
JOURNAL = HOME / "costs.jsonl"


def prices():
    path = home() / "prices.json"
    if not path.exists():
        example = ROOT / "prices.example.json"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(example, path)
        except OSError:
            path = example
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def hc_get(addr):
    r = subprocess.run(["hc", "get", "--json", addr], capture_output=True, text=True)
    return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else None


def identify(info):
    """{'kind': 'claude', 'session': id} / {'kind': 'codex', 'prefix': id} for a live agent terminal, else None."""
    labels = info.get("labels") or {}
    if labels.get("session"):
        kind, _, sid = labels["session"].partition(":")
        if CODEX_ONLY and kind != "codex":
            return None
        return {"kind": kind, "session" if kind == "claude" else "prefix": sid}
    fg = info.get("foreground") or {}
    app = (info.get("status") or {}).get("app") or ""
    name = os.path.basename((fg.get("argv") or [""])[0]) if fg.get("argv") else ""
    if app == "claude-code" or name == "claude":
        if CODEX_ONLY:
            return None
        s = amu.claude_session_for_pid(fg.get("pid") or info.get("pid") or 0)
        return {"kind": "claude", "session": s["sessionId"]} if s else None
    if app == "codex" or name == "codex":
        m = amu.CODEX_TITLE.search(info.get("title") or "")
        return {"kind": "codex", "prefix": m.group(1).lower()} if m else None
    return None


def claude_usage(session):
    path = amu.claude_transcript(session) if session else None
    if not path:
        return None
    files = [path] + sorted(Path(p) for p in glob.glob(str(path.with_suffix("") / "subagents" / "*.jsonl")))
    tot = {"kind": "claude", "model": None, "input": 0, "cache_write_5m": 0, "cache_write_1h": 0, "cache_read": 0,
           "output": 0, "requests": 0, "turns": 0, "peak_context": 0}
    by_model = {}
    for i, f in enumerate(files):
        seen = set()
        for raw in f.read_text(errors="replace").splitlines():
            try:
                r = json.loads(raw)
            except ValueError:
                continue
            msg = r.get("message") or {}
            if i == 0 and r.get("type") == "user" and not r.get("isMeta") and not r.get("isSidechain"):
                c = msg.get("content")
                if isinstance(c, str) or (isinstance(c, list) and any(isinstance(b, dict) and b.get("type") == "text" for b in c)):
                    tot["turns"] += 1
            if r.get("type") != "assistant" or msg.get("model") == "<synthetic>":
                continue
            u = msg.get("usage") or {}
            mid = msg.get("id") or r.get("requestId")
            if not u or mid in seen:
                continue
            seen.add(mid)
            cc = u.get("cache_creation") or {}
            w1h, w5m = int(cc.get("ephemeral_1h_input_tokens") or 0), int(cc.get("ephemeral_5m_input_tokens") or 0)
            if not (w1h or w5m):
                w5m = int(u.get("cache_creation_input_tokens") or 0)
            vals = {"input": int(u.get("input_tokens") or 0), "cache_write_5m": w5m, "cache_write_1h": w1h,
                    "cache_read": int(u.get("cache_read_input_tokens") or 0), "output": int(u.get("output_tokens") or 0)}
            row = by_model.setdefault(msg.get("model"), dict.fromkeys(vals, 0))
            for k, v in vals.items():
                row[k] += v
                tot[k] += v
            tot["requests"] += 1
            if i == 0:
                tot["model"] = msg.get("model")
                tot["peak_context"] = max(tot["peak_context"], vals["input"] + w5m + w1h + vals["cache_read"])
    p, cost = prices(), 0.0
    for model, row in by_model.items():
        if not p.get(model):
            cost = None
            break
        cost += sum(row[k] * p[model][k] for k in row) / 1e6
    tot["cost_usd"] = None if cost is None else round(cost, 4)
    tot["total"] = sum(tot[k] for k in ("input", "cache_write_5m", "cache_write_1h", "cache_read", "output"))
    tot["uncached"] = tot["total"] - tot["cache_read"]
    return tot


def codex_usage(prefix):
    found = amu.codex_rollout(prefix) if prefix else None
    if not found:
        return None
    lines = Path(found[0]).read_bytes().splitlines()
    acc = {}
    amu._codex_accumulate(lines, acc)
    get = lambda k: acc.get(f"base_{k}", 0) + acc.get(f"seg_{k}", 0)
    model = acc.get("model")
    out = {"kind": "codex", "model": model, "input": get("input") - get("cached"), "cache_read": get("cached"),
           "output": get("output"), "reasoning": get("reasoning"), "total": get("total"),
           "turns": sum(1 for l in lines if b'"task_started"' in l), "peak_context": acc.get("context")}
    p = prices().get(model)
    out["cost_usd"] = round((out["input"] * p["input"] + out["cache_read"] * p["cache_read"] + out["output"] * p["output"]) / 1e6, 4) if p else None
    out["uncached"] = out["input"] + out["output"]
    return out


def usage_of(ident):
    if not ident:
        return None
    return claude_usage(ident.get("session")) if ident["kind"] == "claude" else codex_usage(ident.get("prefix"))
