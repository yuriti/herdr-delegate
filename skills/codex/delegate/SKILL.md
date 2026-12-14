---
name: delegate
description: Delegate independent work to separate Codex sessions in Herdr via hc-delegate. Use for authorized parallel implementation, independent review, research or a separate user question.
---

# Delegate

Use the language of the user's request for questions, updates and all user-facing results, including report headings and templates, unless the user explicitly requests another language. For a command alone, use the conversation language. Preserve literal commands, identifiers and required machine-readable labels.

Keep integration and tightly coupled work in the parent session. Give each helper a specific deliverable, file boundaries and a verification step. Avoid spawning a helper for a couple of commands or waiting for CI. Do not delegate publication, push or external actions without user authorization.

## Model selection

Prefer `luna` for simple tasks. Specify the model and `--effort` on every new launch, including `--ask`. Honor the user's explicit choice. Check available aliases with `hc-delegate --help`.

| Task | Model | --effort |
|---|---|---|
| Code search | luna | low |
| Mechanical edits | luna | medium |
| Writing tests | luna | medium |
| Visual checks | terra | medium |
| Feature implementation | sol | medium |
| Complex review | sol | high |
| Architecture analysis | astra | high |

For features with accompanying tests, choose by the main task.

## Launch

Run commands in the intended Git repository inside Herdr. Check `hc-delegate ls` first. If Herdr or the parent session is unavailable, continue independently. After a launch error, inspect sessions and worktrees before retrying.

- Edits — `hc-delegate sol parser "Fix date parsing in src/parser and add tests. Leave other files untouched." --effort medium`. The CLI creates a branch and worktree from the current HEAD. Uncommitted parent changes are excluded. Do not create a second worktree.
- Read-only analysis — `hc-delegate luna lookup "Locate timeout settings and report files and lines." --effort low --read-only`. Review another branch from its worktree.
- Separate user conversation — `hc-delegate sol question --ask "User question" --effort medium`. Pass the original question verbatim. The user closes this session.
- Outside Git, use read-only mode. If isolation fails, never fall back to writing in the main checkout.

## Coordination

Continue your own work in parallel. Use `hc-tell <name> "message"` for clarification. Helpers report via `hc-tell parent "DONE <name> | result"` or `STUCK`. Question sessions return `ANSWER` and agreed `TASK` messages. Helpers must not launch more sessions. Tell helpers the original request language for user-facing results.

Review each `DONE` or `AUTO-REPORT` before closing the session. Check changes and tests in the assigned worktree. Send corrections to the same helper with `hc-tell <name> "FIX: …"`. Keep it open for rework or `STUCK`.

Record the branch, worktree, commit or PR and publication status for accepted edits in the work note. Handle worktree cleanup separately after merge.

After accepting a result, decide whether this task still needs the helper's context. Keep it open for a specific follow-up such as review fixes, CI failures, the next development step or user feedback. Reassess when that step ends. Only the user closes `--ask` sessions.

When no further work is planned for a helper, run `hc-delegate accept <full-name>` using the name from `hc-delegate ls`. This also applies to read-only and revived helpers. Wait for the turn to finish if needed. The command verifies removal and preserves Git work.

Before reporting completion, run `hc-delegate ls`. Close any remaining work helpers from this task that are no longer needed, then check the list again. Name each session left open for this task and explain why. Report any failed closure.

Inspect token use with `hc-cost tree` and `hc-cost log`. Report delegated work and what you verified yourself.

For a lost helper, check `hc-delegate ls --dead`, then run `hc-delegate revive <full-name>`.

## Cleanup

For your own task on a new branch, `hc-delegate worktree <name>` creates a managed checkout. Work in the printed path. Writable helpers already receive one.

`hc-delegate cleanup` previews candidates and skip reasons. After confirming the merge, run `hc-delegate cleanup --apply` from another directory before remote branch deletion or reference pruning. Respect missing-upstream stops. Use `git worktree lock <path>` to retain a checkout.
