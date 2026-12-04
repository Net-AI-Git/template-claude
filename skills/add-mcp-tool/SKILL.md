---
name: add-mcp-tool
description: Adds one MCP tool to a service root per `19-tools.md` — the `@mcp.tool()` handler in `tools/mcp_tools.py`, its result model in `schemas/tool_results.py`, the `ToolError` path in the service entry point it exposes, and the `/mcp` mount in `main.py` when the service has none — then prints the schema the SDK builds for it. Use when the user asks to add, expose, or create an MCP tool, or to make a service or agent entry point callable by an agent (typical phrasing — "add a tool", "expose X as an MCP tool", "new MCP tool for ...", "תוסיף tool").
---

# add-mcp-tool

## Purpose
Expose one existing service or agent entry point to agents as one MCP tool that passes the `19-tools.md` checklist. The skill writes the boundary, not the logic: it refuses to put business logic in a handler or to add a tool that overlaps one already registered.

## Required Input
- The service root — the nearest ancestor with a `Dockerfile`. Derive it from the entry point's path; two candidates → ask.
- The entry point the tool exposes: `run_<feature_name>` or `run_<agent>`. Missing → ask. It does not exist yet → write it first per `01-teach-lesson.md` Section 2, row "New feature".
- The tool name, `<verb>_<object>` (`03-code-layout.md` Section 2). Derive it from the entry point; state it in one line before writing.

## Procedure

### Step 1 — Complete the read list
Read `01-teach-lesson.md` Section 2 rows "MCP tool" and "Pydantic schema", plus `06-observability.md` Section 2 and `10-src-package.md`, when not already in context.

### Step 2 — Check for overlap
Read `tools/mcp_tools.py` if it exists. A registered tool with the same name or an overlapping purpose (`19-tools.md` Section 5) → name it, ask, stop. Most rejected additions end here.

### Step 3 — Make sure the server is served
- No `tools/mcp_tools.py` → create it with this header:
  ```python
  from typing import Annotated

  from mcp.server import MCPServer
  from mcp.types import ToolAnnotations
  from pydantic import Field

  from ..config import SERVICE_NAME

  mcp = MCPServer(SERVICE_NAME)
  ```
- `main.py` lacks the mount → add both parts per `02-service-shape.md`:
  ```python
  @asynccontextmanager
  async def lifespan(app: FastAPI) -> AsyncIterator[None]:
      async with mcp.session_manager.run():
          yield

  app.mount("/mcp", mcp.streamable_http_app(streamable_http_path="/", transport_security=TransportSecuritySettings(allowed_hosts=MCP_ALLOWED_HOSTS)))
  ```
- `MCP_ALLOWED_HOSTS` missing → add it to `config.py` (`os.getenv("MCP_ALLOWED_HOSTS").split(",")`) and to `.env.example` as `MCP_ALLOWED_HOSTS=127.0.0.1:*,localhost:*`.

### Step 4 — Write the result model
Append to `schemas/tool_results.py` — only the fields the model needs next (`19-tools.md` Section 4):
```python
class <ToolResult>(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    <field_name>: <type> = Field(description="<what it holds>, for example <value>. <what the model does with it next>.")
```

### Step 5 — Give the entry point its `ToolError` path
Add the message to `conts.py`, then make the entry point return the result model and raise on failure (`05-error-and-logging.md` Section 4):
```python
<TOOL_NAME>_ERROR_MESSAGE = "<tool_name> failed: {error}. <what a valid input looks like, with an example>."
```
```python
from mcp.server.mcpserver.exceptions import ToolError

@ObservabilityRepository.trace
def run_<feature_name>(state: dict) -> <ToolResult>:
    try:
        <tool_result> = <ToolResult>(...)
    except Exception as err:
        ObservabilityRepository.record_error(err)
        raise ToolError(<TOOL_NAME>_ERROR_MESSAGE.format(error=err)) from err
    return <tool_result>
```

### Step 6 — Write the handler
Append to `tools/mcp_tools.py`. Draft the four hints and the five docstring parts from the entry point's code and the sibling tools; ask only for a part neither decides.
```python
@mcp.tool(annotations=ToolAnnotations(read_only_hint=<bool>, destructive_hint=<bool>, idempotent_hint=<bool>, open_world_hint=<bool>))
def <tool_name>(<param_name>: Annotated[<type>, Field(description="<what it is and its format>, for example <value>.")]) -> <ToolResult>:
    """<What the tool does.>

    <When to use it; when not to, naming the tool to use instead.>
    <Its special rules and limits.>
    <Which tool runs first and which tool returns the IDs it accepts — or: Needs no other tool first.>
    <What it writes or changes — or: Read-only: it changes nothing.>
    """
    return run_<feature_name>({"<param_name>": <param_name>})
```

### Step 7 — Print the SDK-built schema
From the service root, with a filled `.env`:
```bash
uv run python -c "import asyncio; from src.tools.mcp_tools import mcp; tool = next(t for t in asyncio.run(mcp.list_tools()) if t.name == '<tool_name>'); print(tool.model_dump_json(indent=2, exclude_none=True))"
```
It must print `description`, an `input_schema` with a `description` on every property, an `output_schema`, and all four `annotations`. An import error or a missing key → fix and run again.

### Step 8 — Report
The changed file paths and the Step 7 output verbatim. Nothing else.

## Gotchas
- FastAPI takes one `lifespan`. A service that already has one gets the `async with mcp.session_manager.run():` added inside it — a second `lifespan` silently replaces the first, and with it `CheckpointRepository.saver.setup()`.
- `streamable_http_app()` without `streamable_http_path="/"` serves the endpoint at `/mcp/mcp`. Clients connect to `/mcp/` with the trailing slash; `/mcp` answers `307`.
- `allowed_hosts` matches the `Host` header exactly or as `host:*`. A bare `localhost` rejects `localhost:8000` with `421`.
- Touching `tool_results.py` brings every model in it into compliance (`00-overview.md` Enforcement) — a model written before `14-schemas.md` lacks `ConfigDict(frozen=True, extra="forbid")`.
- An `async` entry point needs an `async def` handler that returns `await run_<feature_name>(...)`.

## Hard Prohibitions
- NEVER write outside the one service root resolved from Required Input.
- NEVER put business logic, a `try/except`, or a second service call in a handler.
- NEVER create a second `MCPServer`, a hand-written JSON schema, or an SSE or stdio transport.
- NEVER return a success-shaped result on failure — the entry point raises `ToolError`.
- NEVER edit `.env`, a dependency manifest, or a Docker file.
- NEVER report the tool as registered without the Step 7 output.

## When to Ask Instead of Acting
- The entry point is also called by an orchestrator or a route that relies on its safe default → ask whether to switch it to `ToolError` or add a separate entry point for the tool, then stop.
- A registered tool overlaps the new one → ask whether to extend that tool instead, then stop.
- A hint or a docstring part the code and sibling tools do not decide — whether a write is destructive, when not to use the tool → ask, then stop.
- `mcp` is missing from the dependency manifest or pinned below `2` → ask before touching the manifest, then stop.
- The entry point returns many items and has no `limit` parameter (`19-tools.md` Section 4) → ask for the default, then stop.
