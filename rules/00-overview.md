# Official Project Ruleset — Microservices

> These rules are MANDATORY. `00`, `01` and `02` load at every session start and stay resident. Every other rule carries `paths:` frontmatter and loads together with the Read, Write or Edit of a file it governs — so the first **write** of a file is composed before its rules arrive. A `PreToolUse` hook denies a write whose rules are not in context and names the rule files to Read (`01-teach-lesson.md` Section 2 maps task type to file). **After `/compact` they are gone until a file they govern is touched again — the same hook asks for them before the next write.** They are not reference documents — they are binding standards. All generated and reviewed code MUST comply.

## Phase Rules (apply in order)

1. [`01-teach-lesson.md`](01-teach-lesson.md) — Phase 0: pointer index — what to read before building a feature/repository/service/DB/observability/monitor/Redis. Consult its Section 2 map to find the files that govern the task type at hand.
2. [`02-service-shape.md`](02-service-shape.md) — Phase 0b: what is true of every service root — how to find it, its directory layout, the FastAPI shape, self-containment, what a service root may never grow.
3. [`03-code-layout.md`](03-code-layout.md) — Phase 1: file structure, naming conventions, layer placement, orchestrator + service entry-point contracts. Apply when **writing new code, creating files, or implementing a feature**.
4. [`04-code-quality.md`](04-code-quality.md) — Phase 2: function size, formatting, variable hygiene, control flow, minimal code, data safety. Apply **after code is written**.
5. [`05-error-and-logging.md`](05-error-and-logging.md) — Phase 3: single try/except pattern, no silent failures, safe defaults. Apply **after code works (hardening)**.
6. [`06-observability.md`](06-observability.md) — Phase 4: how code calls `ObservabilityRepository` — decorator, errors, filterable facts, context propagation, configuration. Apply when **writing or hardening any function**.

Actions requiring explicit approval — editing `observability_repository.py`, `tracing_repository.py` or Docker files,
and deleting anything on GitHub with `gh` — are enforced by `permissions.ask` in `.claude/settings.json`; `pip install` is blocked by `permissions.deny`.
Commits and pushes are free on a branch in a worktree. git refuses a commit anywhere else, a push into `main` or `develop`, one that deletes a branch
on the server, and a push by force — by the hooks in [`hooks/git/`](../hooks/git/). `--no-verify` skips them without a prompt: use it only when the user asked for exactly that, never for a push by force.
How a Docker file is written is [`21-docker.md`](21-docker.md).

## Vocabulary — resolved by structure, never by name

This ruleset is self-contained: it resolves its own terms and depends on no file outside `.claude/`.

- **service root** — any directory with a `Dockerfile` at its root, at any depth below the shared root; a file belongs to the nearest such ancestor. Every path in this ruleset written without a leading
  `*/` or `**/` is relative to a service root. A service root never contains `docs/` or `plans/`.
- **shared library** — a directory with `src/` and no `Dockerfile` in it or in any ancestor. Any service may import it; it is the only home for shared code.
- **shared root** — the top-level directory that has service roots below it and is not itself one; `plans/` lives at its root. There is exactly one. If zero or more than one qualifies, stop and ask.
- No rule file writes a directory name. Locate a root by its marker, not by memory.

## Directory Rules (`paths:`-scoped, one per directory)

Each directory's standards live in this folder and load when a file matching its `paths:` glob is read, written
or edited — on a write, only after the content was composed. There are no `CLAUDE.md` files next to the code.

| Rule | Loads on |
|---|---|
| [`10-src-package.md`](10-src-package.md) | `**/src/*.py` |
| [`11-services.md`](11-services.md) | `**/src/services/**/*` |
| [`12-repositories.md`](12-repositories.md) | `**/src/repositories/**/*` |
| [`13-routes.md`](13-routes.md) | `**/src/routes/**/*` |
| [`14-schemas.md`](14-schemas.md) | `**/src/schemas/**/*` |
| [`15-data.md`](15-data.md) | `**/src/data/**/*`, `evaluations/**/*`, `*/evaluations/**/*` |
| [`16-prompts.md`](16-prompts.md) | `**/src/prompts/**/*` |
| [`17-tests.md`](17-tests.md) | `**/tests/**/*` |
| [`18-scripts.md`](18-scripts.md) | `scripts/**/*`, `*/scripts/**/*` |
| [`19-tools.md`](19-tools.md) | `**/src/tools/**/*` |
| [`20-agents.md`](20-agents.md) | `**/src/agents/**/*` |
| [`21-docker.md`](21-docker.md) | `**/Dockerfile*`, `**/.dockerignore` |
| [`22-helm.md`](22-helm.md) | `**/Chart.yaml`, `**/values.yaml`, `**/templates/*.yaml`, `**/templates/*.tpl` |
| [`24-observability-audit.md`](24-observability-audit.md) | `**/observability_audit/**/*` |

Service-root globs (`**/src/…`, `**/tests/…`) match at any depth. Shared-root globs list two depths — `scripts/…` and
`*/scripts/…` — so they match whether `.claude/` sits in the shared root itself or one level above it. **Claude must be
started from the directory that holds `.claude/`** for any of these to load.

A service root also carries its own `CLAUDE.md` — a short identity card the team owns, stating what
*that* service is and which layers it uses. It carries no rules and never overrides this folder.

## Reference Implementation

- [`reference/observability_repository.py`](reference/observability_repository.py) · [`reference/tracing_repository.py`](reference/tracing_repository.py) · [`reference/logging_repository.py`](reference/logging_repository.py) — the canonical observability repositories every service's copies start from. [`reference/observability_conts.py`](reference/observability_conts.py) and [`reference/observability_config.py`](reference/observability_config.py) are the blocks they import, merged into the service's `conts.py` and `config.py`.

- [`reference/agent_graph.py`](reference/agent_graph.py) · [`reference/agent_nodes.py`](reference/agent_nodes.py) · [`reference/agent_states.py`](reference/agent_states.py) · [`reference/checkpoint_repository.py`](reference/checkpoint_repository.py) — the canonical LangGraph agent every `agents/<agent>_graph.py` and `<agent>_nodes.py` mirrors.

- [`reference/llm_repository.py`](reference/llm_repository.py) · [`reference/mcp_repository.py`](reference/mcp_repository.py) — the canonical LLM and MCP-client repositories every service's copies start from. [`reference/llm_conts.py`](reference/llm_conts.py) is the block the LLM repository imports, merged into the service's `conts.py`.

## Universal constraints

- **Nothing secret is ever committed** — no credential, token, certificate, connection string, real customer datum or PII, in any file of any root. The directory rules do not restate this.
- **Each standard is stated once, in the file that owns its concern.** A directory rule (`10`–`21`) carries only what is true of that directory alone; everything else lives in the phase rules above. A standard you expect in a directory file and cannot find is in the phase rule that owns it — it still applies.

## Enforcement

- When generating code: read Phase 0 → follow Phase 1 → review against Phase 2 → harden with Phase 3 → instrument with Phase 4.
- After every turn that changed a governed file in a git repository (new files included, ignored files not), `rule-reviewer` agents
  check each changed file against each rule that governs it, and return their findings as questions for the main session to fix or reject (`.claude/CLAUDE.md`, "Rule review after every code change").
- Code written before this ruleset is migrated when touched: every file a change edits is brought into compliance in that
  change, creating any template directory the service lacks. New code always complies. No repo-wide refactor.
- When any conflict arises, the stricter, more specific rule wins.
