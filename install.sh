#!/usr/bin/env bash
# Symlink the commands and the skill into place. Never overwrites a real file or directory.
# Usage: ./install.sh        (BIN_DIR, CLAUDE_SKILLS, AGENTS_SKILLS override the targets)
set -u
ROOT="$(cd "$(dirname "$0")" && pwd)"
BIN_DIR="${BIN_DIR:-$HOME/.local/bin}"
CLAUDE_SKILLS="${CLAUDE_SKILLS:-$HOME/.claude/skills}"
AGENTS_SKILLS="${AGENTS_SKILLS:-$HOME/.agents/skills}"
status=0
PROFILE="${HC_DELEGATE_HOME:-$HOME/.config/herdr-delegate}"
if [ "${1:-}" = "--codex-only" ]; then
  mkdir -p "$PROFILE" && touch "$PROFILE/codex-only" || exit 1
fi

link() {  # link <source> <target>
  src="$1"; dst="$2"
  mkdir -p "$(dirname "$dst")"
  if [ -L "$dst" ]; then
    ln -sfn "$src" "$dst" && echo "linked   $dst -> $src"
  elif [ -e "$dst" ]; then
    echo "SKIPPED  $dst exists and is not a symlink. Move or remove it, then run install.sh again:" >&2
    echo "           mv \"$dst\" \"$dst.bak\"" >&2
    status=1
  else
    ln -s "$src" "$dst" && echo "linked   $dst -> $src"
  fi
}

for f in "$ROOT"/bin/*; do
  case "$f" in *.py|*__pycache__*) [ "$(basename "$f")" = "costlib.py" ] || [ "$(basename "$f")" = "agent_usage.py" ] || continue ;; esac
  link "$f" "$BIN_DIR/$(basename "$f")"
done
if [ -e "$PROFILE/codex-only" ]; then
  link "$ROOT/skills/codex/delegate" "$AGENTS_SKILLS/delegate"
else
  link "$ROOT/skills/delegate" "$CLAUDE_SKILLS/delegate"
  link "$ROOT/skills/delegate" "$AGENTS_SKILLS/delegate"
fi

case ":$PATH:" in *":$BIN_DIR:"*) ;; *) echo "NOTE: $BIN_DIR is not on your PATH; add it to your shell profile." ;; esac
if [ ! -e "$PROFILE/config.json" ]; then
  example=config.example.json
  if [ -e "$PROFILE/codex-only" ]; then example=config.codex-only.example.json; fi
  echo "Optional model overrides: copy $ROOT/$example to $PROFILE/config.json"
fi
exit $status
