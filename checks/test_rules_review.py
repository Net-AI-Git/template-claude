"""Which files the review at the end of a turn looks at, in a throwaway project with worktrees. No reviewer is started. Run: python tests/harness/test_rules_review.py [check names]"""
import atexit
import contextlib
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from test_memory import HARNESS, main

LAB = Path(tempfile.mkdtemp(prefix="review check ")).resolve()
PROJECT = LAB / "project"
TREES = PROJECT / ".claude" / "worktrees"
SERVICES = "svc/src/services"
ONE_AT_A_TIME = threading.Lock()  # the checks share the project


def git(folder, *arguments):
    subprocess.run(["git", "-c", "user.name=check", "-c", "user.email=check@example.com", "-C", str(folder), *arguments], check=True, capture_output=True)


def write(folder, name):
    (folder / SERVICES / name).write_text("VALUE = 1\n")


def build():
    atexit.register(shutil.rmtree, LAB, ignore_errors=True)
    (PROJECT / SERVICES).mkdir(parents=True)
    for part in ("rules", "agents"):
        shutil.copytree(HARNESS / part, PROJECT / ".claude" / part)
    (PROJECT / ".gitignore").write_text(".claude/\n")
    (PROJECT / "svc" / "Dockerfile").write_text("FROM scratch\n")
    write(PROJECT, "__init__.py")
    git(PROJECT, "init", "-q", "-b", "develop")
    git(PROJECT, "add", "-A")
    git(PROJECT, "commit", "-q", "-m", "start")
    for name in ("one", "two"):
        git(PROJECT, "worktree", "add", "-q", "-b", name, str(TREES / name))
    os.environ.update(CLAUDE_PROJECT_DIR=str(PROJECT), RULES_REVIEW_RUNNING="1")  # the second keeps the script from reading a hook event on import
    spec = importlib.util.spec_from_file_location("rules_review_under_check", HARNESS / "hooks" / "rules_review.py")
    hook = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hook)
    hook.STATE_DIR = str(LAB / "state")
    hook.resolve_cli = lambda: "no reviewer"
    return hook


hook = build()


class Chat:
    """One turn of a chat, from the user's message to the review."""

    def __init__(self, name, cwd=PROJECT):
        self.event = {"session_id": name, "cwd": str(cwd), "prompt": "a message of the user"}
        hook.baseline(self.event)

    def background_command_ends(self):
        hook.baseline({**self.event, "prompt": "<task-notification>\n<task-id>b1</task-id>"})

    def write(self, folder, name):  # with the Write tool, by its full path
        with contextlib.redirect_stdout(io.StringIO()):
            hook.require_rules({**self.event, "tool_input": {"file_path": str(folder / SERVICES / name)}})
        write(folder, name)

    def reviewed(self, finding=None, meanwhile=lambda: None):
        """Every reviewed file, with the lines that count as changed."""
        seen = {}

        def run_reviewer(cli, agent_name, agent, rule, path, content, lines):
            meanwhile()
            seen[path.replace(SERVICES + "/", "")] = lines
            return [finding] * bool(finding)

        hook.run_reviewer = run_reviewer
        hook.end_turn(self.event)
        return seen

    def answers_the_reviewers_twice(self, meanwhile=lambda: None):
        """Both rounds of review end with a finding, so the turn is open and the limit is reached. `meanwhile` happens while the second one runs."""
        with contextlib.redirect_stdout(io.StringIO()):
            self.write(TREES / "one", "a.py")
            self.reviewed(finding={"line": 1})
            self.event["stop_hook_active"] = True
            (TREES / "one" / SERVICES / "a.py").write_text("VALUE = 2\n")
            self.reviewed(finding={"line": 1}, meanwhile=meanwhile)


class ReviewTest(unittest.TestCase):
    def setUp(self):
        ONE_AT_A_TIME.acquire()
        self.addCleanup(ONE_AT_A_TIME.release)
        for folder in (PROJECT, TREES / "one", TREES / "two"):
            git(folder, "clean", "-fdq", SERVICES)
            git(folder, "checkout", "-q", "--", SERVICES)

    def test_each_chat_gets_only_the_worktree_that_it_writes_in(self):
        one, two = Chat("a1"), Chat("a2")  # both stand in the project folder, as the chats of a team do
        one.write(TREES / "one", "a.py")
        two.write(TREES / "two", "b.py")
        self.assertEqual(set(one.reviewed()), {".claude/worktrees/one/a.py"})
        self.assertEqual(set(two.reviewed()), {".claude/worktrees/two/b.py"})

    def test_a_worktree_that_a_chat_wrote_in_before_this_turn_is_not_its_own_any_more(self):
        before = Chat("f")
        before.write(TREES / "one", "a.py")
        before.reviewed()
        next_turn = Chat("f")
        write(TREES / "one", "b.py")
        self.assertEqual(next_turn.reviewed(), {})

    def test_a_message_in_the_middle_of_a_turn_does_not_hide_what_was_written_before_it(self):
        chat = Chat("h")
        chat.write(TREES / "one", "a.py")
        hook.baseline(chat.event)
        self.assertEqual(set(chat.reviewed()), {".claude/worktrees/one/a.py"})
        self.assertEqual(Chat("h").reviewed(), {})

    def test_a_message_while_the_chat_answers_the_reviewers_does_not_hide_its_corrections(self):
        chat = Chat("i")
        chat.write(TREES / "one", "a.py")
        with contextlib.redirect_stdout(io.StringIO()):
            chat.reviewed(finding={"line": 1})
        (TREES / "one" / SERVICES / "a.py").write_text("VALUE = 2\n")
        hook.baseline(chat.event)
        chat.event["stop_hook_active"] = True
        self.assertEqual(set(chat.reviewed()), {".claude/worktrees/one/a.py"})

    def test_a_message_after_the_last_round_starts_the_count_again(self):
        chat = Chat("j")
        chat.answers_the_reviewers_twice()
        hook.baseline(chat.event)
        chat.write(TREES / "one", "b.py")
        self.assertEqual(set(chat.reviewed()), {".claude/worktrees/one/b.py"})

    def test_what_a_message_asks_for_gets_both_rounds(self):
        chat = Chat("m")
        with contextlib.redirect_stdout(io.StringIO()):
            chat.write(TREES / "one", "a.py")
            chat.reviewed(finding={"line": 1})
            chat.event["stop_hook_active"] = True
            hook.baseline(chat.event)
            chat.write(TREES / "one", "b.py")
            chat.reviewed(finding={"line": 1})
        (TREES / "one" / SERVICES / "b.py").write_text("VALUE = 2\n")
        self.assertEqual(set(chat.reviewed()), {".claude/worktrees/one/b.py"})

    def test_a_message_while_the_last_reviewers_run_starts_the_count_again(self):
        chat = Chat("k")
        chat.answers_the_reviewers_twice(meanwhile=lambda: hook.baseline(chat.event))
        chat.write(TREES / "one", "b.py")
        self.assertEqual(set(chat.reviewed()), {".claude/worktrees/one/b.py"})

    def test_without_a_message_there_is_no_third_round(self):
        chat = Chat("l")
        chat.answers_the_reviewers_twice()
        chat.write(TREES / "one", "b.py")
        self.assertEqual(chat.reviewed(), {})

    def test_a_background_command_that_ends_after_the_correction_brings_no_third_round(self):
        chat = Chat("n")
        chat.answers_the_reviewers_twice()
        chat.write(TREES / "one", "b.py")
        chat.background_command_ends()
        self.assertEqual(chat.reviewed(), {})

    def test_a_background_command_that_ends_before_the_correction_brings_no_third_round(self):
        chat = Chat("o")
        chat.answers_the_reviewers_twice()
        chat.background_command_ends()
        chat.write(TREES / "one", "b.py")
        self.assertEqual(chat.reviewed(), {})

    def test_a_background_command_that_ends_after_the_turn_starts_the_count_again(self):
        chat = Chat("p")
        chat.answers_the_reviewers_twice()
        self.assertEqual(chat.reviewed(), {})
        chat.background_command_ends()  # and another Stop hook kept the chat going, so `stop_hook_active` is still true
        chat.write(TREES / "one", "b.py")
        self.assertEqual(set(chat.reviewed()), {".claude/worktrees/one/b.py"})

    def test_a_chat_that_ends_its_turn_on_another_drive_still_gets_what_it_wrote(self):
        for place in ("Q:\\elsewhere", "\\\\server\\share\\folder"):
            chat = Chat("g")
            chat.write(TREES / "one", "a.py")
            chat.event["cwd"] = place
            self.assertEqual(set(chat.reviewed()), {".claude/worktrees/one/a.py"}, place)
            git(TREES / "one", "clean", "-fdq", SERVICES)

    def test_a_chat_that_stands_in_a_worktree_gets_that_one_also_for_a_shell_command(self):
        chat = Chat("b", TREES / "one" / "svc")
        for folder, name in ((TREES / "one", "a.py"), (TREES / "two", "b.py"), (PROJECT, "c.py")):
            write(folder, name)
        self.assertEqual(set(chat.reviewed()), {".claude/worktrees/one/a.py"})

    def test_a_scratch_file_makes_the_project_folder_a_copy_that_the_chat_wrote_in(self):
        chat = Chat("q", TREES / "one")
        hook.require_rules({**chat.event, "tool_input": {"file_path": str(PROJECT / "tests" / "tmp" / "7" / "notes.md")}})
        write(PROJECT, "c.py")
        self.assertEqual(set(chat.reviewed()), {"c.py"})

    def test_a_chat_in_the_project_folder_gets_the_project_folder(self):
        chat = Chat("c")
        write(TREES / "one", "a.py")
        write(PROJECT, "c.py")
        self.assertEqual(set(chat.reviewed()), {"c.py"})

    def test_a_worktree_made_in_this_turn_is_reviewed_from_where_it_started(self):
        git(TREES / "two", "commit", "-q", "--allow-empty", "-m", "the branch is ahead of develop")
        chat = Chat("d")
        git(PROJECT, "worktree", "add", "-q", "-b", "new", str(TREES / "new"), "two")
        chat.write(TREES / "new", "committed.py")
        git(TREES / "new", "add", "-A")
        git(TREES / "new", "commit", "-q", "-m", "work")
        chat.write(TREES / "new", "open.py")
        self.assertEqual(set(chat.reviewed()), {".claude/worktrees/new/committed.py", ".claude/worktrees/new/open.py"})
        self.assertEqual(Chat("d").reviewed(), {})

    def test_a_change_to_an_existing_file_in_a_worktree_is_only_its_lines(self):
        chat = Chat("e", TREES / "one")
        (TREES / "one" / SERVICES / "__init__.py").write_text("VALUE = 1\nOTHER = 2\n")
        self.assertEqual(chat.reviewed(), {".claude/worktrees/one/__init__.py": [2]})


if __name__ == "__main__":
    sys.exit(main(ReviewTest))
