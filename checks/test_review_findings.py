"""How the findings of the rule review go back to the chat. No reviewer is started. Run: python checks/test_review_findings.py"""
import contextlib
import importlib.util
import io
import json
import os
import re
import sys
import unittest
from pathlib import Path

from test_memory import main

os.environ["RULES_REVIEW_RUNNING"] = "1"  # keeps the script from reading a hook event on import
spec = importlib.util.spec_from_file_location("review_findings_under_check", Path(__file__).resolve().parent.parent / "hooks" / "rules_review.py")
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)


class FindingsTest(unittest.TestCase):
    def test_findings_do_not_depend_on_which_stop_hook_finishes_last(self):
        """Of several blocks in one turn only the last one counts, and the team component may drop it. Context is always kept."""
        hook.load_baseline = lambda *_: {"files": {}, "heads": {}}
        hook.save_baseline = hook.write_round = lambda *_: None
        hook.rule_globs = lambda: {"11-services.md": [re.compile(".*")]}
        hook.turn_changes = lambda *_: [("svc/a.py", "VALUE = 1\n", "VALUE = 2\n")]
        hook.resolve_cli = lambda: "no reviewer"
        hook.load_agent = lambda: ("rule-reviewer", {"model": "haiku"})
        hook.run_reviewer = lambda *_: [{"line": 1, "section": "Forbidden", "quote": "VALUE = 2", "question": "Is this allowed?"}]
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            hook.review({"session_id": "check", "cwd": os.getcwd()})
        answer = json.loads(printed.getvalue())
        self.assertNotIn("decision", answer)
        self.assertEqual(answer["hookSpecificOutput"]["hookEventName"], "Stop")
        self.assertIn("Is this allowed?", answer["hookSpecificOutput"]["additionalContext"])


if __name__ == "__main__":
    sys.exit(main(FindingsTest))
