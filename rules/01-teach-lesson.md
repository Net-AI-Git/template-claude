# Phase 0 — Teach Lesson (Read Before Writing ANY Code)

> MANDATORY: This file governs every feature, repository, service, DB call, observability event, monitor query, and Redis call. It is a **pointer index** — it does not restate rules, only points to where each rule lives. It is unscoped because a scoped rule arrives only with the Write that matches it — after that write was composed ([`00-overview.md`](00-overview.md) explains the loading model). Use Section 2 to look up the files that govern the task type at hand, and read them when they are not already in context.
> Next phases: [`03-code-layout.md`](03-code-layout.md) → [`04-code-quality.md`](04-code-quality.md) → [`05-error-and-logging.md`](05-error-and-logging.md).

## SECTION 1: ARCHITECTURE (one-line map)

```
main.py → routes/ · tools/ → services/ → repositories/ → external (DB / LLM / Redis / Observability / filesystem)
                        ↑
                    schemas/ (Pydantic only)
```

`state` flows through every layer; `trace_id` links the run. Constants live in `src/conts.py`.

Every row below applies to whichever layers the service actually has — which shape it takes and which
layers it keeps are decided in [`02-service-shape.md`](02-service-shape.md).

## SECTION 2: WHAT TO READ BEFORE EACH TASK
For every task type below, read the listed files **in order** before writing code.

- **New feature** → [`03-code-layout.md`](03-code-layout.md) Sections 1, 4, 5 → [`05-error-and-logging.md`](05-error-and-logging.md) → [`06-observability.md`](06-observability.md) → [`11-services.md`](11-services.md).
- **New service** → [`02-service-shape.md`](02-service-shape.md) → [`03-code-layout.md`](03-code-layout.md) Sections 2, 4, 5 → an existing `src/services/<feature_name>_service.py` as the shape reference → [`05-error-and-logging.md`](05-error-and-logging.md) → [`06-observability.md`](06-observability.md) → [`11-services.md`](11-services.md).
- **New repository (or new repo method)** → [`03-code-layout.md`](03-code-layout.md) Sections 1, 3 → [`05-error-and-logging.md`](05-error-and-logging.md) → [`06-observability.md`](06-observability.md) → [`12-repositories.md`](12-repositories.md).
- **DB connection / new DB method** → `src/repositories/db_repository.py` → [`03-code-layout.md`](03-code-layout.md) Section 3 (SQL placement) → [`05-error-and-logging.md`](05-error-and-logging.md) → [`06-observability.md`](06-observability.md) → [`12-repositories.md`](12-repositories.md) Section A.
- **Observability event** → [`06-observability.md`](06-observability.md) → [`05-error-and-logging.md`](05-error-and-logging.md) → `src/repositories/observability_repository.py` → [`12-repositories.md`](12-repositories.md) Section E.
- **Monitor query** → [`03-code-layout.md`](03-code-layout.md) Section 3 (query placement) → [`12-repositories.md`](12-repositories.md) Section E → [`05-error-and-logging.md`](05-error-and-logging.md) → [`06-observability.md`](06-observability.md).
- **Dockerfile / container build** → approval first (`permissions.ask`) → [`21-docker.md`](21-docker.md).
- **Helm chart** → [`22-helm.md`](22-helm.md).
- **Observability audit tool (`observability_audit/`)** → [`24-observability-audit.md`](24-observability-audit.md).
- **GPT / LLM repository** → [`03-code-layout.md`](03-code-layout.md) Section 3 (prompts, response models) → [`05-error-and-logging.md`](05-error-and-logging.md) → [`06-observability.md`](06-observability.md) → [`12-repositories.md`](12-repositories.md) Sections B and D → [`16-prompts.md`](16-prompts.md).
- **Pydantic schema** → [`03-code-layout.md`](03-code-layout.md) Sections 1, 3 → [`14-schemas.md`](14-schemas.md).
- **Cross-cutting module (`config.py`, `conts.py`, `dependencies.py`)** → [`10-src-package.md`](10-src-package.md).
- **Tests** → [`17-tests.md`](17-tests.md).
- **FastAPI route** → [`03-code-layout.md`](03-code-layout.md) Sections 1 and 3 (layer placement) → [`13-routes.md`](13-routes.md).
- **Agent (LangGraph)** → [`03-code-layout.md`](03-code-layout.md) Sections 1 and 3 → [`20-agents.md`](20-agents.md) → [`reference/agent_graph.py`](reference/agent_graph.py) → [`06-observability.md`](06-observability.md) → [`12-repositories.md`](12-repositories.md) Sections B, F and G.
- **MCP tool** → [`03-code-layout.md`](03-code-layout.md) Sections 1 and 3 → [`19-tools.md`](19-tools.md) → [`05-error-and-logging.md`](05-error-and-logging.md) Section 4. The `add-mcp-tool` skill runs this end to end.
- **Operational script** → [`18-scripts.md`](18-scripts.md).
- **Static asset** → [`02-service-shape.md`](02-service-shape.md). Vendor files are replaced whole, never hand-edited.
- **Redis usage** → [`03-code-layout.md`](03-code-layout.md) Sections 1 and 3 → [`05-error-and-logging.md`](05-error-and-logging.md) → [`06-observability.md`](06-observability.md) → [`12-repositories.md`](12-repositories.md) Section C.
- **Fixture / sample data** → [`15-data.md`](15-data.md).

## SECTION 3: HARD RULE
- Never write code without completing the read list above for the matching task type.
- The read list is completed in this session. A summary returned by a subagent does not complete it — the built-in `Explore` and `Plan` agents skip `CLAUDE.md` and load a path-scoped rule only for a file they open themselves.
- If a rule file and the existing code disagree → the rule wins in every file the change touches; migrate that file ([`00-overview.md`](00-overview.md) Enforcement). Untouched files stay as they are.
- If the task does not match any row in Section 2 → ask, do not guess.
