---
paths:
  - "**/src/*.py"
  - "**/src/**/*.py"
  - "**/main.py"
---

# Phase 4 — Observability (Spans & Logs)

> Hardened → [`05-error-and-logging.md`](05-error-and-logging.md) | Repository internals → [`12-repositories.md`](12-repositories.md) Section E
> **Scope:** how code calls `ObservabilityRepository` — the decorator, errors, filterable facts, context propagation and configuration. The single try/except shape is `05`; how the repositories are built is `12` Section E.

## SECTION 1: ONE ENTRY POINT

> Why: a change to the log schema, the span content or the backend must touch the observability repositories only — never a call site.

- Business code imports only `ObservabilityRepository`. It never imports `TracingRepository`, `LoggingRepository` or `opentelemetry`.
- New code uses `@ObservabilityRepository.trace` and `ObservabilityRepository.record_error`. `log_event` exists only for code written
  before this rule; a file a change touches moves to the decorator ([`00-overview.md`](00-overview.md) Enforcement).

## SECTION 2: THE DECORATOR GOES ON BOUNDARIES ONLY

> Why: every decorated call stores its full input and output. On a helper the same `state` is stored again and again, and the trace fills with spans no dashboard reads.

- `@ObservabilityRepository.trace` goes on: the orchestrator and every `<flow_name>_flow`, every service entry point `run_<feature_name>`, every agent entry point `run_<agent>`, every agent node, every repository method.
- Never on a helper. Its time is counted in the parent span; its exception reaches the parent's `except`, and the stack trace names the line.
- Never on a function that loops forever — a span is exported only when it ends. Decorate the per-message callback instead (Section 7).
- Under `@staticmethod`, never above it:

```python
@staticmethod
@ObservabilityRepository.trace
def push_to_queue(state: dict) -> None:
```

## SECTION 3: ERRORS — ONE CALL IN THE EXCEPT

> Why: the exception must be recorded exactly once, at the level that owns the operation, with its stack trace — and the span must show it failed.

- A decorated function keeps its single `try/except Exception` (`05` Section 1). The `except` body is exactly one call: `ObservabilityRepository.record_error(err)`.
- `record_error` marks the current span `ERROR` with `error.type` and writes the exception once, as one JSON log line with `exception.type`,
  `exception.message`, `exception.stacktrace`, `trace_id` and `span_id`.
- An exception that escapes a decorated function marks its span `ERROR` on the way out. It is logged once, by the `except` that catches it.
- No log line at the start or end of a function — the span already holds start, end, duration, status, input and output.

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

## SECTION 4: RETRY — EVERY ATTEMPT IS ITS OWN SPAN

> Why: a retry that finally succeeds hides the first failure. Every failed attempt must show as an error, even when the result came out right.

- A retry in our code is a new call of the decorated function, so every attempt is its own span. A failed attempt shows `ERROR`: through `record_error` when it caught an exception, through
  `record_attempt_failure()` — `error.type=repository_failed`, no log line — when a repository it called returned `None`.
- Never retry inside one decorated call, and never record an attempt as a span event.
- A retry inside a library or another service is out of scope.

## SECTION 5: FILTERABLE FACTS — `set_attributes`

> Why: a dashboard filters and groups only by separate, short span attributes. A value buried inside the input/output JSON can be read, never aggregated.

- Anything a dashboard filters or groups by is written with `ObservabilityRepository.set_attributes({...})`, inside the decorated function.
- Keys are written without the prefix; the repository adds `ai_service.` (`{"result.count": 0}` → `ai_service.result.count`).
- One key always carries one type — a count is always an int.
- A result of nothing writes its count, so "nothing to do" reads apart from "failed to find" (`05` Section 3): `{"result.count": 0}`.
- A safe default that was returned writes why: `{"fallback.used": True, "fallback.reason": "..."}`.
- `run_<agent>` reports the run's outcome: `ObservabilityRepository.record_agent_outcome(<stop_reason>, <failed_node>, <attempts>)`. The agent's root span
  receives it when the response starts — `agent.stop_reason=error` when `run_<agent>` never reported. The root always carries `agent.stop_reason` — one of
  `completed`, `max_steps`, `error`, `guardrail`, `handoff` — and `agent.tool_errors`; any value but `completed` also carries `agent.failed_node`,
  `agent.attempts` and `agent.error_type` (the last `error.type` recorded in the run) and marks the root span and the `run_<agent>` span `ERROR`.
  Reaching max steps is not success.
- Every agent route is listed in `AGENT_ROUTES` in `conts.py` (path → agent name). `instrument_app` marks its root span with
  `gen_ai.operation.name=invoke_agent` and `gen_ai.agent.name`.
- `run_<agent>` writes the run's input and final answer on that root span: `ObservabilityRepository.record_agent_io(<input>, <answer>)`.
- Agent code writes, in addition: `{"agent.step": <int>}` on every LLM and tool call inside its loop, `{"agent.route": "<branch>"}`
  on the router's span, and `{"agent.context_truncated": True}` on an LLM call whose history was trimmed. The router's span is the one LangChain's
  instrumentor opens for the routing function; the routing function carries no decorator.

## SECTION 6: WHAT A DECORATED FUNCTION NEVER CARRIES

> Why: the decorator stores every argument and the return value, in full, with no filter. Whatever passes through a decorated function lands in OpenSearch.

- A secret (API key, password, token, connection string) is never an argument or a return value of a decorated function. The repository reads it from env as a class-level attribute.
- An image or a file travels as a reference (path, URL, object key), never as bytes or base64 — one huge value makes the collector reject the whole batch of spans.

## SECTION 7: CONTEXT PROPAGATION — ONE CALL PER BOUNDARY

> Why: a span finds its parent through the current context. Work that crosses a thread, a queue or a process without that context starts a new, orphaned trace.

| Boundary | Call |
|---|---|
| FastAPI app | `ObservabilityRepository.instrument_app(app)` in `main.py`, right after `app = FastAPI(...)` |
| Agent conversation | `with ObservabilityRepository.conversation(conversation_id):` in `run_<agent>` ([`20-agents.md`](20-agents.md) Section 1) — an opaque id only, since baggage reaches external providers too |
| Work on a thread | `ObservabilityRepository.submit_with_context(executor, function, *args)` — never `executor.submit(...)` |
| Queue — producer | `payload = ObservabilityRepository.inject_trace_context(payload)` before pushing |
| Queue — consumer | `with ObservabilityRepository.continue_trace(message): callback(message)` — the callback is decorated |
| Child process | `subprocess.run(command, env=ObservabilityRepository.subprocess_env())` |

## SECTION 8: CONFIGURATION

> Why: the decisions behind the data — keep everything, truncate nothing, no versions — hold only if no environment can switch them off.

- `.env.example` of every service lists `OTEL_SERVICE_NAME`, `OTEL_EXPORTER_OTLP_ENDPOINT` and `OTEL_RESOURCE_ATTRIBUTES=deployment.environment.name=<env>`.
- `OTEL_ATTRIBUTE_VALUE_LENGTH_LIMIT` is never set — input, output and LLM content are stored in full.
- No `service.version` or other version attribute.
- The sampler (`always_on`) and GenAI content capture are fixed in code, in `TracingRepository` and `config.py` — never switched by env.

## Forbidden

- No import of `TracingRepository`, `LoggingRepository` or `opentelemetry` outside the observability repositories.
- No `log_event` in new code. No STARTING / FINISHED log lines.
- No decorator on a helper or on an endless loop; no decorator above `@staticmethod`.
- No `except` body other than `ObservabilityRepository.record_error(err)`.
- No retry inside one decorated call; no attempt recorded as a span event.
- No secret, image bytes or base64 passed into or out of a decorated function.
- No `executor.submit`, queue push or `subprocess.run` that skips its propagation call.
- No `OTEL_ATTRIBUTE_VALUE_LENGTH_LIMIT`, no version attribute, no sampler or content switch in env.

## REVIEW CHECKLIST

- [ ] Business code imports only `ObservabilityRepository`; new code has no `log_event` (Section 1)
- [ ] Decorator on every orchestrator / flow / `run_*` / repository method, on no helper, under `@staticmethod` (Section 2)
- [ ] Every `except` is exactly `ObservabilityRepository.record_error(err)`; no start/end log lines (Section 3)
- [ ] Every retry attempt is its own decorated call (Section 4)
- [ ] Dashboard facts via `set_attributes`; empty results write `result.count`; safe defaults write `fallback.used` (Section 5)
- [ ] `run_<agent>` calls `record_agent_outcome`; agent code writes `agent.step`, `agent.route`, `agent.context_truncated` (Section 5)
- [ ] Every agent route is in `AGENT_ROUTES`; `run_<agent>` calls `record_agent_io` (Section 5)
- [ ] No secret, image bytes or base64 through a decorated function (Section 6)
- [ ] Every thread, queue, child process and FastAPI app uses its propagation call (Section 7)
- [ ] `.env.example` carries the three `OTEL_*` variables and no length limit or version (Section 8)
