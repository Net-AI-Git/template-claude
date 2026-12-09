---
paths:
  - "**/observability_audit/**/*"
---

# observability_audit/ — Audit Tool Standards

> A hand-run tool inside a service root, outside its `src/`: pulls runs from LangSmith with a filter expression into local files.
> **Scope:** which file holds what, and how the tool reaches LangSmith. How the service itself is built is decided by `02`–`21`, which do not govern this directory.

## SECTION 1: QUERY INTENT IN ONE FILE, A FROZEN CLIENT

> Why: the client is the one tested path to LangSmith. A filter or project added inside it silently changes every later pull, so a
> file pulled while debugging answers a different question than the one written in `run_audit.py`.

- Edit only `run_audit.py`: `RUNS_FILTER` holds the LangSmith filter expression, and the time window and run selection sit beside it.
  Run it from inside the directory: `uv run python run_audit.py`.
- `run_audit.py` always scopes the pull to the project read from the service's `.env` (`LANGSMITH_PROJECT`).
- `observability_audit_client.py` is frozen and query-agnostic. Its only entry point is `pull_audit_runs(filter_expression)`: it sends the
  filter verbatim through the SDK's runs resource (`client.runs`), never `list_runs`, and returns the written file path, or `None` on failure.
- Connection settings come from the service's `.env`: `LANGSMITH_API_KEY`, `LANGSMITH_ENDPOINT`.

## SECTION 2: STANDALONE, NON-OVERWRITING OUTPUT

> Why: an audit file is the record of what the backend held at pull time. Overwriting it loses that record; committing it leaks it.

- Every pull writes a new `audit_log/audit_<YYYYMMDD_HHMMSS>.json`; earlier pulls stay.
- `audit_log/` is git-ignored except `.gitkeep`.
- The tool stays standalone: nothing in the service's `src/` imports it, and it imports nothing from `src/`.

## Forbidden in this directory

- No filter, project or time logic in `observability_audit_client.py`.
- No change to the timestamped, non-overwriting write in `write_audit_file`.
- No import between this directory and the service's `src/`.
- No committed file under `audit_log/` except `.gitkeep`.
- No hard-coded endpoint, API key or project.

## REVIEW CHECKLIST

- [ ] Query intent lives only in `run_audit.py`; the project is read from `.env` (Section 1)
- [ ] `observability_audit_client.py` stays query-agnostic; `pull_audit_runs(filter_expression)` is its only entry point (Section 1)
- [ ] Connection settings come from the service's `.env` (Section 1)
- [ ] Each pull writes a new timestamped file; `audit_log/` is git-ignored except `.gitkeep` (Section 2)
- [ ] No import between this directory and `src/` (Section 2)
