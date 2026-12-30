"""The table of levels of thinking has a row for every role and agent, and they run at its level. Run: python checks/test_levels.py [check names]"""
import importlib.util
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from test_memory import PYTHON, main
from test_team import ROLES, TEAM, TeamTest

HARNESS = Path(__file__).resolve().parent.parent
TABLE = (TEAM / "levels.md").read_text(encoding="utf-8")
LEVELS = "low|medium|high|xhigh"


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def agents():
    """Every agent file of the harness, by the name it is started with."""
    own = {path.stem: path for path in (HARNESS / "agents").glob("*.md")}
    return {**own, **{f"{path.parents[1].name}:{path.stem}": path for path in HARNESS.glob("skills/*/agents/*.md")}}


class LevelsTest(unittest.TestCase):
    setUp, tearDown, git, hook, join, transcript = TeamTest.setUp, TeamTest.tearDown, TeamTest.git, TeamTest.hook, TeamTest.join, TeamTest.transcript

    def test_every_role_has_a_row(self):
        roles = load(TEAM / "bin" / "team.py").ROLES
        self.assertEqual([role for role in roles if not re.search(rf"^\| {role} \| ({LEVELS}) \|", TABLE, flags=re.MULTILINE)], [])

    def test_every_agent_runs_at_the_level_of_its_row(self):
        self.assertGreaterEqual(len(agents()), 4)
        for name, path in agents().items():
            row = re.search(rf"^\|[^|]*`{name}`[^|]*\| ({LEVELS}) \|", TABLE, flags=re.MULTILINE)
            self.assertIsNotNone(row, f"{name} has no row")
            self.assertIn(f"\neffort: {row[1]}\n", path.read_text(encoding="utf-8").split("---")[1], name)
        with mock.patch.dict(os.environ, {"RULES_REVIEW_RUNNING": "1"}):  # else the script reads a hook event on import
            hook = load(HARNESS / "hooks" / "rules_review.py")
        hook.AGENT_FILE = agents()["rule-reviewer"]
        name, reviewer = hook.load_agent()
        with mock.patch.object(hook.subprocess, "run", side_effect=OSError) as run, mock.patch.object(hook, "reviewer_prompt", return_value=""):
            hook.run_reviewer("claude", name, reviewer, "", "", "", [])
        command = run.call_args[0][0]
        self.assertIn(f"\neffort: {command[command.index('--effort') + 1]}\n", agents()[name].read_text(encoding="utf-8"))

    def test_a_chat_without_a_brief_gets_the_level_of_its_role(self):
        for chat, role in enumerate(("Team Lead", "Project Manager", "QA 2")):
            self.join(role, f"chat-{chat}")
        self.assertEqual([self.level(chat) for chat in ("chat-0", "chat-1", "chat-2", "other")], ["high", "medium", "high", ""])

    def test_the_texts_say_where_the_table_is(self):
        for role in ROLES:
            text = self.join(role, f"chat-{role}")["additionalContext"]
            names_it = f"`{(TEAM / 'levels.md').as_posix()}`" in text
            self.assertEqual(names_it, role != "Task Manager", role)  # it gets no brief and starts no agents: its level comes from its row

    def level(self, chat):
        result = subprocess.run([PYTHON, str(TEAM / "bin" / "team.py"), "level", chat], capture_output=True, text=True, cwd=HARNESS,
                                env={**self.env, "CLAUDE_PROJECT_DIR": str(self.project)})
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        return result.stdout.strip()


if __name__ == "__main__":
    sys.exit(main(LevelsTest))
