---
paths:
  - "**/src/data/**/*"
  - "evaluations/**/*"
  - "*/evaluations/**/*"
---

# data/ — Directory Standards

## Purpose
Local fixtures, sample documents, and static datasets used for **manual testing, development, and as large fixtures shared by several tests**.

## Coding Rules (specific to this directory)
- Treat as **read-only at runtime**.
- A large fixture shared by several tests lives here and the tests import it; a fixture used by one test stays in that test's own directory.
- Sample documents are anonymized before they land here — real identifiers are replaced, not just hidden.
- New large binaries → check size before committing. Prefer `.gitignore` + a download script over committing > 1 MB blobs.
