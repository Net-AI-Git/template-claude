"""How a reviewer of the rule review is started, and how its findings go back to the chat. No real reviewer is started.
Run: python checks/test_review_findings.py"""
import importlib.util
import json
import os
import re
import subprocess
import sys
import unittest
from unittest import mock
from pathlib import Path

from test_memory import main

os.environ["RULES_REVIEW_RUNNING"] = "1"  # keeps the script from reading a hook event on import
SCRIPT = Path(__file__).resolve().parent.parent / "hooks" / "rules_review.py"
FINDING = json.dumps([{"line": 1, "section": "Forbidden", "quote": "VALUE = 2", "question": "Is this allowed?"}])


def load(reviewer):
    """A copy of the script for one check. The checks run at the same time, so none may change what the others see.
    `reviewer` stands in for the real one: it gets the command and the standard input, and returns the answer. Bytes are the whole output of the program."""
    spec = importlib.util.spec_from_file_location("review_findings_under_check", SCRIPT)
    hook = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hook)
    hook.reviewer_prompt = lambda rule, path, content, lines: f"{path}\n{content}"
    hook.subprocess = mock.Mock(TimeoutExpired=subprocess.TimeoutExpired, run=lambda command, input=None, **_: mock.Mock(
        stdout=answer if isinstance(answer := reviewer(command, input), bytes) else json.dumps({"result": answer})))
    return hook


def review(reviewer, *paths):
    """What the chat gets at the end of a turn that changed one line in each of these files."""
    hook = load(reviewer)
    hook.load_baseline = lambda *_: {"files": {}, "heads": {}}
    hook.save_baseline = hook.write_round = lambda *_: None
    hook.git_repos = lambda: []
    hook.rule_globs = lambda: {"11-services.md": [re.compile(".*")]}
    hook.turn_changes = lambda *_: [(path, "VALUE = 1\n", "VALUE = 2\n") for path in paths]
    hook.resolve_cli = lambda: "no reviewer"
    hook.load_agent = lambda: ("rule-reviewer", {"model": "haiku", "effort": "high"})
    printed = []
    hook.print = printed.append
    hook.review({"session_id": "check", "cwd": os.getcwd()})
    return json.loads("".join(printed) or "{}")


class FindingsTest(unittest.TestCase):
    def test_findings_do_not_depend_on_which_stop_hook_finishes_last(self):
        """Of several blocks in one turn only the last one counts, and the team component may drop it. Context is always kept."""
        answer = review(lambda *_: FINDING, "svc/a.py")
        self.assertNotIn("decision", answer)
        self.assertEqual(answer["hookSpecificOutput"]["hookEventName"], "Stop")
        self.assertIn("Is this allowed?", answer["hookSpecificOutput"]["additionalContext"])

    def test_the_chat_hears_what_was_not_checked_also_when_nobody_found_anything(self):
        self.assertRegex(review(lambda *_: "", "svc/a.py")["hookSpecificOutput"]["additionalContext"], r"nobody checked.*svc/a\.py × 11-services\.md")
        self.assertEqual(review(lambda *_: "[]", "svc/a.py"), {})

    def test_a_reviewer_that_cannot_start_is_named_and_the_others_still_run(self):
        def reviewer(command, prompt):
            if "svc/a.py" in f"{command} {prompt}":
                raise FileNotFoundError("The filename or extension is too long")
            return FINDING
        context = review(reviewer, "svc/a.py", "svc/b.py")["hookSpecificOutput"]["additionalContext"]
        self.assertIn('svc/b.py:1 — 11-services.md §Forbidden — "VALUE = 2" — Is this allowed?', context)
        self.assertIn("1 of 2 reviewers gave no answer, so nobody checked: svc/a.py × 11-services.md.", context)

    def test_an_answer_that_is_no_list_of_findings_is_no_answer(self):
        answers = ["Line [1] looks fine to me.", "The default [] on line 3 is fine.", "[1, 2]", '["a.py"]', "[[]]", '[{"line": 1}, 2]', '{"line": 1}', "",
                   b"", b"null", b"3", b'"text"', b"[]", b'["text"]', b'{"result": 3}', b'{"result": null}', b'{"type": "result"}']
        for answer in answers:
            context = review(lambda _, prompt: answer if b"svc/a.py" in prompt else FINDING, "svc/a.py", "svc/b.py")["hookSpecificOutput"]["additionalContext"]
            self.assertIn("nobody checked: svc/a.py × 11-services.md.", context, answer)
            self.assertIn("svc/b.py:1", context, answer)

    def test_a_list_of_findings_counts_however_the_reviewer_wraps_it(self):
        for wrap in ("{}", "```json\n{}\n```", "Two lines [1] and [2] were read.\n\n{}", "Findings: {}\nThat is all."):
            self.assertIn("Is this allowed?", review(lambda *_: wrap.format(FINDING), "svc/a.py")["hookSpecificOutput"]["additionalContext"], wrap)
        for nothing in ("[]", " [ ]\n", "```json\n[]\n```", "No finding → []", "No finding.\n\n[]\n\nThe file meets the rule."):
            self.assertEqual(review(lambda *_: nothing, "svc/a.py"), {}, nothing)

    def test_the_findings_arrive_also_when_the_program_prints_every_message(self):
        """As it does for a user with "verbose": true in the settings."""
        output = json.dumps([{"type": "system"}, {"type": "assistant", "message": {}}, {"type": "result", "is_error": False, "result": FINDING}]).encode()
        self.assertIn("Is this allowed?", review(lambda *_: output, "svc/a.py")["hookSpecificOutput"]["additionalContext"])

    def test_what_was_not_checked_stands_before_the_findings(self):
        """Claude Code gives Claude only the first 2 KB of a context that is longer than 10,000 characters."""
        long = json.dumps([{"line": line, "section": "Forbidden", "quote": "x" * 100, "question": "y" * 100} for line in range(100)])
        context = review(lambda _, prompt: "" if b"svc/a.py" in prompt else long, "svc/a.py", "svc/b.py")["hookSpecificOutput"]["additionalContext"]
        self.assertGreater(len(context), 10000)
        self.assertIn("nobody checked: svc/a.py × 11-services.md.", context[:1000])

    def test_a_long_file_reaches_the_reviewer_whole(self):
        """The system limits the length of a command. A real program is started here with the options and the input of the reviewer."""
        def reviewer(command, prompt):
            count = "import json, sys; print(json.dumps([{'line': len(sys.stdin.buffer.read())}]))"
            return subprocess.run([sys.executable, "-c", count, *command[1:]], input=prompt, capture_output=True).stdout.decode()
        content = "VALUE = 2  # × one of many lines\n" * 5000
        findings = load(reviewer).run_reviewer("claude", "rule-reviewer", {"effort": "high"}, "11-services.md", "svc/a.py", content, [1])
        self.assertEqual(findings, [{"line": len(f"svc/a.py\n{content}".encode())}])

    def test_no_hook_of_the_user_runs_in_a_reviewer(self):
        """A Stop hook that sends open questions to the question window sends the findings back, until the answer is empty."""
        commands = []
        self.assertEqual(review(lambda command, _: commands.append(command) or "[]", "svc/a.py"), {})
        self.assertEqual(json.loads(commands[0][commands[0].index("--settings") + 1]), {"disableAllHooks": True})


if __name__ == "__main__":
    sys.exit(main(FindingsTest))
