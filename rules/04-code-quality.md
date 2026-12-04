---
paths:
  - "**/src/*.py"
  - "**/src/**/*.py"
  - "**/main.py"
  - "**/tests/**/*.py"
---

# Phase 2 — Code Quality

> Phase 1 → [`03-code-layout.md`](03-code-layout.md) | Next → [`05-error-and-logging.md`](05-error-and-logging.md)
> **Scope:** per-function quality — how each function is written. File / layer / placement decisions live in [`03-code-layout.md`](03-code-layout.md) and are NOT restated here.

## SECTION 1: FUNCTION SIZE & SPLITTING

> Why 25 lines, and why *not* fewer: 25 lines is one screen — a reviewer holds the whole function in their head at once. The limit is a ceiling, not a target. Splitting below it trades one readable unit for a call chain the reader must reassemble, which is the more common failure here.

- Every function MUST be **≤ 25 statements**.
- **A multi-line literal counts as one line.** The 25-line limit measures statements, not physical lines — a 24-key dict broken across lines (Section 2) is one statement and must not force a split that has no other reason.
- Split into helpers ONLY when a function exceeds 25 statements. Below it, consolidate: 4×5-line functions that belong together are one 25-line function, and a tiny helper called from one place is inlined.
- **Exception:** sub-functions keeping `run_*` free of business logic are justified even if single-use.

## SECTION 2: FORMATTING

> Why a width cap: a line you have to scroll three screens to read is a line nobody reviews. The old "never break a line" rule optimised for `git diff` and paid for it in unreadable 600-character statements. 160 columns fits a split editor pane.

- **Maximum line width: 150–160 characters.** Hard cap. A statement over it MUST be broken.
- **Every line stays on one line unless it exceeds 160 characters** — signatures, calls, literals, everything. No wrapping below the cap.
- A line over the cap is broken after the last item that fits within 160 characters; the continuation is aligned under the first item and is broken again only if it also exceeds 160. No trailing hanging indent, no scrolling right.
- **No nested calls.** A call whose argument is another service or repository call gets split into two statements with a named intermediate. `x.get(KEY)` accessors stay inline.
- No comment-based headers (`# --- Step 1 ---`) inside functions.

```python
batch_context = {"run_id": state["run_id"], "file_contexts": file_contexts, "statement_lines_count": statement_lines_count, "consumed_email_row_ids": set(),
                 "unmatched_statement_line_ids": unmatched_statement_line_ids}
```

## SECTION 3: VARIABLE HYGIENE

> Why names carry the weight: with no comments (Section 5), the variable name is the only documentation the next reader gets. A single-use intermediate adds a name to track without adding information.

- Every variable name conveys what it holds and why it exists — no single-letter names (`i`, `r`, `e`, `x`).
- Variables declared **close to first use** — not top-of-function blocks.
- No `current_step` tracking variables — stack trace provides failure location.
- A variable is justified when it is used **more than once**, feeds a conditional, **or brings a statement under the 160-character cap or un-nests a call** (Section 2) — width and nesting win. Otherwise inline the value directly in the call.

## SECTION 4: CONTROL FLOW

> Why happy path only: this service runs in a controlled environment with fixed, known inputs, and Phase 3's single try/except already catches anything unexpected and records it as an ERROR event. A defensive check for a case that cannot occur is untestable, untested code that hides the real failure instead of surfacing it.

- No single-line loops or list comprehensions used as statements.
- All `for`/`while` in standard multi-line block format.
- List comprehensions OK only for simple transformations; prefer loops if complex.
- At most 3 levels of nesting inside a function.
- Assume all inputs/outputs are valid. No defensive edge-case code. Happy path only — unexpected failure → top-level try/except (Phase 3) catches it.
- The runtime environment is controlled: file names and structure are fixed and known. Code ONLY for the fixed inputs — never handle cases that cannot occur, never generalize beyond them.

## SECTION 5: MINIMAL CODE

> Why no comments or docstrings, and why type hints on every signature: the whole codebase follows one shape — `state` through every layer, one file per feature, one try/except per function. Names carry the intent, and comments that restate the code go stale silently and start lying to the next reader. A type hint states each parameter's and return value's shape in the signature, where the reader looks first. Every line here is a line someone maintains.

- Write ONLY what is strictly necessary. Every line must justify its existence.
- No premature abstractions (need 2+ use cases). No boilerplate / scaffolding / stubs.
- No comments, no docstrings. Clear naming conveys intent.
- **One exception, and no other:** the docstring of an `@mcp.tool()` handler, which is the tool description sent to the model ([`19-tools.md`](19-tools.md) Section 3).
- Every function signature, in every layer, carries a type hint on every parameter and on the return value. Type hints are allowed anywhere else.
- Type hints use the built-in syntax: `list[str]`, `dict[str, int]`, `str | None` — never `List`, `Dict` or `Optional`.
- No unused return values — if no caller reads the result, use a bare `return` (no value).
- No trivial wrappers: if a function only constructs args (**1–3 lines**) and delegates → inline at call site. **4+ lines** of construction justify a dedicated method. This is the threshold every layer uses. Wrappers are also justified by complex logic (loops, conditionals, multi-step). If a shared method is already decorated → a wrapper around it is not decorated again and adds no `record_error` for the same failure.

## SECTION 6: DATA SAFETY

> Why: a `DELETE` + `INSERT` pair that fails between the two statements leaves the table short of rows that existed before the run. MERGE/UPSERT makes a re-run harmless.

- Never `DELETE` + `INSERT` for idempotent writes — use MERGE/UPSERT or check-then-insert.

## SECTION 7: NO UNEARNED COMPLEXITY

> Why: complexity is paid for once when it is written and forever when it is read, debugged and changed. A mechanism that does not solve a problem this service actually has is not neutral — it is a permanent cost with no return, and it hides the failures that matter behind failures that do not.

- **The simple version is the default.** A more complex mechanism is chosen only when the simple one has been shown to be insufficient — not because it might be later, and not because it is the more interesting solution.
- **Every mechanism justifies itself against a real constraint of this service.** Name the constraint. "It could be slow" is not one; a measured limit is.
- **Complexity is not free at any layer** — concurrency, caching, retries, abstraction layers, configuration switches, generalised helpers. All of it obeys the same test.
- **Example — concurrency.** Parallelism is never the first choice. It earns its place only where a measured latency constraint demands it; otherwise it complicates failure handling, makes the logs interleave, and pushes load at rate-limited external services. Sequential unless there is a stated reason.
- Concurrency that has earned its place runs in an `asyncio.TaskGroup`, each task under `asyncio.timeout(...)` — never `asyncio.gather`.
- **A removed mechanism does not come back without a reason.**

## REVIEW CHECKLIST
- [ ] Every function ≤ 25 statements, multi-line literals counted as one (Section 1)
- [ ] Minimum functions — no unnecessary splitting (Section 1)
- [ ] No line over 160 characters (Section 2)
- [ ] No line broken unless it exceeds 160 characters; each continuation filled up to 160, aligned (Section 2)
- [ ] No nested service/repository calls (Section 2)
- [ ] No comment-header banners inside functions (Section 2)
- [ ] All variables have descriptive, meaningful names — no single-letter (Section 3)
- [ ] Variables close to first use, no single-use intermediates except for width / un-nesting, no `current_step` (Section 3)
- [ ] Loops in multi-line form; comprehensions only for trivial transforms (Section 4)
- [ ] No edge-case / defensive checks (Section 4)
- [ ] Code targets only the fixed, known inputs — no handling of impossible cases, no generalization (Section 4)
- [ ] No comments / docstrings outside the one exception (Section 5)
- [ ] Every parameter and return value of every function signature has a type hint (Section 5)
- [ ] No unused return values — bare `return` if discarded (Section 5)
- [ ] No trivial wrappers (1–3 lines of arg construction → inline), no redundant logging (Section 5)
- [ ] No `DELETE` + `INSERT` for idempotent writes (Section 6)
- [ ] Every mechanism answers a stated constraint of this service — no unearned complexity (Section 7)
- [ ] Sequential unless a named latency constraint says otherwise (Section 7)
- [ ] Phase 1 layout rules already enforced — file placement, layer contracts, `state` flow (see [`03-code-layout.md`](03-code-layout.md))
