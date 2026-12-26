"""Which files the review at the end of a turn looks at, in a throwaway project with worktrees. No reviewer is started. Run: python checks/test_rules_review.py [check names]"""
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

from test_memory import main

HARNESS = Path(__file__).resolve().parent.parent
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
        self.event = {"session_id": name, "cwd": str(cwd)}
        hook.baseline(self.event)

    def write(self, folder, name):  # with the Write tool, by its full path
        with contextlib.redirect_stdout(io.StringIO()):
            hook.require_rules({**self.event, "tool_input": {"file_path": str(folder / SERVICES / name)}})
        write(folder, name)

    def reviewed(self):
        """Every reviewed file, with the lines that count as changed."""
        seen = {}
        hook.run_reviewer = lambda cli, agent_name, agent, rule, path, content, lines: seen.update({path.replace(SERVICES + "/", ""): lines}) or []
        hook.review(self.event)
        return seen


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

    def test_a_chat_that_stands_in_a_worktree_gets_that_one_also_for_a_shell_command(self):
        chat = Chat("b", TREES / "one" / "svc")
        for folder, name in ((TREES / "one", "a.py"), (TREES / "two", "b.py"), (PROJECT, "c.py")):
            write(folder, name)
        self.assertEqual(set(chat.reviewed()), {".claude/worktrees/one/a.py"})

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
