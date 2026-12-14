"""Local opt-in independent of model overrides, including malformed config files."""
import json
import os
from pathlib import Path
import subprocess

from agent_usage import CODEX_TITLE

HOME = Path(os.environ.get("HC_DELEGATE_HOME") or Path.home() / ".config/herdr-delegate")
CODEX_ONLY = (HOME / "codex-only").exists()


def current_address():
    """The Codex daemon can inherit HC_TERMINAL_ID from an earlier terminal."""
    addr = os.getenv("HC_TERMINAL_ID")
    thread = os.getenv("CODEX_THREAD_ID") or os.getenv("CODEX_SESSION_ID")
    if not CODEX_ONLY or not thread or not addr:
        return addr
    result = subprocess.run(["hc", "ls", "--json"], capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("Cannot list Herdr terminals: " + result.stderr.strip())
    hits = []
    for t in json.loads(result.stdout)["terminals"]:
        if t.get("agent") != "codex" or t.get("state") != "live":
            continue
        r = subprocess.run(["hc", "get", t["address"], "--json"], capture_output=True, text=True)
        if r.returncode:
            continue
        match = CODEX_TITLE.search(json.loads(r.stdout).get("title") or "")
        if match and thread.lower().startswith(match[1].lower()):
            hits.append(t["address"])
    if len(hits) != 1:
        raise SystemExit("Cannot uniquely match this Codex thread to Herdr. Show session-id in the terminal title.")
    return hits[0]


def _checkout(folder):
    result = subprocess.run(
        ["git", "-C", str(folder), "rev-parse", "--path-format=absolute",
         "--show-toplevel", "--git-common-dir"], capture_output=True, text=True, timeout=5,
        env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")})
    paths = result.stdout.splitlines()
    if result.returncode or len(paths) != 2:
        return None
    return tuple(Path(p).resolve() for p in paths)


def trust_args(parent, folder):
    """Scope existing project trust to this Codex invocation only."""
    if not CODEX_ONLY:
        return []
    try:
        import tomllib
        config = Path(os.getenv("CODEX_HOME") or Path.home()/".codex") / "config.toml"
        with config.open("rb") as f:
            projects = tomllib.load(f).get("projects", {})
        dst = Path(folder).resolve()
        target = _checkout(dst)
        if not target or target[0] != dst:
            return []
        common = target[1]
        if common.name != ".git" or not (dst/".git").is_file():
            return []
        root = common.parent
        if dst.parent != root/".claude/worktrees":
            return []
        trust = {Path(key).resolve(): item.get("trust_level") for key, item in projects.items()
                 if Path(key).is_absolute() and isinstance(item, dict)}
        if dst in trust or any(trust.get(p) == "untrusted" for p in dst.parents):
            return []
        # Main checkout and sibling worktrees share the same Git common directory.
        source = (parent.get("foreground") or {}).get("cwd") or parent.get("cwd")
        if source:
            source = Path(source).resolve()
            if any(trust.get(p) == "untrusted" for p in (source, *source.parents)):
                return []
        if trust.get(root) != "trusted":
            if not source or trust.get(source) != "trusted" or source == Path.home():
                return []
            origin = _checkout(source)
            if not origin or origin[1] != common:
                return []
        # Inline TOML keeps dots in paths literal, unlike dotted CLI keys.
        key = json.dumps(str(dst), ensure_ascii=False)
        return ["-c", 'projects={' + key + '={trust_level="trusted"}}']
    except (ImportError, OSError, ValueError, RuntimeError, subprocess.TimeoutExpired, AttributeError):
        return []
