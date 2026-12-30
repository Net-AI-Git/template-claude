# The tests of the harness

**Goal:** a change to `.claude/` breaks nothing that worked before.

**Scope:** the hooks, settings, rules and components in `.claude/`. No service.

**How to run**, in the project root, one file or all:
```bash
python3 -B tests/harness/test_team.py
for file in tests/harness/test_*.py; do python3 -B "$file"; done
```
This tests the installed harness. `HARNESS` names another copy, such as the worktree of a branch, and the last line of every file says which one ran:
```bash
HARNESS=/path/to/worktree python3 -B tests/harness/test_team.py
```
The names of single checks can follow the file. The modules of a component have checks of their own: `claude plugin test .claude/skills/team`.

**Inputs:** none. Every check makes its own throwaway project, and GitHub is imitated.

**Expected outcome:** `n of n checks passed`, and exit code 0.

**Status:** Passing, 2026-12-31, on Linux. The files are in no repository, so every computer has its own copy.
