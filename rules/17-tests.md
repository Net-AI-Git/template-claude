---
paths:
  - "**/tests/**/*"
---

# tests/ — Directory Standards

> Applies to every `tests/` directory in the workspace — inside a service root and inside the shared root alike.
> **Exception:** the shared root's `tests/harness/` holds the tests of `.claude/`. There, mocks, stubs, fakes and every other stand-in are allowed, and the test files lie flat.

## Purpose
Workspace for **named test scenarios / experiments**. Every distinct task that has its own test fixtures, scripts, or analysis gets its **own subdirectory** under `tests/`. This is not a traditional `pytest` mirror tree — each subdirectory is a self-contained experiment package.

## Layout — One Subdirectory per Test/Experiment

```
tests/
├── tmp/<number of the Issue>/    ← shared root only — scratch workspace of one task, for ad-hoc model experiments (throwaway)
├── harness/                      ← shared root only — the tests of `.claude/`, kept on this computer and in no repository
├── <test_name>/                  ← one directory per scenario, snake_case
│   ├── README.md                 ← describes this specific test (REQUIRED)
│   ├── inputs/                   ← fixtures consumed by the test
│   ├── outputs/                  ← captured artifacts (logs, generated files) — gitignored if large
│   └── test_<name>.py            ← entry-point script or pytest module
└── another_test/
    └── ...
```

## Scratch Workspace — `tmp/`
- All ad-hoc files the model creates during an experiment, for any service, MUST live in the shared root's `tests/tmp/<number of the Issue>/`, one folder for each task. What comes from outside stays in the scratchpad of the session (`CLAUDE.md`). A service root has no `tests/tmp/`.
- Run a scratch file against a service from that service root: `PYTHONPATH=. uv run python ../<shared root>/tests/tmp/<number>/<file>.py`.
- Contents of `tmp/` are throwaway — no `README.md`, no commitment to preserve. The folder of a task is deleted when the task is closed.
- Do NOT write scratch files anywhere else in the repo. Do NOT promote a `tmp/` file to a real test — recreate it under a proper `<test_name>/` subdirectory instead.

## Coding Rules (specific to this directory)
- **Starting a new test = creating a new subdirectory**. Do NOT append unrelated test scripts to an existing test directory.
- Subdirectory name is the test name in `snake_case` (e.g. `invoice_extraction_v2/`, `prompt_ablation_seed_151/`).
- **Each test subdirectory contains a `README.md`** — never a `CLAUDE.md`.
- A subdirectory contains everything the test needs: fixtures, scripts, expected outputs, notes. No shared "global" fixtures pool — duplicate small fixtures across tests rather than coupling them.
- If two tests genuinely share large fixtures, place those fixtures in the owning service's `src/data/` and import — do not invent a top-level `tests/fixtures/` directory.
- **Every external system is called for real** — the DB, the LLM provider, Redis, the observability backend, filesystem. A test exercises the live path or it does not run.
- A test that is no longer relevant is **archived** (move into `tests/_archive/<name>/`), not deleted — historical results matter.

## Required `README.md` inside each test subdirectory
Each `<test_name>/README.md` must include:
- **Goal** — one sentence: what hypothesis or behavior this test verifies.
- **Scope** — which files under the owning service's `src/` are exercised.
- **How to run** — every terminal command required to reproduce the experiment end-to-end (env setup, install, data prep, execution), each on its own line, copy-paste runnable by an LLM with zero inference.
- **Inputs** — what is in `inputs/` and where it came from.
- **Expected outcome** — what success looks like.
- **Status** — `Active` / `Passing` / `Failing` / `Archived` + date of last run.

## Forbidden in this directory

> Why: a mocked dependency asserts that the mock behaves as written, never that the system does. The
> failures worth catching — a changed API shape, an expired credential, a model that stopped returning
> a field — are exactly the ones a mock hides.

- **No mocks, stubs, fakes, monkeypatching of a client, or recorded/replayed responses — anywhere under `tests/`.** This includes `unittest.mock`, `pytest-mock`, `responses`, `vcrpy` and hand-rolled doubles.
- No `test_<feature>.py` files at the **top level** of `tests/` — every test belongs inside its own subdirectory.
- No imports of test code from production modules under a service's `src/`.
- No tests that depend on execution order across subdirectories.
- No `print(...)` left in committed test code — use the framework's reporting.

## REVIEW CHECKLIST

- [ ] Every test lives in its own subdirectory — nothing at the top level of `tests/` (§Layout, §Forbidden)
- [ ] Each subdirectory carries a `README.md`, never a `CLAUDE.md` (§Coding Rules)
- [ ] That `README.md` has all six sections (§Required `README.md`)
- [ ] Scratch files are in the task's folder in the shared root's `tests/tmp/` and nowhere else; no service root has `tests/tmp/` (§Scratch Workspace)
- [ ] Every external system is called for real — no mock, stub, fake or recorded response anywhere (§Coding Rules, §Forbidden)
- [ ] No `print(...)` and no order dependency across subdirectories (§Forbidden)
