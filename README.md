# herdr-delegate

> Let a [Herdr](https://herdr.dev) agent session hand pieces of its work to cheaper or faster Claude/Codex sessions, keep working meanwhile, and see what each helper cost.

Unofficial; not affiliated with Herdr.

## What it is

A set of command-line tools plus one skill (`delegate`) for Claude Code and Codex.

- **Delegation**: a session starts a helper (`hc-delegate`) on a separable piece of work, keeps doing its own part, and gets the result as a message (`hc-tell`).
- **Question sessions** (`--ask`): a session the *person* talks to in its own terminal, for questions that need code search or research; it reports back with `ANSWER` / `TASK`.
- **Cost journal**: every helper's tokens and estimated cost are appended to a journal when it ends (`hc-relay`), and reported by `hc-cost`.
- **Limits**: depth, number of live helpers, number of question sessions, and "never pick a model pricier than your own".

## Requirements

- Herdr with its `hc` CLI on `PATH`
- Python 3.9+ (standard library only)
- `claude` and/or `codex` CLIs for the models you configure
- macOS or Linux (tested on macOS)

## Install

```sh
git clone https://github.com/yuriti/herdr-delegate.git
cd herdr-delegate
./install.sh
```

`install.sh` symlinks `bin/*` into `~/.local/bin`, and `skills/delegate` into `~/.claude/skills/delegate` (Claude Code) and
`~/.agents/skills/delegate` (Codex). It never overwrites a real file or directory: it prints what to move aside instead.
Targets can be changed with `BIN_DIR`, `CLAUDE_SKILLS`, `AGENTS_SKILLS`.

## Configure

Data lives in `$HC_DELEGATE_HOME` (default `~/.config/herdr-delegate`).

```sh
mkdir -p ~/.config/herdr-delegate
cp config.example.json ~/.config/herdr-delegate/config.json
```

- `config.json`: `limits` (`max_depth`, `max_live`, `max_ask`) and `models` (alias → `runner` `claude`|`codex`, `model` id, `rank` = relative price, higher is pricier). Missing file means built-in defaults.
- `prices.json`: USD per 1M tokens per model id. Copied from `prices.example.json` on first use; `null` means tokens are counted but not priced. The example prices are placeholders: set your own.
- `costs.jsonl`: the helper journal, written by `hc-relay`.

## Commands

```sh
hc-delegate sonnet docs-fix "Fix typos in docs/*.md and report" --effort low   # start a helper
hc-delegate terra run-tests "Run the test suite and triage failures"          # a Codex helper
hc-delegate research --ask "Which library should we use for X?"               # question session (sonnet by default)
hc-delegate ls                                                                # your helpers
hc-delegate ls --dead                                                         # recent helpers that are gone, with a revive hint
hc-delegate revive docs-fix                                                   # start a dead helper again with its context
hc-delegate revive docs-fix --parent t42 --session 3f2a                       # under another parent / a specific journal entry

hc-tell parent "DONE docs-fix | 3 files fixed | none"   # from a helper to the session that started it
hc-tell docs-fix "FIX: also check README.md"            # to your helper

hc-cost tree                  # this session and all its helpers, live or finished
hc-cost log --flagged -n 20   # journal; flagged = expensive, slow, many rounds, no report
```

## Lost a helper?

If a helper's tab or terminal was closed by accident (or its parent session died), its conversation is not lost:
`hc-relay` records the helper's session id in `costs.jsonl` as soon as it is known (a `"started"` line), then a final
line with `end_ts` and `ended` (`finished`/`removed` = ended by itself or killed after being accepted; `lost`,
`relay-terminated` or no final line = it died with its parent or crashed). The parent's own session is recorded as
`parent_session`, so a resumed parent can find its helpers.

```sh
hc-delegate ls --dead              # recent helpers that are not live, newest last, each with a revive hint
hc-delegate revive <name>          # claude --resume <id> / codex resume <id> in the same folder, same name and labels, new hc-relay
```

`revive` takes the latest journal entry with that name (full name or the short one), refuses if a live helper with that
name exists or the folder is gone, and respects the usual limits (depth, `max_live`, `max_ask`, not pricier than you).
`--parent <terminal>` attaches the revived helper to another (new) parent; `--session <id>` picks the exact entry.

## Message protocol

All messages are one English line, `<KIND> <name> | <payload>`:

| Message | From → to | Meaning |
|---|---|---|
| `DONE` | helper → parent | result or path to a file with it, plus short notes |
| `STUCK` | helper → parent | what blocks the helper |
| `AUTO-REPORT` | relay → parent | helper ended a turn without reporting; its last answer follows |
| `ANSWER` | question session → parent | gist of the first answer given to the person |
| `TASK` | question session → parent | work agreed with the person, self-contained |
| `TAKE` | parent → helper | parent does that piece itself, helper should skip it |
| `FIX` | parent → helper | corrections after review; same helper, no new one |

`hc-tell` only reaches your parent, children and siblings, and only agent terminals, never a plain shell.

## Limits

Defaults: `max_depth` 3 (helpers of helpers), `max_live` 3 live helpers per session, `max_ask` 3 open question sessions (not counted in `max_live`). A helper may not use a model with a higher `rank` than its own.

## Codex rules

To let Codex sessions run these commands without a prompt each time, add to your Codex rules:

```
prefix_rule(pattern=["hc-delegate"], decision="allow")
prefix_rule(pattern=["hc-tell"], decision="allow")
```

`hc-tell` is safe to allow: it can only reach your own session group.

## Tests

```sh
python3 -m unittest discover -s tests
```

Before every commit run `scripts/check-private.sh`: it fails if the tree contains secrets or personal data.

## License

[MIT](LICENSE). Herdr is Apache-2.0 and is not redistributed here.
