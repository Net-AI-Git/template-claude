---
paths:
  - "**/src/*.py"
  - "**/src/**/*.py"
  - "**/main.py"
---

# Phase 1 — Code Layout

> Phase 0 → [`01-teach-lesson.md`](01-teach-lesson.md) | Next → [`04-code-quality.md`](04-code-quality.md) → [`05-error-and-logging.md`](05-error-and-logging.md)
> **Scope:** *where* code lives — files, directories, layers, placement, layer contracts. Per-function quality (size, formatting, variables, minimalism, data safety) lives in [`04-code-quality.md`](04-code-quality.md).

## SECTION 1: FILE & DIRECTORY STRUCTURE — FLAT, NOT NESTED

> Why flat: a feature's blast radius must be readable from the file tree alone. One predictable path per artifact means a reviewer finds any feature without searching, and deleting a feature touches a known, finite set of files.

- Services: `services/<feature_name>_service.py` — one file per feature, directly in `services/`. A **flow function** that orchestrates several services rather than belonging to one is named `<flow_name>_flow`.
  - A service is module-level functions. Use a class when several functions would otherwise pass the same data or dependencies to each other, or when one contract has several implementations: `__init__` takes what they share, and the methods use it through `self`.
  - The entry point stays the function `run_<feature_name>(state)`. It creates the object for one run, and an object that changes is never shared between requests.
  - A class that keeps nothing, or has only static methods, is written as functions.
- **One scope per file.** A file may hold more than one function — or more than one class — when they belong to the same scope and are read together. Splitting a scope across files to satisfy a count makes the reader open three files to follow one flow — that is worse than the thing it avoids. Two things that are not read together belong in two files.
- LLM: `repositories/llm_repository.py` — one per service, shared by every feature.
- MCP tools: `tools/mcp_tools.py` — one per service, holding the server and every tool ([`19-tools.md`](19-tools.md)).
- Agents: `agents/<agent>_graph.py` and `agents/<agent>_nodes.py` — two files per agent ([`20-agents.md`](20-agents.md)).
- DB: all features share `repositories/db_repository.py` (methods added to same class).
- Shared infra: `mcp_repository.py`, `checkpoint_repository.py`, `redis_repository.py`, `observability_repository.py`, `tracing_repository.py`, `logging_repository.py` in `repositories/`.
- Pydantic schemas: every `BaseModel` lives under `schemas/` — never beside the code that uses it, never inside a repository, service or route. How that directory splits into files is [`14-schemas.md`](14-schemas.md).
- Do NOT create subdirectories per feature. Feature files are self-contained — all logic stays in its own file(s).
- New feature scope: new service file + new prompt file in `prompts/` (if LLM) + new response model class in `schemas/llm_responses.py` (if LLM) + new methods in the DB repo (if needed) + new repository file (if it needs an external system that has none) + new constants in `conts.py` (if needed) + one tool in `tools/mcp_tools.py` and its result model in `schemas/tool_results.py` (if exposed to agents) + one call in orchestrator. NO other files modified.

## SECTION 2: NAMING CONVENTIONS

> Why names must be self-explaining: this codebase carries no comments or docstrings ([`04-code-quality.md`](04-code-quality.md) Section 5), so the name is the only thing telling the next reader what an artifact does. `feature_10` forces a hunt through Jira to answer a question the name should have answered.

- A repository class is named by its moving part, such as `DbRepository` and `LlmRepository`; a service class by what it does, such as `StatementMatcher`.
- In a class the method names the action; the name of a service function carries both. A bare verb is not enough — `extract` says nothing, `extract_identity_from_statement_line` says what and from where. Repeating a word from the class name is fine when it makes the action readable.
- Features named by purpose only — never by number (`feature_10` → `<meaningful_name>`).
- Functions and variables MUST NOT start with `_`, except Python's own, such as `__init__`. Functions MUST have descriptive, meaningful names that convey their purpose.
- A boolean is named by the question it answers, with one of four prefixes and no other:

  | Prefix | Answers | Example |
  |---|---|---|
  | `is_` | Is the subject in a state, or is it a kind of thing? | `is_valid`, `is_empty`, `is_read_only` |
  | `has_` | Does the subject contain or hold something? | `has_images`, `has_failed_node` |
  | `should_` | Do we decide to take an action, by a rule or policy? | `should_retry`, `should_ask_human` |
  | `can_` | Is an action possible or allowed? | `can_write`, `can_resume` |
- Constants use `UPPER_SNAKE_CASE`, descriptive names.

## SECTION 3: LAYER PLACEMENT — WHERE DOES X LIVE

> Why one home per concern: every external dependency stays swappable and auditable from a single place. Searching one file or directory answers "what SQL do we run", "what do we prompt the model" — a guarantee that leaked SQL or a stray prompt destroys.

- **SQL** → `db_repository.py` and nowhere else — not in a service, a route, or another repository. `text(...)` defined inside the method body, never at class or module level.
- **Backend queries** (logs, traces) → `observability_repository.py` and nowhere else — one method per question, the query text defined inside the method body.
- **Prompts** → the system prompt in `prompts/<feature_name>.yaml`, one file per feature, loaded by `LlmRepository` and nowhere else. What the prompt must contain is [`16-prompts.md`](16-prompts.md); how it is sent and the response read is [`12-repositories.md`](12-repositories.md) Section D.
- **`<ResponseModel>`** → a class in the shared `schemas/llm_responses.py` only.
- **Constants** → `conts.py` per microservice. Never inline in functions/classes.

## SECTION 4: ORCHESTRATOR CONTRACT

> Why `state` travels whole: every layer records the same full context as its span input, and the trace links every span of a run. Unpacking into positional fields — or rebuilding a smaller dict at the call site — breaks that trace and forces a signature change on every layer whenever a field is added.

- Calls only services/repositories. No inline helpers, business logic, or prompts.
- New feature = exactly one new call to `run_<feature_name>(state)`.
- `state` MUST flow through ALL layers: orchestrator → service → repository. Each layer extracts only what it needs from `state`.
- Every service/repository call receives the caller's FULL `state`. Never build a reduced dict at the call site and pass it as `state`.
- A call may also take fixed inputs that are not `state` fields — a prompt name, user content, tools, a response model ([`12-repositories.md`](12-repositories.md) Section B) — alongside the full `state`.
- **Exception:** write payloads (SQL bind params) are purpose-built dicts, not `state`.

**BAD:** `run_<feature_name>(field_a, field_b)`
**GOOD:** `run_<feature_name>(state)`

**BAD:** `<repository_method>({"field_a": state["field_a"], "field_b": state["field_b"]})`
**GOOD:** `<repository_method>(state)`

## SECTION 5: SERVICE ENTRY-POINT CONTRACT

> Why the entry-point stays logic-free and last: reading the bottom of the file gives the whole feature flow in one screen, and every step above it can be read or changed in isolation.

- Entry-point: `run_<feature_name>(state)` — MUST be the LAST function in the file.
- The `run_` prefix marks the entry point and nothing else. Every helper above it is named per Section 2.
- Contains zero inline logic — only creates the service class, if there is one, and calls sub-functions sequentially (readable "table of contents"), and no conditionals beyond simple gating.
- All helpers, and the service class if there is one, are defined above it. Max 2 levels deep. No deep chains `A→B→C→D` — flatten. Each sub-function does one complete, self-contained piece of work.
- Callers import the entry point by name: `from ..services.<feature_name>_service import run_<feature_name>`. Only the entry point is ever imported — the helpers above it stay private to the file.
