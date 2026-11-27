"""Locate an agent's own session logs (Claude transcripts, Codex rollouts) and read Codex token totals.

Claude Code: terminal foreground pid -> ~/.claude/sessions/<pid>.json (sessionId) -> ~/.claude/projects/*/<sessionId>.jsonl.
Codex: the thread id must be visible in the terminal title (tui.terminal_title with "session-id"); the rollout file is
found by that id. token_count events carry cumulative totals; a counter that goes backwards (resumed in a new
process) starts a new segment that is added, not double counted.
"""
from __future__ import annotations

import datetime
import glob
import json
import os
import re
import sqlite3
from pathlib import Path

CODEX_PREFIX = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{5}"
CODEX_TITLE = re.compile(r"(?:^| )(" + CODEX_PREFIX + r")(?:[0-9a-f]{7}|\.\.\.)$")
CODEX_SESSION = re.compile(CODEX_PREFIX + r"[0-9a-f]{7}")


# Claude Code

def claude_session_for_pid(pid: int, config_dir: Path | None = None) -> dict | None:
    config_dir = config_dir or Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    try:
        data = json.loads((config_dir / "sessions" / f"{int(pid)}.json").read_text())
    except (OSError, ValueError):
        return None
    return data if data.get("pid") == int(pid) and data.get("sessionId") else None


def claude_transcript(session_id: str, config_dir: Path | None = None) -> Path | None:
    config_dir = config_dir or Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    if not re.fullmatch(r"[0-9a-f-]{36}", session_id):
        return None
    matches = glob.glob(str(config_dir / "projects" / "*" / f"{session_id}.jsonl"))
    return Path(max(matches, key=os.path.getmtime)) if matches else None


# Codex

def codex_home() -> Path:
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")



def codex_rollout(prefix: str):
    home = codex_home()
    candidates = set()
    try:
        with sqlite3.connect((home / "state_5.sqlite").resolve().as_uri() + "?mode=ro", uri=True, timeout=0.3) as db:
            rows = db.execute("SELECT id, rollout_path FROM threads WHERE id >= ? AND id < ? LIMIT 3",
                              (prefix, prefix + "g")).fetchall()
        if len(rows) > 1:
            raise ValueError("several Codex threads match the id in the title")
        candidates.update(Path(p) for _, p in rows if p)
    except sqlite3.Error:
        pass
    ms = int(prefix.replace("-", "")[:12], 16)  # UUIDv7 creation time
    day = datetime.datetime.fromtimestamp(ms / 1000).date()
    for offset in (-1, 0, 1):
        folder = (day + datetime.timedelta(days=offset)).strftime("%Y/%m/%d")
        candidates.update((home / "sessions" / folder).glob(f"rollout-*-{prefix}*.jsonl"))
    valid = {}
    for candidate in candidates:
        try:
            path = candidate.resolve()
            with path.open("rb") as handle:
                meta = json.loads(handle.readline(1 << 20))
        except (OSError, ValueError):
            continue
        sid = ((meta or {}).get("payload") or {}).get("id", "")
        if meta.get("type") == "session_meta" and CODEX_SESSION.fullmatch(sid or "") and sid.startswith(prefix):
            valid[path] = sid
    if len(valid) > 1:
        raise ValueError("several rollouts match the id in the title")
    return valid.popitem() if valid else None


def _codex_accumulate(lines, acc):
    for raw in lines:
        if b'"token_count"' not in raw and b'"turn_context"' not in raw:
            continue
        try:
            record = json.loads(raw)
        except ValueError:
            continue
        payload = record.get("payload") or {}
        if record.get("type") == "turn_context":
            acc["model"] = payload.get("model") or acc.get("model")
            acc["effort"] = payload.get("effort") or ((payload.get("collaboration_mode") or {}).get("settings") or {}).get("reasoning_effort") or acc.get("effort")
            continue
        if record.get("type") != "event_msg" or payload.get("type") != "token_count":
            continue
        info = payload.get("info") or {}
        total = info.get("total_token_usage") or {}
        if not total:
            continue
        current = int(total.get("total_tokens") or 0)
        if current < acc.get("seg_total", 0):  # counter restarted: keep the finished segment
            for key in ("input", "cached", "output", "reasoning", "total"):
                acc[f"base_{key}"] = acc.get(f"base_{key}", 0) + acc.get(f"seg_{key}", 0)
        acc["seg_total"] = current
        acc["seg_input"] = int(total.get("input_tokens") or 0)
        acc["seg_cached"] = int(total.get("cached_input_tokens") or 0)
        acc["seg_output"] = int(total.get("output_tokens") or 0)
        acc["seg_reasoning"] = int(total.get("reasoning_output_tokens") or 0)
        last = info.get("last_token_usage") or {}
        acc["context"] = int(last.get("total_tokens") or 0) if last else acc.get("context")
        acc["window"] = info.get("model_context_window") or acc.get("window")
