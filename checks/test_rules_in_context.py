"""When a rule counts as read, so that a write under it goes through. In a throwaway project, with the hooks as settings.json registers them.
Run: python tests/harness/test_rules_in_context.py [check names]"""
import atexit
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_memory import HARNESS, main

LAB = Path(tempfile.mkdtemp(prefix="rules check ")).resolve()
PROJECT = LAB / "project"
RULES = PROJECT / ".claude" / "rules"
TREE = PROJECT / ".claude" / "worktrees" / "one"
SERVICES = "svc/src/services"
RULE = "11-services.md"
atexit.register(shutil.rmtree, LAB, ignore_errors=True)
shutil.copytree(HARNESS / "rules", RULES)


def governing(path):
    """The rules of a service file, as their `paths:` say, and none for a rule file. No other file is read here."""
    return ["03-code-layout.md", "04-code-quality.md", "05-error-and-logging.md", "06-observability.md", RULE] if path.endswith(f"{SERVICES}/a.py") else []


class ClaudeCode:
    """A chat, with the hooks that settings.json registers. The events come in the order in which Claude Code 2.1.358 sends them:
    each call of an answer while the answer is written, then PostToolBatch, then one InstructionsLoaded for each rule that a file brought."""

    def __init__(self, name, **fields):
        self.fields = {"session_id": name, "cwd": str(PROJECT), **fields}
        self.loaded = set()  # Claude Code loads a rule once

    def fire(self, event, subject="", **fields):
        """The refusal, when a hook gave one."""
        refusal = ""
        for group in json.loads((HARNESS / "settings.json").read_text())["hooks"].get(event, []):
            command = group["hooks"][0]["command"].split()[-1]
            if "rules_review.py" in group["hooks"][0]["command"] and re.fullmatch(group.get("matcher") or ".*", subject):
                environment = {**os.environ, "CLAUDE_PROJECT_DIR": str(PROJECT), **{name: str(LAB) for name in ("TMPDIR", "TEMP", "TMP")}}
                environment.pop("RULES_REVIEW_RUNNING", None)
                result = subprocess.run([sys.executable, str(HARNESS / "hooks" / "rules_review.py"), command], env=environment, capture_output=True, text=True, check=True,
                                        input=json.dumps({**self.fields, "hook_event_name": event, **fields}))
                refusal += json.loads(result.stdout or "{}").get("hookSpecificOutput", {}).get("permissionDecisionReason", "")
        return refusal

    def answer(self, *calls, refused=(), loads=True):
        """One answer with these calls, such as ("Read", path). The refusals of the hook, in one text. `refused` are paths that the permissions refuse,
        and without `loads` Claude Code brings no rule with a file, as in a worktree that the chat entered."""
        refusals, brought = [], set()
        for tool, path in calls:
            call = {"tool_name": tool, "tool_input": {"file_path": str(path)}}
            refusals.append(self.fire("PreToolUse", tool, **call))
            if not refusals[-1] and path not in refused:
                self.fire("PostToolUse", tool, **call, tool_response={})
                relative = os.path.relpath(path, PROJECT).replace(os.sep, "/")
                brought.update(governing(relative) if loads else [])
        self.fire("PostToolBatch", tool_calls=[{"tool_name": tool, "tool_input": {"file_path": str(path)}, "tool_response": "text"} for tool, path in calls])
        for rule in sorted(brought - self.loaded):
            self.loaded.add(rule)
            self.fire("InstructionsLoaded", "path_glob_match", file_path=str(RULES / rule), load_reason="path_glob_match")
        return "".join(refusals)


class ReadTest(unittest.TestCase):
    file = PROJECT / SERVICES / "a.py"
    rules = [RULES / name for name in governing(f"{SERVICES}/a.py")]

    def test_a_rule_that_the_permissions_refused_to_read_does_not_count(self):
        chat = ClaudeCode("refused rule")
        self.assertIn(RULE, chat.answer(("Write", self.file)))
        chat.answer(*(("Read", rule) for rule in self.rules), refused=[rule for rule in self.rules if rule.name == RULE])
        refusal = chat.answer(("Write", self.file))
        self.assertIn(RULE, refusal)
        self.assertNotIn("03-code-layout.md", refusal)

    def test_a_governed_file_that_the_permissions_refused_to_read_brings_no_rule(self):
        chat = ClaudeCode("refused file")
        chat.answer(("Read", self.file), refused=[self.file])
        self.assertIn(RULE, chat.answer(("Write", self.file)))

    def test_in_a_worktree_that_the_chat_entered_only_the_rules_it_read_itself_count(self):
        chat = ClaudeCode("entered", cwd=str(TREE))
        file = TREE / SERVICES / "a.py"
        chat.answer(("Read", file), loads=False)
        refusal = chat.answer(("Edit", file))
        self.assertIn(RULE, refusal)
        self.assertIn((RULES).as_posix(), refusal, "a relative path leads nowhere from the worktree")
        chat.answer(*(("Read", rule) for rule in self.rules))
        self.assertEqual(chat.answer(("Edit", file)), "")

    def test_an_edit_in_the_answer_that_reads_its_rules_is_refused_and_a_later_one_goes_through(self):
        for name, reads in (("together with the file", [("Read", self.file)]), ("together with the rules", [("Read", rule) for rule in self.rules])):
            chat = ClaudeCode(name)
            self.assertIn(RULE, chat.answer(*reads, ("Edit", self.file)), name)
            self.assertEqual(chat.answer(("Edit", self.file)), "", name)

    def test_only_a_scratch_file_in_tests_tmp_is_written_without_the_rules(self):
        chat = ClaudeCode("scratch")
        for path in ("tests/tmp/7/a.py", "tests/tmp/7/deep/notes.md", "tests/tmp/7/src/services/a.py"):
            self.assertEqual(chat.answer(("Write", PROJECT / path)), "", path)
        for path in ("tests/harness/a.py", "tests/a.py", "tests/tmp_old/a.py", "svc/tests/one/a.py", "svc/tests/tmp/a.py"):
            self.assertIn("17-tests.md", chat.answer(("Write", PROJECT / path)), path)

    def test_after_a_read_that_brought_the_rules_the_write_goes_through_until_they_are_dropped(self):
        chat = ClaudeCode("ordinary")
        chat.answer(("Read", self.file))
        self.assertEqual(chat.answer(("Write", self.file)), "")
        self.assertIn(RULE, ClaudeCode("ordinary", agent_id="a1").answer(("Write", self.file)), "an agent has a context of its own")
        chat.fire("SessionStart", "compact", source="compact")
        self.assertIn(RULE, chat.answer(("Write", self.file)))


if __name__ == "__main__":
    sys.exit(main(ReadTest))
