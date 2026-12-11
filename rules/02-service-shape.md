# Phase 0b — Service Shape (applies to every service root)

> A **service root** is any directory with a `Dockerfile` at its root, at any depth below the shared root; a file belongs to the nearest such ancestor. This file states what is true of every one of
> them. What is true of *one* service — its name, what it does, which layers it actually uses — lives in
> that service's own `CLAUDE.md`, which the team owns and edits.

## What a service root is

One deployable microservice, built to the shared template. Self-contained: nothing in it imports from
a sibling service, and nothing in it is imported by one. Shared code comes only from a shared library. Each service owns its own copy of every file
under it — never edit one service expecting the change to reach another, and never assume two services
still match.

- **Find the service root before writing any file:** walk up from the file's path to the first directory that has a `Dockerfile`
  at its root. That directory is the service root, whatever its name and however deep it sits — in a monorepo, services sit at any
  depth, and a directory with its own `Dockerfile` inside another service is a service root of its own.

## Layout — the same tree in every service root

> Why one tree: anyone who opens any service finds the same thing in the same place, and a path alone tells a reviewer whether a
> file sits where it belongs. The tree is the map; the rule named on each line owns what goes inside.

```
<service root>/                ← the nearest directory above the file that has a Dockerfile
├── Dockerfile                 ← image build — 21-docker.md
├── .dockerignore              ← 21-docker.md
├── main.py                    ← builds the app — Shape below
├── pyproject.toml             ← dependencies, changed only through `uv add` / `uv remove`
├── uv.lock                    ← committed; written by uv only
├── alembic.ini                ← only in a service that owns tables
├── alembic/versions/          ← one migration per table change
├── .env.example               ← every env var the service reads, with placeholder values
├── .env                       ← local copy of .env.example — never committed
├── .gitignore
├── CLAUDE.md                  ← service identity card, owned by the team
├── README.md
├── static/                    ← vendored third-party assets — Forbidden below
├── src/                       ← the application package — 10-src-package.md
│   ├── __init__.py
│   ├── config.py · conts.py · dependencies.py
│   ├── routes/                ← api.py + one file per area — 13-routes.md
│   ├── services/              ← <feature_name>_service.py — 11-services.md
│   ├── repositories/          ← <moving_part>_repository.py — 12-repositories.md
│   ├── schemas/               ← api.py · llm_responses.py · db_rows.py · tool_results.py · agent_states.py — 14-schemas.md
│   ├── prompts/               ← <feature_name>.yaml — 16-prompts.md
│   ├── tools/                 ← mcp_tools.py — 19-tools.md
│   ├── agents/                ← <agent>_graph.py · <agent>_nodes.py — 20-agents.md
│   └── data/                  ← read-only fixtures and samples — 15-data.md
└── tests/                     ← one <test_name>/ per scenario — 17-tests.md
```

- A service keeps only the directories and layers it uses: one that never calls a DB or Redis deletes those repositories. A deleted
  layer's rules apply again the moment it is added back.
- A service that owns tables changes them only through a migration in `alembic/versions/`. When code in a directory the tree
  does not name keeps ORM models of those tables, the same change updates them to match.
- Every directory under `src/` is a Python package: it carries an `__init__.py`, and code inside `src/` imports across it with
  relative imports (`from ..schemas.api import Response`).
- **A file goes where the tree puts it.** When its directory does not exist in this service root yet, create it — under `src/`
  together with its `__init__.py` — then write the file there. Never place the file somewhere else because the directory is missing.
- A directory the tree does not name needs asking first — the tree is the contract.

## Shape — every service is FastAPI

- **FastAPI** — `main.py` builds the app and includes the routers from `src/routes/`. Served with
  `uv run uvicorn main:app`. Keeps `static/`.
- A service that exposes MCP tools mounts them in `main.py`: `app.mount("/mcp", mcp.streamable_http_app(streamable_http_path="/", transport_security=...))`,
  and enters `mcp.session_manager.run()` in the FastAPI app's lifespan — a mounted app's own lifespan never runs.
- A service that has agents calls `CheckpointRepository.saver.setup()` once in the same lifespan.
- `transport_security` is `TransportSecuritySettings(allowed_hosts=...)` (`mcp.server.transport_security`), the hosts read from the
  `MCP_ALLOWED_HOSTS` env var. The default allowlist is localhost only — without it a deployed service answers every request with `421`.

## Forbidden in a service root

- No `docs/`, `plans/`, `postman/`, `evaluations/`, `notebooks/`, `scripts/`,
  `tests/tmp/` — those are shared and live under the shared root.
- No Compose file. One Compose file at the shared root runs every service together, for local development only.
- No imports from a sibling service. Code two services need lives in a shared library — a directory with `src/` and no `Dockerfile` in it or in any ancestor.
- `.env` is copied from `.env.example` and filled locally. Never committed.
- `static/` holds third-party assets kept for offline / air-gapped environments. Replace the whole file
  when upgrading — never hand-edit minified vendor code.
