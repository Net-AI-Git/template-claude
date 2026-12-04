---
paths:
  - "**/src/*.py"
  - "**/src/**/*.py"
  - "**/main.py"
---

# Phase 3 — Error Handling (Hardening)

> Code generated → [`03-code-layout.md`](03-code-layout.md) | Validated → [`04-code-quality.md`](04-code-quality.md) | Next → [`06-observability.md`](06-observability.md)

## SECTION 1: THE SINGLE TRY/EXCEPT PATTERN

> Why exactly one, at the top of each function: every failure then produces exactly one ERROR event, at the level that owns the operation, with the full stack trace intact. Nested handlers multiply events for a single fault and swallow the frames that identify where it started — which makes a production trace unreadable.

- Every orchestrator, service, repository and agent node function MUST have **exactly one** `try/except Exception` block wrapping all core logic.
  Two exceptions, each owned elsewhere: route handlers have none ([`13-routes.md`](13-routes.md)); the observability repositories follow [`12-repositories.md`](12-repositories.md) Section E.
- No multiple, nested, or try/except inside helpers.
- Structure: try → except → return. What the `except` contains is [`06-observability.md`](06-observability.md) Section 3.
- Catch `Exception` broadly — NOT specific types.
- ALL logic that produces the return value MUST live inside `try` — nothing after the `except` block except the `return`.
- No manual `time.time()` or duration calculations — the span records timing.

## SECTION 2: HELPER FUNCTIONS — NO TRY/EXCEPT
- Internal helpers (`parse_llm_response`, `format_payload`, etc.) have NO try/except.
- Errors bubble up to the caller's single top-level try/except.

## SECTION 3: NO SILENT FAILURES

> Why this is broader than `except`: alerting fires on ERROR events, and the job exits `0` either way. Anything that ends without work done and without a signal is therefore invisible — not degraded, invisible. An exception at least produces a stack trace. The dangerous cases produce a clean, green, empty run, and nobody looks at a green run.

- No `except: pass` or `except: return` — every `except` records the failure ([`06-observability.md`](06-observability.md) Section 3).
- Any failure = entire function fails. No partial execution or recovery.
- **An exception is not the only silent failure.** A query that matched nothing, a filter that removed everything, a lookup that found no rows, a loop whose body never ran, a guard that returned early — none of these raise, and all of them end the work. They are covered by this section.
- **A result of nothing is recorded with the reason it is nothing.** The span must let a reader tell "there was nothing to do" apart from "we failed to find what was there". A count via `set_attributes` is usually enough ([`06-observability.md`](06-observability.md) Section 5); where the distinction is not visible from a count, say which case it was.
- **Never return a safe default that reads as success without recording that the default was used** (`fallback.used`, [`06-observability.md`](06-observability.md) Section 5). The safe default exists so the flow survives (Section 4) — not so the failure disappears.

## SECTION 4: SERVICE ENTRY FUNCTIONS

> Why entry points absorb their failures: the orchestrator runs several independent features per flow. One feature's exception must cost that feature only — it is already logged as ERROR, so the flow continues and the remaining features still complete.

- Service entry-point methods return safe defaults on error (`[]`, `""`, `{}`, `None`) — NEVER re-raise.
- **Exception:** an entry point called from an MCP tool raises `ToolError` with an actionable message instead ([`19-tools.md`](19-tools.md) Section 4).
- Single feature failure MUST NOT crash the entire processing flow.

## REFERENCE EXAMPLES

Two shapes cover every function: one that returns nothing, and one that returns a value.

```python
# Returns nothing — orchestrator or service entry point
@ObservabilityRepository.trace
def perform_main_flow(state: dict) -> None:
    try:
        matched_feature_codes = state.get("matched_feature_codes", [])
        if FEATURE_CODE in matched_feature_codes:
            run_the_feature_action(state)
    except Exception as err:
        ObservabilityRepository.record_error(err)
    return

# Returns a value — the safe default is assigned before the try, so an error returns it untouched
@staticmethod
@ObservabilityRepository.trace
def run_feature(state: dict) -> FeatureNameResponse | None:
    feature_result = None
    try:
        feature_result = LlmRepository.run_prompt("feature_name", user_content, FeatureNameResponse, state)
    except Exception as err:
        ObservabilityRepository.record_error(err)
    return feature_result
```

## HARDENING CHECKLIST
- [ ] Every orchestrator / service / repository function has exactly ONE try/except (catches `Exception`); routes have none (Section 1)
- [ ] No `except: pass` or `except: return` — every except records the failure (Section 3)
- [ ] No manual timestamps or duration calculations (Section 1)
- [ ] Empty results are distinguishable from failures on the span (Section 3)
- [ ] No safe default returned without a record that it was used (Section 3)
- [ ] Helpers have NO try/except (errors bubble up) (Section 2)
- [ ] Service entry functions return safe defaults (don't crash orchestrator) — except those called from a tool, which raise `ToolError` (Section 4)
