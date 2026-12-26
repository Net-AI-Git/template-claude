"""How the findings of the rule review go back to the chat. No reviewer is started. Run: python checks/test_review_findings.py"""
import importlib.util
import json
import os
import re
import sys
import unittest
from unittest import mock
from pathlib import Path

from test_memory import main

os.environ["RULES_REVIEW_RUNNING"] = "1"  # keeps the script from reading a hook event on import
SCRIPT = Path(__file__).resolve().parent.parent / "hooks" / "rules_review.py"


def load():
    """A copy of the script for one check. The checks run at the same time, so none may change what the others see."""
    spec = importlib.util.spec_from_file_location("review_findings_under_check", SCRIPT)
    hook = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hook)
    return hook


def review(findings):
    """What the chat gets at the end of a turn that changed one line, when its one reviewer answers with these findings."""
    hook = load()
    hook.load_baseline = lambda *_: {"files": {}, "heads": {}}
    hook.save_baseline = hook.write_round = lambda *_: None
    hook.rule_globs = lambda: {"11-services.md": [re.compile(".*")]}
    hook.turn_changes = lambda *_: [("svc/a.py", "VALUE = 1\n", "VALUE = 2\n")]
    hook.resolve_cli = lambda: "no reviewer"
    hook.load_agent = lambda: ("rule-reviewer", {"model": "haiku"})
    hook.run_reviewer = lambda *_: findings
    printed = []
    hook.print = printed.append
    hook.review({"session_id": "check", "cwd": os.getcwd()})
    return json.loads("".join(printed) or "{}")


class FindingsTest(unittest.TestCase):
    def test_findings_do_not_depend_on_which_stop_hook_finishes_last(self):
        """Of several blocks in one turn only the last one counts, and the team component may drop it. Context is always kept."""
        answer = review([{"line": 1, "section": "Forbidden", "quote": "VALUE = 2", "question": "Is this allowed?"}])
        self.assertNotIn("decision", answer)
        self.assertEqual(answer["hookSpecificOutput"]["hookEventName"], "Stop")
        self.assertIn("Is this allowed?", answer["hookSpecificOutput"]["additionalContext"])

    def test_the_chat_hears_what_was_not_checked_also_when_nobody_found_anything(self):
        self.assertRegex(review(None)["hookSpecificOutput"]["additionalContext"], r"nobody checked.*svc/a\.py × 11-services\.md")
        self.assertEqual(review([]), {})

    def test_no_hook_of_the_user_runs_in_a_reviewer(self):
        """A Stop hook that sends open questions to the question window sends the findings back, until the answer is empty."""
        hook = load()
        hook.reviewer_prompt = lambda *_: "Review."
        with mock.patch.object(hook.subprocess, "run", return_value=mock.Mock(stdout='{"result": "[]"}')) as run:
            self.assertEqual(hook.run_reviewer("claude", "rule-reviewer", {}, "11-services.md", "svc/a.py", "VALUE = 2", [1]), [])
        [command] = run.call_args.args
        self.assertEqual(json.loads(command[command.index("--settings") + 1]), {"disableAllHooks": True})


if __name__ == "__main__":
    sys.exit(main(FindingsTest))
