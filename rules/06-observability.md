---
paths:
  - "**/src/*.py"
  - "**/src/**/*.py"
  - "**/main.py"
---

# Phase 4 — Observability (LangSmith Runs)

> Hardened → [`05-error-and-logging.md`](05-error-and-logging.md) | Repository internals → [`12-repositories.md`](12-repositories.md) Section E
> **Scope:** how code calls `ObservabilityRepository` — the decorator, errors, filterable facts, context propagation and configuration. The single try/except shape is `05`; how the repositories are built is `12` Section E.

## SECTION 1: ONE ENTRY POINT

> Why: a change to the run content or the backend must touch the observability repositories only — never a call site.

- Business code imports only `ObservabilityRepository`. It never imports `TracingRepository` or `langsmith`.
- Code records through `@ObservabilityRepository.trace` and `ObservabilityRepository.record_error`.

## SECTION 2: THE DECORATOR GOES ON BOUNDARIES ONLY

> Why: every decorated call stores its full input and output. On a helper the same `state` is stored again and again, and the trace fills with runs no dashboard reads.

- `@ObservabilityRepository.trace` goes on: the orchestrator and every `<flow_name>_flow`, every service entry point `run_<feature_name>`, every agent entry point `run_<agent>`, every agent node, every repository method.
- Never on a helper. Its time is counted in the parent run; its exception reaches the parent's `except`, and the stack trace names the line.
- Never on a function that loops forever — a run is complete only when it ends. Decorate the per-message callback instead (Section 7).
- Under `@staticmethod`, never above it:

```python
@staticmethod
@ObservabilityRepository.trace
def push_to_queue(state: dict) -> None:
```

## SECTION 3: ERRORS — ONE CALL IN THE EXCEPT

> Why: the exception must be recorded exactly once, at the level that owns the operation, with its stack trace — and the run must show it failed. The run is the only record of an error: there is no error log line.

- A decorated function keeps its single `try/except Exception` (`05` Section 1). The `except` body is exactly one call: `ObservabilityRepository.record_error(err)`.
- `record_error` marks the current run failed: the run's error holds the exception type, message and stack trace, and its metadata `error.type`.
- An exception that escapes a decorated function marks its run failed on the way out. The `except` that catches it records it on its own run.
- No log line at the start or end of a function, and none for an error — the run already holds start, end, duration, status, input, output and error.

```python
@ObservabilityRepository.trace
def run_feature(state: dict) -> dict | None:
    feature_result = None
    try:
        feature_result = ...
    except Exception as err:
        ObservabilityRepository.record_error(err)
    return feature_result
```

## SECTION 4: RETRY — EVERY ATTEMPT IS ITS OWN RUN

> Why: a retry that finally succeeds hides the first failure. Every failed attempt must show as an error, even when the result came out right.

- A retry in our code is a new call of the decorated function, so every attempt is its own run. A failed attempt shows failed: through `record_error` when it caught an exception, through
  `record_attempt_failure()` — `error.type=repository_failed` — when a repository it called returned `None`.
- Never retry inside one decorated call, and never record an attempt as a run event.
- A retry inside a library or another service is out of scope.

## SECTION 5: FILTERABLE FACTS — `set_attributes`

> Why: a dashboard filters and groups only by separate, short metadata keys. A value buried inside the input/output can be read, never aggregated.

- Anything a dashboard filters or groups by is written with `ObservabilityRepository.set_attributes({...})`, inside the decorated function — it lands in the current run's metadata.
- Keys are written without the prefix; the repository adds `geo_agent.` (`{"result.count": 0}` → `geo_agent.result.count`).
- One key always carries one type — a count is always an int.
- A result of nothing writes its count, so "nothing to do" reads apart from "failed to find" (`05` Section 3): `{"result.count": 0}`.
- A safe default that was returned writes why: `{"fallback.used": True, "fallback.reason": "..."}`.
- `run_<agent>` reports the run's outcome inside its `conversation` block: `ObservabilityRepository.record_agent_outcome(<stop_reason>, <failed_node>, <attempts>)`. The `run_<agent>`
  run receives it when the block ends — `agent.stop_reason=error` when `run_<agent>` never reported. That run always carries `agent.stop_reason` — one of
  `completed`, `max_steps`, `error`, `guardrail`, `handoff` — and `agent.tool_errors`; any value but `completed` also carries `agent.failed_node`,
  `agent.attempts` and `agent.error_type` (the last `error.type` recorded in the run) and marks the run failed. Reaching max steps is not success.
- Agent code writes, in addition: `{"agent.step": <int>}` on every LLM and tool call inside its loop, `{"agent.route": "<branch>"}`
  on the router's run, and `{"agent.context_truncated": True}` on an LLM call whose history was trimmed. The router's run is the one LangGraph
  opens for the routing function; the routing function carries no decorator.

## SECTION 6: WHAT A DECORATED FUNCTION NEVER CARRIES

> Why: the decorator stores every argument and the return value, in full, with no filter. Whatever passes through a decorated function lands in LangSmith.

- A secret (API key, password, token, connection string) is never an argument or a return value of a decorated function. The repository reads it from env as a class-level attribute.
- An image or a file travels as a reference (path, URL, object key), never as bytes or base64 — LangSmith replaces an oversized input or output with a placeholder.

## SECTION 7: CONTEXT PROPAGATION — ONE CALL PER BOUNDARY

> Why: a run finds its parent through the current context. Work that crosses a thread, a queue or a service without that context starts a new, orphaned trace.

| Boundary | Call |
|---|---|
| Agent conversation | `with ObservabilityRepository.conversation(conversation_id):` in `run_<agent>` ([`20-agents.md`](20-agents.md) Section 1) — an opaque id only, since it travels in the trace headers to every service the trace reaches |
| Work on a thread | `ObservabilityRepository.submit_with_context(executor, function, *args)` — never `executor.submit(...)` |
| Queue — producer | `payload = ObservabilityRepository.inject_trace_context(payload)` before pushing |
| Queue — consumer | `with ObservabilityRepository.continue_trace(message): callback(message)` — the callback is decorated |
| HTTP call to another service of ours | The caller sends `headers=ObservabilityRepository.trace_headers()`; the called service calls `ObservabilityRepository.instrument_app(app)` in `main.py`, right after `app = FastAPI(...)` — only when no outside caller reaches that app |

## SECTION 8: CONFIGURATION

> Why: the decisions behind the data — every run, full content, no versions — hold only if no environment can sample or hide them.

- `.env.example` of every service lists `LANGSMITH_API_KEY`, `LANGSMITH_ENDPOINT` and `LANGSMITH_PROJECT=<service>-<env>`.
- Tracing is on unless `LANGSMITH_TRACING` is `false`.
- Sampling rate `1.0` and no hiding of inputs, outputs or metadata are fixed in code, in `TracingRepository` — never switched by env.
- No version metadata or tag.

## Forbidden

- No import of `TracingRepository` or `langsmith` outside the observability repositories.
- No STARTING / FINISHED log lines, and no log line for an error.
- No decorator on a helper or on an endless loop; no decorator above `@staticmethod`.
- No `except` body other than `ObservabilityRepository.record_error(err)`.
- No retry inside one decorated call; no attempt recorded as a run event.
- No secret, image bytes or base64 passed into or out of a decorated function.
- No `executor.submit`, queue push or HTTP call to another service of ours that skips its propagation call; no `instrument_app` on an app an outside caller reaches.
- No `LANGSMITH_TRACING_SAMPLING_RATE` or `LANGSMITH_HIDE_*` in any `.env`, no version metadata.

## REVIEW CHECKLIST

- [ ] Business code imports only `ObservabilityRepository` (Section 1)
- [ ] Decorator on every orchestrator / flow / `run_*` / repository method, on no helper, under `@staticmethod` (Section 2)
- [ ] Every `except` is exactly `ObservabilityRepository.record_error(err)`; no start/end or error log lines (Section 3)
- [ ] Every retry attempt is its own decorated call (Section 4)
- [ ] Dashboard facts via `set_attributes`; empty results write `result.count`; safe defaults write `fallback.used` (Section 5)
- [ ] `run_<agent>` calls `record_agent_outcome` inside its `conversation` block; agent code writes `agent.step`, `agent.route`, `agent.context_truncated` (Section 5)
- [ ] No secret, image bytes or base64 through a decorated function (Section 6)
- [ ] Every thread, queue and HTTP call between our services uses its propagation call; `instrument_app` only where no outside caller reaches (Section 7)
- [ ] `.env.example` carries the three `LANGSMITH_*` connection variables and no sampling or hiding switch; tracing is off only when `LANGSMITH_TRACING` is `false` (Section 8)
