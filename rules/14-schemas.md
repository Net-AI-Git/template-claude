---
paths:
  - "**/src/schemas/**/*"
---

# schemas/ — Layer Standards

## Purpose
All Pydantic `BaseModel` declarations. Schemas describe data shapes flowing between layers and across the API boundary — they have no behavior.

## Coding Rules (specific to this directory)
- **One file per kind, several classes per file** — never a file per model or per feature: `api.py` (the shared `Request` / `Response`, reused across every feature, and each agent's `<Agent>Result`), `llm_responses.py` (LLM `response_format` models), `db_rows.py` (persisted table-row models), `tool_results.py` (MCP tool return models). A new file is justified only by a new kind.
- A `response_format` model whose top level is a list needs a wrapper model holding that list as one field.
- `BaseModel` subclasses only. **Type annotations are mandatory here** — Pydantic requires them.
- **One exception:** `agent_states.py` holds each agent's graph state as a `TypedDict` and its runtime context as a frozen `dataclass` ([`20-agents.md`](20-agents.md) Section 1).
- Field defaults expressed via `X | None = None` or `Field(...)` — keep it minimal.
- Pydantic v2 syntax only: `model_config = ConfigDict(...)` and `@field_validator` — never `class Config` or `@validator`.
- Every boundary model — API request/response, tool result, LLM response — sets `ConfigDict(frozen=True, extra="forbid")`: an instance never changes after it is built, and an unknown field is an error.

## Forbidden in this directory
- No business logic — no methods beyond Pydantic validators when strictly necessary.
- No DB session imports, no HTTP clients, no LLM client imports.
- No inheritance chains deeper than one level beyond `BaseModel`.