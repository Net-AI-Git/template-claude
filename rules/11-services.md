---
paths:
  - "**/src/services/**/*"
---

# services/ — Layer Standards

> The file name, the entry-point contract and the `state` flow are
> [`03-code-layout.md`](03-code-layout.md) Sections 1, 4 and 5. Error handling and safe defaults are
> [`05-error-and-logging.md`](05-error-and-logging.md). This file carries only what is true of the
> service layer and of nowhere else.

## Purpose
Business-flow orchestration. Each file owns one feature end-to-end. A service coordinates repositories
and never reaches an external system itself.

## Forbidden in this directory
- No client, engine or session construction of its own — no LLM client, no SQLAlchemy engine, no `requests` session. Every external system is reached through its repository.
