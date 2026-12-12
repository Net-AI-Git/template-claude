---
paths:
  - "**/tests/**/*"
---

# tests/ — Directory Standards

> Applies to every `tests/` directory in the workspace — inside a service root and inside the shared root alike.

## Purpose
Workspace for **named test scenarios / experiments**. Every distinct task that has its own test fixtures, scripts, or analysis gets its **own subdirectory** under `tests/`. This is not a traditional `pytest` mirror tree — each subdirectory is a self-contained experiment package.

## Layout — One Subdirectory per Test/Experiment

```
tests/
├── tmp/                          ← shared root only — scratch workspace for ad-hoc model experiments (throwaway)
├── conftest.py                   ← service root only — turns LangSmith off outside CI (§Coding Rules)
├── <test_name>/                  ← one directory per scenario, snake_case
│   ├── README.md                 ← describes this specific test (REQUIRED)
│   ├── inputs/                   ← fixtures consumed by the test
│   ├── outputs/                  ← captured artifacts (logs, generated files) — gitignored if large
│   └── test_<name>.py            ← entry-point script or pytest module
└── another_test/
    └── ...
```

## Scratch Workspace — `tmp/`
- All ad-hoc files the model creates or runs during an experiment, for any service, MUST live flat (no sub-directories) in the shared root's `tests/tmp/`. A service root has no `tests/tmp/`.
- Run a scratch file against a service from that service root: `PYTHONPATH=. uv run python ../<shared root>/tests/tmp/<file>.py`.
- Contents of `tmp/` are throwaway — no `README.md`, no commitment to preserve.
- Do NOT write scratch files anywhere else in the repo. Do NOT promote a `tmp/` file to a real test — recreate it under a proper `<test_name>/` subdirectory instead.

## Coding Rules (specific to this directory)
- **Starting a new test = creating a new subdirectory**. Do NOT append unrelated test scripts to an existing test directory.
- Subdirectory name is the test name in `snake_case` (e.g. `invoice_extraction_v2/`, `prompt_ablation_seed_151/`).
- **Each test subdirectory contains a `README.md`** — never a `CLAUDE.md`.
- A subdirectory contains everything the test needs: fixtures, scripts, expected outputs, notes. No shared "global" fixtures pool — duplicate small fixtures across tests rather than coupling them.
- If two tests genuinely share large fixtures, place those fixtures in the owning service's `src/data/` and import — do not invent a top-level `tests/fixtures/` directory.
- **Every external system is called for real** — the DB, the LLM provider, Redis, the observability backend, filesystem. A test exercises the live path or it does not run. The one exception: when `CI` is not set, `tests/conftest.py` sets `LANGSMITH_TRACING` to `false` before anything imports `src`, so a local run sends nothing to LangSmith; CI keeps the LangSmith settings its jobs give.
- A test that calls a real LLM asserts the shape of the result only — the run's `stop_reason`, a non-empty answer, the checks the answer passed, each enum field holding an allowed value. Answer quality is measured on an evaluation set in `evaluations/`.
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
> a field — are exactly the ones a mock hides. An assertion on a model's words fails each time a correct answer is phrased
> differently, and a suite that goes red for no reason teaches the team to ignore red.

- **No mocks, stubs, fakes, monkeypatching of a client, or recorded/replayed responses — anywhere under `tests/`.** This includes `unittest.mock`, `pytest-mock`, `responses`, `vcrpy` and hand-rolled doubles.
- No assertion on the words or phrases of an LLM's answer.
- No new `test_<feature>.py` file at the **top level** of `tests/` — every test belongs inside its own subdirectory. One that already sits there is never migrated: when the code it tests changes, it is fixed in place or deleted with that code.
- No imports of test code from production modules under a service's `src/`.
- No tests that depend on execution order across subdirectories.
- No `print(...)` left in committed test code — use the framework's reporting.

## REVIEW CHECKLIST

- [ ] Every test lives in its own subdirectory — nothing new at the top level of `tests/` (§Layout, §Forbidden)
- [ ] Each subdirectory carries a `README.md`, never a `CLAUDE.md` (§Coding Rules)
- [ ] That `README.md` has all six sections (§Required `README.md`)
- [ ] Scratch files are flat in the shared root's `tests/tmp/` and nowhere else; no service root has `tests/tmp/` (§Scratch Workspace)
- [ ] Every external system is called for real — no mock, stub, fake or recorded response anywhere; only LangSmith is off, and only outside CI, through `tests/conftest.py` (§Coding Rules, §Forbidden)
- [ ] A test that calls a real LLM asserts the result's shape, never its words (§Coding Rules, §Forbidden)
- [ ] No `print(...)` and no order dependency across subdirectories (§Forbidden)
