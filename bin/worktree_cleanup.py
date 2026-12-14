"""Cleanup of checkouts created by this installation. No network or remote writes."""
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import time
from urllib.parse import urlsplit
from uuid import uuid4

from delegate_mode import HOME

REGISTRY = HOME / "worktrees"
MARK = "hc-delegate-owner"


class Keep(Exception):
    pass


def git(path, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_NO_LAZY_FETCH"] = "1"
    result = subprocess.run(["git", "-C", str(path), *args], env=env, text=True,
                            capture_output=True, timeout=60)
    if result.returncode:
        raise Keep(result.stderr.strip() or f"git {args[0]} failed")
    return result.stdout.strip()


def register(path, branch, base):
    path = Path(path).resolve()
    directory = Path(git(path, "rev-parse", "--absolute-git-dir"))
    token = uuid4().hex
    REGISTRY.mkdir(parents=True, exist_ok=True, mode=0o700)
    record = dict(path=str(path), branch=branch, base=base, created=int(time.time()), token=token)
    with (directory / MARK).open("x") as f:
        f.write(token)
    tmp = REGISTRY / (token + ".tmp")
    tmp.write_text(json.dumps(record))
    tmp.replace(REGISTRY / (token + ".json"))


def check_ownership(record):
    path = Path(record["path"])
    root = path.parents[2]
    branch = record["branch"]
    if (path != root / ".claude/worktrees" / path.name or path.resolve() != path
            or branch != "delegate/" + path.name or not (path / ".git").is_file()):
        raise Keep("unexpected checkout or branch")
    admin = Path(git(path, "rev-parse", "--absolute-git-dir")).resolve()
    if admin.parent != root / ".git/worktrees" or (admin / MARK).read_text() != record["token"]:
        raise Keep("worktree identity changed")
    if (admin / "locked").exists() or any((admin / name).exists() for name in (
            "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply", "sequencer", "index.lock")):
        raise Keep("locked or Git operation in progress")
    if git(path, "symbolic-ref", "HEAD") != "refs/heads/" + branch:
        raise Keep("branch changed")
    return path


def ensure_idle(path):
    if Path.cwd().resolve().is_relative_to(path):
        raise Keep("current directory")
    for folder in (Path.home()/".local/bin", Path.home()/".agents/skills", Path.home()/".config/herdr-app/mods"):
        if folder.is_dir() and any(p.is_symlink() and p.resolve().is_relative_to(path) for p in folder.iterdir()):
            raise Keep("installed command, skill or mod")
    result = subprocess.run(["hc", "ls", "--json"], capture_output=True, text=True, timeout=10)
    if result.returncode:
        raise Keep("cannot verify live Herdr terminals")
    for terminal in json.loads(result.stdout)["terminals"]:
        if terminal.get("state") == "live":
            cwd = terminal.get("cwd")
            if not cwd or Path(cwd).resolve().is_relative_to(path) or terminal.get("name") == path.name:
                raise Keep("live terminal or unknown working directory")


def merged(record, path, head, remote, targets):
    if not git(path, "rev-list", "--max-count=1", record["base"] + ".." + head):
        raise Keep("no new commits")
    # Works for regular merges and fast forwards, even if the CI entry has expired.
    for target in targets:
        ref = f"refs/remotes/{remote}/{target}"
        if git(path, "for-each-ref", "--format=%(refname)", "--contains", head, ref).splitlines().count(ref):
            return ref
    # Squash and rebase need the provider's actual source SHA, not a local fallback.
    state = Path(os.getenv("CI_WATCH_HOME") or os.getenv("AM_HOME") or "~/.config/ci-watch").expanduser()
    cache = state / "state/ci-watch.json"
    if cache.exists():
        url = git(path, "remote", "get-url", remote)
        origin = urlsplit(url if "://" in url else "ssh://" + url.replace(":", "/", 1))
        repo = origin.path.strip("/").removesuffix(".git")
        for entry in json.loads(cache.read_text())["entries"].values():
            pr = entry.get("pr") or {}
            if (pr.get("state") != "merged" or pr.get("head_sha") != head
                    or pr.get("head_branch") != record["branch"] or pr.get("base_branch") not in targets
                    or not pr.get("number") or entry.get("repo") != repo
                    or (entry.get("merged_at") or 0) < record["created"]):
                continue
            # Host aliases require the CI entry to identify this exact checkout.
            if (origin.hostname and origin.hostname == entry.get("hostname")) or (
                    entry.get("cwd") and Path(entry["cwd"]).resolve() == path):
                return f"{repo} #{pr['number']} -> {pr['base_branch']}"
    raise Keep("merge not confirmed")


def verify(record):
    path = check_ownership(record)
    if git(path, "status", "--porcelain", "--untracked-files=all", "--ignore-submodules=none"):
        raise Keep("uncommitted or untracked files")
    # Git removes ignored files too. Preserve local settings and unknown data.
    generated = {"node_modules", ".next", ".nuxt", ".turbo", ".venv", "__pycache__", ".pytest_cache",
                 ".mypy_cache", ".ruff_cache", "coverage", ".DS_Store"}
    ignored = git(path, "ls-files", "--others", "--ignored", "--exclude-standard", "--directory", "-z")
    for item in ignored.split("\0"):
        if item and Path(item).name not in generated:
            raise Keep(f"ignored local data: {item}")
    if git(path, "log", "@{u}..HEAD"):
        raise Keep("unpushed commits")
    upstream = git(path, "rev-parse", "--symbolic-full-name", "@{u}")
    remote = git(path, "config", "--get", "branch." + record["branch"] + ".remote")
    if not remote or remote == "." or upstream != f"refs/remotes/{remote}/{record['branch']}":
        raise Keep("upstream is not the tracked remote branch")
    head = git(path, "rev-parse", "--verify", "HEAD")
    if git(path, "rev-parse", "@{u}") != head:
        raise Keep("upstream has moved")
    return path, head, remote


def clean(record, targets, apply):
    path, head, remote = verify(record)
    evidence = merged(record, path, head, remote, targets)
    ensure_idle(path)
    if not apply:
        return "eligible: " + evidence
    if verify(record) != (path, head, remote):
        raise Keep("checkout changed during verification")
    common = path.parents[2] / ".git"
    git(common, "worktree", "remove", str(path))
    if git(common, "rev-parse", "--verify", "refs/heads/" + record["branch"]) != head:
        raise Keep("worktree removed but local branch moved")
    git(common, "branch", "-D", "--", record["branch"])
    return "removed: " + evidence


def run(apply=False):
    if not REGISTRY.exists():
        print("No managed worktrees.")
        return
    config_path = HOME / "config.json"
    config = json.loads(config_path.read_text()) if config_path.exists() else {}
    targets = config.get("cleanup_targets", ["main", "master", "integration"])
    if not isinstance(targets, list) or not all(isinstance(t, str) and re.fullmatch(r"[\w./-]+", t) for t in targets):
        raise SystemExit("invalid cleanup_targets")
    with (REGISTRY / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        files = sorted(REGISTRY.glob("*.json"))
        if not files:
            print("No managed worktrees.")
        for file in files:
            name = file.name
            try:
                record = json.loads(file.read_text())
                name = record["path"]
                if file.stem != record["token"]:
                    raise Keep("record mismatch")
                result = clean(record, targets, apply)
            except (Keep, OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.TimeoutExpired) as e:
                print(f"keep {name}: {e}")
                continue
            print(f"{result} {name}")
            if apply:
                with (HOME / "cleanup.jsonl").open("a") as log:
                    log.write(json.dumps({**record, "removed": int(time.time()), "result": result}) + "\n")
                file.unlink()
