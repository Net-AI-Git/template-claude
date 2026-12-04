---
paths:
  - "**/src/tools/**/*"
---

# tools/ — MCP Boundary Standards

> The service's second boundary, beside `routes/`: each tool exposes one service entry point to agents over MCP.
> **Scope:** the MCP server, its tools, their descriptions and results. Where logic lives is [`03-code-layout.md`](03-code-layout.md); how `main.py` serves `/mcp` is [`02-service-shape.md`](02-service-shape.md).

## SECTION 1: THE SERVER

> Why one SDK and one transport: the official SDK v2 is the surface that tracks the protocol. Code written against `mcp.server.fastmcp` does not import on v2, and the HTTP+SSE transport is Deprecated in spec 2026-07-28.

- One server per service, in `tools/mcp_tools.py`: `mcp = MCPServer("<service_name>")`, imported `from mcp.server import MCPServer`. Every tool of the service is registered in that file with `@mcp.tool()`.
- Transport is Streamable HTTP only, mounted at `/mcp` by `main.py`.
- The server is stateless. A tool that creates server-side data (a session, a working set) returns an opaque handle (`str(uuid4())`); every later tool that uses that data takes the handle as an argument.

## SECTION 2: THE TOOL HANDLER — A THIN SHIM

> Why: the agent and the HTTP client must reach the same logic. A rule that lives in a tool handler is a rule the route does not enforce.

- A handler builds `state` from its arguments, calls exactly one service or agent entry point, and returns its result.
- The function name is the tool name: `<verb>_<object>`, named per [`03-code-layout.md`](03-code-layout.md) Section 2.
- Every parameter is typed as `Annotated[<type>, Field(description=...)]`. The description states the format and an example value. Parameter names are unambiguous — `image_id`, not `id`.
- The return type is a Pydantic model from `schemas/tool_results.py`; every field of it carries `Field(description=...)`. The SDK publishes it as the tool's output schema and validates every result against it.
- Every tool declares all four behavior hints: `@mcp.tool(annotations=ToolAnnotations(read_only_hint=..., destructive_hint=..., idempotent_hint=..., open_world_hint=...))`, imported `from mcp.types import ToolAnnotations`.

## SECTION 3: THE DESCRIPTION

> Why: the model chooses a tool, and fills its arguments, from the name, the description and the parameter descriptions alone. Anything the model must know and the description does not say, the model guesses.

- The handler's docstring is the tool description — the one exception to [`04-code-quality.md`](04-code-quality.md) Section 5.
- The description states, in this order:
  1. What the tool does.
  2. When to use it — and when not to.
  3. Its special rules and limits.
  4. Its dependencies on other tools: which tool must run first, and which tool returns the IDs it accepts.
  5. Its side effects: what it writes or changes — or that it is read-only.
- A tool that creates a handle states how long the handle stays valid.

## SECTION 4: WHAT A TOOL RETURNS

> Why: every returned token enters the model's context, and a failure that returns a normal-looking result reads to the model as a real answer.

- Return only the fields the model needs for its next decision or its next call. Resolve internal IDs to names unless a later call needs the ID.
- A tool that can return many items takes a `limit` parameter with a default, and pages beyond it.
- On failure, the service raises `ToolError` with an actionable message: what was wrong and what a valid input looks like ([`05-error-and-logging.md`](05-error-and-logging.md) Section 4).

## SECTION 5: THE TOOL SET

> Why: more tools are not better tools. Overlapping tools make the model pick between near-duplicates, and an endpoint-per-tool set makes it chain calls a single tool could do.

- One tool per task an agent performs, not per endpoint — a multi-step workflow is one tool.
- Every tool has one distinct purpose. Two tools never overlap.
- Prefer a targeted search over a list-everything tool.

## Forbidden in this directory

- No `mcp.server.fastmcp`, no low-level `Server`, no standalone `fastmcp`, no hand-written JSON schemas.
- No SSE or stdio transport.
- No business logic and no `try/except` in a handler.
- No per-connection server-side data.
- No success-shaped result on failure — no `{"success": False, ...}`, no empty result standing in for an error.

## REVIEW CHECKLIST

- [ ] One `MCPServer` in `tools/mcp_tools.py`, SDK v2 import, Streamable HTTP at `/mcp` (Section 1)
- [ ] State, if any, travels as an explicit handle argument (Section 1)
- [ ] Each handler: `state` → one service or agent entry point → return (Section 2)
- [ ] Every parameter and every result field has `Field(description=...)`; return type is a model from `schemas/tool_results.py` (Section 2)
- [ ] All four `ToolAnnotations` hints set explicitly (Section 2)
- [ ] Docstring states what, when, rules and limits, dependencies on other tools, side effects — in that order (Section 3)
- [ ] Results carry only what the model needs; large results take `limit` (Section 4)
- [ ] Failures raise `ToolError` with an actionable message (Section 4)
- [ ] No overlapping tools; no endpoint-per-tool set (Section 5)
