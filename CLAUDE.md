# Workspace — AI Microservices

## What this workspace is

The shared root is a repository holding several services, each cloned from the same FastAPI template and
evolved separately. Shared code lives only in shared libraries; there is no root build.

Two roles, told apart by structure — never by name:

| Role | What it is | How to recognise it |
|---|---|---|
| **service root** | A deployable service. Self-contained: its own `main.py`, `src/`, `tests/`, `Dockerfile`, `pyproject.toml`, `uv.lock`, `.env`. | Any directory with a **`Dockerfile` at its root**, at any depth below the shared root; a file belongs to the nearest such ancestor. There are several. |
| **shared library** | Code several services import. Not deployable. | A directory with `src/` and **no `Dockerfile`** in it or in any ancestor. |
| **shared root** | The repository that holds the services, and the shared, non-deployable artifacts serving **all** of them. | The single top-level directory that has service roots below it and is **not itself one**; the shared artifacts live at its root. If zero or more than one qualifies, stop and ask. |

**Directory names are placeholders and change.** Locate a root by its marker, not by memory. Never write
a literal top-level directory name in `.claude/` — use name-free globs (`**/src/services/*.py`) and paths
relative to a unit root. Renaming a directory must never break anything.

Services start from the same template, then diverge. Each one owns its own copy of every file under
it — never edit one service expecting the change to reach another, and never assume two services
still match.

## Shared artifacts live in the shared root, never per service

| Artifact | Location under the shared root |
|---|---|
| Implementation plans | `plans/` |
| Operational helper scripts (run servers, reset a DB, …) | `scripts/` |
| Postman collections | `postman/` |
| Evaluation sets | `evaluations/` |
| Experimentation notebooks | `notebooks/` |
| Scratch files, one folder for each task | `tests/tmp/<number of the Issue>/` |
| The tests of `.claude/`, in no repository | `tests/harness/` |
| Cross-cutting operational guides | `docs/` |

A service root never grows its own `docs/`, `plans/`, `postman/`, `evaluations/`,
`notebooks/`, `scripts/`, or `tests/tmp/`.
When a skill or rule asks for "the plan", it means the one under the shared
root, named after the feature — not a per-service copy.

Every temporary file that a task makes goes into its folder in `tests/tmp/`: scripts, intermediate results, outputs. This replaces
the scratchpad directory of the session. Only what comes from outside, such as a download, an unpacked archive or a cloned repository,
stays in the scratchpad: inside the project, Claude Code loads the instructions it holds. The folder is deleted when the task is closed.

## The ruleset is law

[`.claude/rules/00-overview.md`](rules/00-overview.md) indexes the binding standards for writing code in
any service. They are not reference documents. Rules scoped with `paths:` frontmatter load when a
matching file is read, written or edited; the rest load every session. Code of a service is written with the editing tools
(Write, Edit), not with a shell command, which loads no rule.

When a request conflicts with a rule: state the conflict in one sentence, stop, offer the
compliant path, wait. Never write rule-violating code silently.

## Change scope

- Do the minimum that makes the request work. An edge case that nobody asked for is not built: show the user what breaks and when, and they decide what is added.
- A change belongs to exactly **one** service root. Touching two service trees in a single change
  requires saying so first and waiting for approval.
- Duplication across services is expected and correct — they are separate deployables. Code several
  services need goes in a shared library, never in a sibling service.
- `dev-docs/` is a separate git repository checked out inside this workspace. Do not commit to it or
  edit it unless explicitly asked.
- `.claude/` is also its own git repository, pulled and pushed independently of the workspace. A change
  to rules, skills, settings or this file is committed there — never in the workspace repo.

## Record every cross-cutting decision

**Before continuing past a decision that applies beyond one file — layout, tooling, process, a rule or a setting — record it:** what was decided, why it was chosen, and which alternative lost and why.

- The chat opened with a `# Project memory` block: record it with the `memory:record` skill, and nowhere else.
- No such block: append it to `decisions.md` in the auto-memory directory this session names, three lines with an absolute date: `### YYYY-MM-DD — <what was decided>`, `**Why:** <the reason>`, `**Rejected:** <the alternative> — <why it lost>`. `MEMORY.md` beside it is the index, one line per file; only its first 200 lines or 25KB load each session.

Record the decision and its reason. Never record what a file already states: architecture, paths, conventions, or anything already written under `.claude/`.

## Running a service

Every command runs from the service root, never from the workspace root:

```bash
cd <the service root you are working in>
uv sync
uv run uvicorn main:app
```

Dependencies are managed with `uv` only: `uv sync` installs from `uv.lock`, `uv add <package>` / `uv remove <package>`
change `pyproject.toml` and `uv.lock` together. Never `pip install`.

Health check: `http://127.0.0.1:8000/api/ping`. Both commands fail without a filled `.env`.

## Where the standards live

All directory-scoped standards live in [`.claude/rules/`](rules/) and load automatically when Claude
reads a matching file — there are no `CLAUDE.md` files next to the code.

The one exception: each service root carries its own short `CLAUDE.md` — a service identity card
stating what *that* service is, which shape it takes, and which layers it uses. The team owns and edits
it. It carries no rules.

Writing or changing one of those files — a rule, a skill, this map, the output style — follows
[`prompt-authoring.md`](prompt-authoring.md): which mechanism holds which text, the rule and skill
templates, and what Claude Opus 5 needs said (and left unsaid). Read it before you write.

## Rule review after every code change

At the end of every turn that changed a governed file in a git repository (new files included, ignored files not) — by any tool —
a `Stop` hook ([`hooks/rules_review.py`](hooks/rules_review.py)) runs one [`rule-reviewer`](agents/rule-reviewer.md) agent per changed file × matching rule, in parallel. Their
findings arrive as questions: fix what the rule requires, reject the rest with a one-line reason. Only the main
session edits — a reviewer never does. Before that, a `PreToolUse` hook denies any write whose governing rules are
not in context and names the rule files to Read first.
