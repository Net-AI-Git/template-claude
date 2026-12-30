---
paths:
  - "**/src/repositories/**/*"
---

# repositories/ — Layer Standards

> Which file an artifact goes in, where SQL lives and how `state` travels are
> [`03-code-layout.md`](03-code-layout.md) Sections 1, 3 and 4. The `try/except` shape is
> [`05-error-and-logging.md`](05-error-and-logging.md), and every observability call is [`06-observability.md`](06-observability.md). This file carries only what is true of
> the repository layer and of nowhere else.

## Purpose
All external-system access. Every external system has a repository file of its own, and two systems are **never mixed** in one file.
The file is added when the first feature needs the system, without asking the user. Observability alone is split, into three files (Section E).

If a feature needs DB + LLM, the **service** coordinates between them — never the repositories
themselves.

---

## SECTION A — DB (`db_repository.py`)
- Single class `DbRepository`, engine as a class-level attribute. All methods `@staticmethod`.
- Methods grouped by feature, new features appended at the bottom. Each method handles its own connection and commit.
- Imports: `os`, `dotenv`, `sqlalchemy` (`create_engine`, `text`, `Engine`), `ObservabilityRepository`.

## SECTION B — LLM (`llm_repository.py`)
- One per service, shared by every feature. Class name `LlmRepository`. The LLM client as a class-level attribute — no factory, no dataclass, no `lru_cache`. All methods `@staticmethod`.
- `chat_model` is a class-level LangChain chat model built once, with the provider, model and parameters of D.1. `run_agent` builds `create_agent` with it; nothing else builds a chat model.
- Two generic call paths, nothing else: `run_prompt(feature_name, user_content, response_model, state)` for a single model call, and `run_agent(feature_name, user_content, tools, max_tool_calls, response_model, state)` for an agent step where the model picks its own tools — it builds `create_agent` with `chat_model`, `ToolCallLimitMiddleware(run_limit=max_tool_calls, exit_behavior="error")` and the middleware that writes `agent.step` on every model and tool call and passes each tool result's status to `record_tool_status`, and runs it with `config={"run_name": feature_name}`. Reaching the limit fails the call. Each loads `prompts/<feature_name>.yaml`, uses `chat_model` and returns the parsed `<ResponseModel>`. A feature adds a prompt file and a response model — never a method or a repository.
- Model parameters, message structure and response parsing are Section D. Canonical shape: [`reference/llm_repository.py`](reference/llm_repository.py), with [`reference/llm_conts.py`](reference/llm_conts.py) merged into the service's `conts.py`.

## SECTION C — General (every repository)
- **Duplication across repositories is correct.** Each owns its own client, engine or session, and the logic lives directly in its methods. Never factor a shared caller, base class or dataclass out of two repositories — simplicity beats DRY at this layer.
- HTTP calls use `httpx` — `httpx.AsyncClient` in async code. Never `requests` in async code: it blocks every request the service is serving until it returns.
- Every TLS connection to another system verifies the certificate. For an internal or self-signed one, the client trusts a CA file whose path is read from env. Verification is never turned off.

---

---

## SECTION D — The LLM Call (`LlmRepository.run_prompt`, `LlmRepository.run_agent`)

### D.1 — Loading and Parameters
- Both load `prompts/<feature_name>.yaml` with `yaml.safe_load`. `run_prompt` passes `system_prompt` into the `messages` list; `run_agent` passes it as `create_agent(..., system_prompt=...)`.
- The model parameters are the constants `LLM_TEMPERATURE` and `LLM_SEED` in `conts.py`, used once, where `chat_model` is built — never in a call. The model name comes from `os.getenv()`.
- `LLM_TEMPERATURE` is `0.3` unless the user states another value, and `LLM_SEED` is always `42`. `top_p` is not used.
- Every call goes to the one provider and model the service is configured with — no fallback or routing to another provider or model.

### D.2 — Message Structure
- Use the exact list-of-objects format:
  ```python
  messages=[
      {"role": "system", "content": [{"type": "text", "text": "...prompt text..."}]},
      {"role": "user",   "content": [{"type": "text", "text": f"PROVIDED_OBJECT:\n{user_input}"}]},
  ]
  ```
- Never use the shorthand `"content": "string"` form.
- Multiple inputs → multiple `content` objects inside **one** user message, not multiple user messages.

### D.3 — Response Parsing
- Both request structured output with `<ResponseModel>` as the response format (`response_format=` for `run_agent`) and return the parsed `<ResponseModel>` the client gives back. Never `json.loads` of raw response text.
- Plain-text responses: return the message text from the same call, as-is, no parsing.

---

## SECTION E — Observability (`observability_repository.py`, `tracing_repository.py`, `logging_repository.py`)
- Canonical implementation: [`reference/observability_repository.py`](reference/observability_repository.py) · [`reference/tracing_repository.py`](reference/tracing_repository.py) · [`reference/logging_repository.py`](reference/logging_repository.py), with [`reference/observability_conts.py`](reference/observability_conts.py) and [`reference/observability_config.py`](reference/observability_config.py) merged into the service's `conts.py` and `config.py`.
- Code calls only `ObservabilityRepository` ([`06-observability.md`](06-observability.md) Section 1). `TracingRepository` and `LoggingRepository`
  are called by `ObservabilityRepository` and nothing else; `LoggingRepository` reads `TracingRepository.exception_type_name` only.
- `TracingRepository` holds the OTel bootstrap as class-level attributes: `TracerProvider` with the `ALWAYS_ON` sampler, `BaggageSpanProcessor`
  limited to `gen_ai.conversation.id`, `BatchSpanProcessor` with the OTLP exporter, `MeterProvider` with `PeriodicExportingMetricReader` over a
  stdout `ConsoleMetricExporter` that writes each data point as one flat JSON line — set before the instrumentors run — and one instrumentor per
  installed library in `INSTRUMENTED_LIBRARIES`. MCP has none there — the MCP SDK emits its own client and server spans; its HTTP calls go through `httpx2`, which needs its own entry.
  Right after the instrumentors run, it `unwrap`s (`opentelemetry.instrumentation.utils`) every hook in `AGENT_MIDDLEWARE_HOOKS` on `AGENT_MIDDLEWARE_CLASS_PATH`,
  so `create_agent` adds a graph node only for a hook a middleware overrides. It also `unwrap`s `create_agent` at every path in `CREATE_AGENT_PATHS`.
- `LoggingRepository` holds the logging bootstrap as class-level attributes: `structlog` configured over the standard library, and one stdout handler on the root logger with a `structlog.stdlib.ProcessorFormatter` that renders every record — the service's and every library's — as the same JSON line, plus the app-or-library-warning filter.
- Each method business code calls (`record_error`, `log_event`, `set_attributes`, `record_agent_io`, `record_agent_outcome`, `record_attempt_failure`, `record_tool_status`) and each recording step of the decorator (`record_input`, `record_output`)
  and each FastAPI hook (`mark_agent_root`, `write_agent_outcome`) owns one try/except; everything else is a helper without one. A telemetry failure is written as a WARNING log line, never raised.
- Backend queries: one `@staticmethod` per question, the query text inside the method, added together with its first caller. No method receives query text from its caller.
- Constants live in `conts.py`; the service name and content capture come from `config.py`.

---

## SECTION F — MCP client (`mcp_repository.py`)
- Single class `McpRepository`. `load_tools()` returns the LangChain tools of the configured MCP servers through `langchain.mcp.MCPAdapter`
  (`langchain[mcp]`, exact version pinned — the namespace is beta). Server URLs come from env. Each returned tool opens its own session per call. Canonical shape: [`reference/mcp_repository.py`](reference/mcp_repository.py).
- A tool failure reaches the model as `ToolMessage(status="error")` carrying the server's `ToolError` text ([`19-tools.md`](19-tools.md) Section 4).

## SECTION G — Checkpoints (`checkpoint_repository.py`)
- Single class `CheckpointRepository`. `saver` is a class-level `PostgresSaver` (`langgraph-checkpoint-postgres`) over a `ConnectionPool` built with
  `kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row}`; the connection string comes from env. Canonical shape: [`reference/checkpoint_repository.py`](reference/checkpoint_repository.py).

---

## Forbidden in this directory
- No cross-mixing: the DB file has no LLM code; the LLM file has no SQL.
- No business logic anywhere in this directory — no threshold comparison, no conditional derivation, no data transformation. The service computes the value; the repository moves it in or out ready-made.
- No `name=` on `create_agent`.
