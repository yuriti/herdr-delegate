---
name: delegate
description: Hand a piece of the current work to another session (Claude or Codex, a fitting model) with hc-delegate when that is clearly cheaper or faster, and keep working without waiting; open a question session (hc-delegate --ask) for a person's question that needs code search or research. Use when the task has a separable piece — research, running and triaging tests, mechanical edits, a separate part of the code, docs — that a cheaper model will do as well, or when independent pieces can run in parallel. Not needed when everything is quick to do right here.
---

# Hand a piece of work to another session

There is no hierarchy: you are an ordinary session doing its own task (even if another session started you). If another
session can do some piece of it cheaper or in parallel, hand it over and **keep working yourself**. The result arrives
as a message.

## Language

- **To the person** — in the language of their message, every message (a Russian question gets a Russian answer, an
  English one an English answer). Retell helpers' reports to them in that language.
- **Everything internal is English**: tasks for helpers, `hc-tell` messages (DONE, STUCK, ANSWER, TASK, TAKE, FIX),
  code, comments, commit messages, UI text. It is also cheaper: Cyrillic text costs about 1.5–2× the tokens.
- **Question sessions (`--ask`)**: pass the person's question verbatim; the session answers the person in the
  question's language; its ANSWER/TASK messages to you are English.
- **Files**: notes and plans written for the person — in their language; anything published — English.

## The main thing: you work alongside helpers, not instead of them

Delegation is for going parallel and cheaper, not for offloading work. So:
1. **Decide first what you do yourself.** Usually the hardest or most connected part — the one that needs judgment
   (that is what the expensive model is for), or what ties the other parts together. Hand over only the rest.
2. **Hand out the pieces and start on yours right away.** Take helpers' reports as they arrive, between your own steps.
3. **"Hand out everything and wait" is a mistake.** If you have no part of your own, delegation is probably not needed:
   do it yourself or give the whole thing to one cheap session.

## When to hand over

Hand a piece over if one of these holds:
- **Cheaper.** Your step costs about `your context × your model's price`. With 80–100k context on Opus/Fable every step
  (read a file, run tests, fix a line) is expensive. A helper starts with a clean context on a cheaper model; its start
  is ≈ 20–40k tokens. If a piece would take you more than ~5–10 steps and can be described in a few lines — hand it over.
  Example: 80k context on Opus — a step ≈ $0.02–0.03, a 20-step piece ≈ $0.5; Haiku does it from scratch for
  $0.02–0.05, Codex barely touches the Claude limit; you are left with 2–3 steps to brief and accept. "The task is
  small" is not an argument: count the steps and the price of a step.
- **Faster.** The piece doesn't depend on what you are doing now and can run in parallel.

Don't hand over if: the piece is a couple of steps; describing it takes as much thinking as doing it; you need the
result right now for your next step; the piece touches the same files as you.

Waiting for CI, a build or a deploy is not a job for helpers: `hc run --bg --name ci -- <wait command>`, hc reports the
exit itself. For a PR use `gh pr checks <number> --watch` in the same way.

## Whom to pick — from measurements

| Model for hc-delegate | What it did (coding tasks) | When to pick |
|---|---|---|
| `haiku` (Claude) | a precisely described three-part task done whole in ~1 min for $0.02 | **first choice** for precisely described code, reading, search, summaries |
| `sonnet` (Claude) | the fastest: the same tasks in 30–50 s, $0.2 | speed matters or details need working out; research |
| `opus` (Claude) | reliable, expensive | complex and ambiguous — usually keep it yourself |
| `terra`, `sol` (Codex) | 100% on a precise spec, but 2–4× slower than Claude; barely uses the Claude limit | save the Claude limit when time isn't critical |
| `astra` (Codex) | no gain over `sol` on typical tasks | complex work from a precise description when the Claude limit is running out |
| `luna` (Codex) | makes mistakes on non-trivial parts | purely mechanical work only |

**Claude and Codex together, by the strengths of the piece, not by habit.** Before every hand-over ask which of them
fits this particular piece better, and don't give everything to Claude by default:
- **only Codex can** — e.g. generate images (icons, illustrations, mockups): such pieces always go to it;
- **Codex is stronger** — exact implementation from a detailed spec, mechanical edits across many files, when saving
  the Claude limit matters and time isn't critical;
- **Claude is stronger** — working things out on the way, exploring unfamiliar code, writing texts and docs, urgent
  work, and anything that needs your Claude skills and hooks (review commands, review agents);
- if both fit equally — look at price, limits and speed (table above).
Tell the person briefly why you picked that executor.
By resource: **speed** → `sonnet`/`haiku`; **saving the Claude limit** → `terra`/`sol`; **precise and simple** → `haiku` or `terra`.
Effort: `--effort low` for mechanical work, `medium` (default) usually, `high` for subtle spots.
Codex executes precisely but works things out worse: give it the files, edge cases and how to verify — or give it to Claude.

## How to hand over

    hc-delegate <model> <name> "<task>" [--effort low|medium|high]

- `<name>` — short and clear: `tests`, `research`, `fix-csv`.
- The task — short, in English. If there is a spec or ticket — link the section and list the files. If not — 5–10 lines:
  what to do, which files are its own, which not to touch, how to verify, what to return (a short answer or a path to a
  file with a long one).
- hc-delegate appends the ending itself (whom to report to and how, working rules) and fills in your address.
- It also enforces the limits: a helper is not pricier than you, depth at most 3, at most 3 of your live helpers (defaults, see config.json), work in
  the current project. If it refuses — do the piece yourself or pick a cheaper model.
- Run it from the folder of the repository the helper will work in: "the current project" is the folder hc-delegate is
  called from. Ask for its own branch and worktree in the task (`.claude/worktrees/<name>`), not edits in the main folder.
- Helpers run without a prompt per command: Claude in `auto` mode, Codex with `--approve-for-me` (automatic action
  review instead of prompts; doesn't combine with `-s`). If a helper still stops at a permission prompt, you can't answer
  for it: do that step yourself (e.g. `git fetch`) or replace the helper with Claude, and tell the person if the answer is
  theirs to give. Codex asks once per repository whether to trust its hooks, and Claude asks once per new folder whether
  to trust it — the person decides those.

## A person's question — in a separate session (`--ask`)

People often ask questions in the middle of work. If the answer needs code search, reading docs or comparing
technologies (more than 3–5 steps), open a separate session for it instead of answering yourself: searching bloats your
context and makes every later step of yours more expensive. Answer yourself if you already know, the answer is one line,
or it rests on the context of the current work that would take long to retell.

    hc-delegate [<model>] <name> --ask "<the question verbatim> + 2–5 lines of context in English: project, files, what is known"

- Model: `sonnet` by default (research, reasoning); `haiku` for a simple "where is it / what is it called". Codex is
  worse for questions: slower and works things out worse.
- The session answers the person in its own terminal, in the language of the question, and **stays open** — they
  continue the conversation there and close it themselves. Don't kill it and don't wait for it: keep working. Tell the
  person in one line where the answer is (`name`).
- It sends you `ANSWER <name> | <gist>` — keep the gist if it concerns your work.
- If they settle on a decision, it sends `TASK <name> | <what to do>`. That is a task agreed with the person: put it in
  your plan and do it as their request (by the usual rules — your own items, helpers, checks).
- At most 3 open question sessions; they don't count toward the 3 helpers. List: `hc-delegate ls`.
- A helper's tab was closed or it vanished? `hc-delegate ls --dead` lists the lost ones; `hc-delegate revive <name>` resumes it with its context (same folder, name and parent).

## While it works

Work on your part — you have one (see "The main thing"). Don't call `hc wait` and don't read the helper's screen. The
answer arrives as a message `<hc from=...>`: `DONE <name> | …`, `STUCK <name> | …`, or `AUTO-REPORT <name>: …` if the
helper finished without reporting. hc reports a session failure itself.

**Idling is a mistake.** The thought "the rest depends on the helpers" is almost always wrong — check it with the list,
not by feel.

**Keep the work list in a file, with an owner on every item.** In the plan or note keep a table "item | who | status".
When handing out pieces, put your own items there right away; if you have none — see "The main thing". Update the status
on every helper report.

Before ending your turn, while helpers are alive (`hc-delegate ls`), go through the list:
1. **Your items.** Open the table: is there an item without an owner, or yours, that doesn't touch helpers' files? Do it
   now. There almost always is one: a place for the result (layout, config, links), glue around the helper's code, the
   next plan item, docs, test data and a stand for a live check.
2. **Take from a helper.** No items of your own — look at helpers' pieces: what in their task hasn't started and can be
   split off (researching an external format, a live check, wiring, a second file)? Send the helper
   `hc-tell <name> "TAKE: I'm doing <what>, skip it; I won't touch your files <…>"` and do it yourself. Take from a stuck
   or slow helper too (STUCK, long without a report) — after the same message. Don't edit others' files without TAKE.
3. **Hand out more.** Fewer than 3 live helpers and independent pieces in the plan? Hand them out — to whoever is
   stronger at that piece.
4. **Acceptance.** Prepare what you'll accept the result with: test commands, a stand, a PR description draft, what to
   check by hand.
5. **Outside.** CI, open PRs, agents' reports.
End your turn only if all five are empty or wait on the person's decision. Then **list** in your answer what waits for
their decision, what each helper is doing and what you'll do when they return. If the line "what I'm doing" is empty
while helpers have been working for more than a few minutes — that's idling: go back to item 2.

**Same for a helper.** Finished early and see a free item next to yours in the parent's plan — add to your DONE report:
"can take: <item>". Don't start it without the parent's answer.

Your helpers: `hc-delegate ls`. Message a helper: `hc-tell <name> "…"`; your parent: `hc-tell parent "…"`.

## When the result arrives

Accept by facts, not by reading code: run the tests, look at `git diff --stat` and failures. Reading a helper's code in
full is the same expensive steps you got rid of; open only what failed or looks odd. If something is wrong — one message
to the same helper (`hc-tell <name> "FIX: …"`), don't start a new one. Keep it open for rework or `STUCK`.

After accepting a result, decide whether this task still needs the helper's context. Keep it open for a specific follow-up such as review fixes, CI failures, the next development step or user feedback. Reassess when that step ends. Only the user closes `--ask` sessions.

When no further work is planned for a helper, run `hc-delegate accept <full-name>` using the name from `hc-delegate ls`. This also applies to read-only and revived helpers. Wait for the turn to finish if needed. The command verifies removal and preserves Git work.

Before reporting completion, run `hc-delegate ls`. Close any remaining work helpers from this task that are no longer needed, then check the list again. Name each session left open for this task and explain why. Report any failed closure.

For edits:
- write into the current work's note (a plan or notes file): branch, worktree, commit or PR, status (not pushed / PR open /
  merged) — you have no memory between conversations, only files;
- when the PR is merged and the worktree is clean (`git status --porcelain` and `git log @{u}..HEAD` print nothing) —
  remove the worktree and local branch yourself: `git worktree remove <path> && git branch -D <branch>`. Remote branches,
  unpushed work and others' worktrees — only after asking.
