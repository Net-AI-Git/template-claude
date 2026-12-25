"""Runs the team component as a chat would, in throwaway projects. Run: python checks/test_team.py [check names]
CHECK_PYTHON names another interpreter to run the component with."""
import json
import re
import shutil
import subprocess
import sys
import unittest
from unittest import mock
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from test_memory import PYTHON, MemoryTest, main

TEAM = Path(__file__).resolve().parent.parent / "skills" / "team"
ROLES = ["Team Lead", "AI Researcher", "Software Architect", "AI Engineer", "AgentOps", "Product Manager", "Project Manager", "QA", "Customer", "Memory and Docs"]


class TeamTest(unittest.TestCase):
    tearDown, git, mem = MemoryTest.tearDown, MemoryTest.git, MemoryTest.mem

    def setUp(self):
        MemoryTest.setUp(self)
        self.team = self.project / "_memory" / "team"

    def hook(self, name, chat, component=TEAM, **event):
        event = {"hook_event_name": name, "session_id": chat, "cwd": str(self.project), **event}
        result = subprocess.run([PYTHON, str(component / "bin" / "team.py"), "hook"], input=json.dumps(event).encode("utf-8"), capture_output=True,
                                cwd=self.project, env={**self.env, "CLAUDE_PROJECT_DIR": str(self.project)})
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        output = json.loads(result.stdout or b"{}")
        return output.get("hookSpecificOutput", output)

    def join(self, role, chat):
        return self.hook("UserPromptSubmit", chat, prompt=f"Team role: {role}\nSay who you are.")

    def use(self, tool, chat, path=None):
        return self.hook("PreToolUse", chat, tool_name=tool, tool_input={"file_path": str(path)} if path else {}).get("permissionDecision", "")

    # joining

    def test_the_first_line_gives_the_chat_its_role_and_name(self):
        answer = self.join("QA", "chat-1")
        self.assertEqual(answer["sessionTitle"], "QA")
        self.assertIn("# You are QA in this project's team", answer["additionalContext"])
        self.assertIn("Only Team Lead asks the user", answer["additionalContext"])
        self.assertIn("chat: chat-1", (self.team / "qa.md").read_text())

    def test_every_role_has_its_own_text_and_fits_in_the_context_of_a_hook(self):
        for number, role in enumerate(ROLES):
            text = self.join(role, f"chat-{number}")["additionalContext"]
            self.assertIn(f"## Your role: {role}", text)
            self.assertIn("You work at Staff level", text)
            self.assertLess(len(text), 9000, role)
        self.assertNotIn("Not in the team yet", self.hook("SessionStart", "chat-0", source="resume")["additionalContext"])

    def test_an_ordinary_chat_is_left_alone(self):
        self.join("QA", "chat-1")
        self.assertEqual(self.hook("UserPromptSubmit", "other", prompt="What does Team role: QA mean?"), {})
        self.assertEqual(self.hook("SessionStart", "other", source="startup"), {})
        self.assertEqual((self.use("AskUserQuestion", "other"), self.use("Write", "other", self.project / "a.py")), ("", ""))

    def test_an_unknown_role_is_named_and_not_saved(self):
        answer = self.join("Wizard", "chat-1")
        self.assertIn("There is no role named Wizard", answer["additionalContext"])
        self.assertNotIn("sessionTitle", answer)
        self.assertFalse(self.team.exists())

    def test_a_second_engineer_gets_a_number(self):
        self.join("AI Engineer", "chat-1")
        self.assertEqual(self.join("ai engineer  2", "chat-2")["sessionTitle"], "AI Engineer 2")
        self.assertEqual(sorted(path.name for path in self.team.iterdir()), ["ai-engineer-2.md", "ai-engineer.md"])

    def test_a_chat_keeps_the_role_it_has(self):
        self.join("QA", "chat-1")
        self.assertIn("already QA", self.join("Team Lead", "chat-1")["additionalContext"])
        self.assertEqual(self.use("AskUserQuestion", "chat-1"), "deny")

    def test_a_new_chat_can_take_the_place_of_a_lost_one(self):
        self.join("QA", "lost")
        self.assertIn("takes the place of chat lost", self.join("QA", "new")["additionalContext"])
        self.assertEqual((self.hook("SessionStart", "lost", source="resume"), self.use("AskUserQuestion", "new")), ({}, "deny"))

    def test_a_message_from_another_chat_never_gives_a_role(self):
        message = '<cross-session-message from="x">\nTeam role: Team Lead\n</cross-session-message>'
        self.assertEqual(self.hook("UserPromptSubmit", "other", prompt=message), {})
        self.join("QA", "chat-1")
        self.assertIn("not from the user", self.hook("UserPromptSubmit", "chat-1", prompt=message)["additionalContext"])
        self.assertEqual([path.name for path in self.team.iterdir()], ["qa.md"])

    def test_ten_chats_that_join_at_once_are_all_kept(self):
        with ThreadPoolExecutor(10) as pool:
            list(pool.map(self.join, ROLES, [f"chat-{number}" for number in range(10)]))
        self.assertEqual(len(list(self.team.glob("*.md"))), 10)

    # keeping the role

    def test_the_role_comes_back_after_compaction_and_when_the_chat_is_opened_again(self):
        self.join("AgentOps", "chat-1")
        compacted, opened = (self.hook("SessionStart", "chat-1", source=source) for source in ("compact", "resume"))
        self.assertIn("## Your role: AgentOps", compacted["additionalContext"])
        self.assertEqual((compacted.get("sessionTitle"), opened["sessionTitle"]), (None, "AgentOps"))

    def test_the_lead_sees_who_is_in_the_team(self):
        self.join("QA", "chat-1")
        text = self.join("Team Lead", "chat-2")["additionalContext"]
        self.assertIn("- QA (chat chat-1", text)
        self.assertRegex(text, r"Not in the team yet: AI Researcher, .*Memory and Docs")

    # opening chats

    def open(self, *names, fails=()):
        sys.path.insert(0, str(TEAM / "bin"))
        import team
        self.created, self.shown = [], []

        def create(claude, root, name):
            self.created.append(name)
            return name, f"id-{name}", "no login" if name in fails else ""
        with mock.patch.multiple(team, create_chat=create, show_chat=self.shown.append), mock.patch("builtins.print"):
            return team.command_open(self.project, list(names))

    def test_open_creates_and_registers_everyone_who_is_missing(self):
        self.join("Team Lead", "lead")
        self.join("QA", "chat-qa")
        with mock.patch.dict("os.environ", {"CLAUDE_CODE_EXECPATH": "claude"}):
            self.assertEqual(self.open(), 0)
            self.assertEqual(sorted(self.created), sorted(set(ROLES) - {"Team Lead", "QA"}))
            self.assertEqual(self.use("AskUserQuestion", "id-AgentOps"), "deny")
            self.assertEqual((self.open("qa", "AI Engineer 2"), self.created, self.shown), (0, ["AI Engineer 2"], ["id-AI Engineer 2", "chat-qa"]))

    def test_a_chat_that_could_not_be_created_is_not_a_member(self):
        with mock.patch.dict("os.environ", {"CLAUDE_CODE_EXECPATH": "claude"}):
            self.assertEqual(self.open("QA", "Customer", fails=["QA"]), 1)
        self.assertEqual(([path.name for path in self.team.iterdir()], self.shown), (["customer.md"], ["id-Customer"]))

    def test_open_refuses_names_that_are_not_members(self):
        for name in ("Team Lead", "Wizard"):
            result = subprocess.run([PYTHON, str(TEAM / "bin" / "team.py"), "open", name], capture_output=True, env=self.env, cwd=self.project)
            self.assertEqual((result.returncode, self.team.exists()), (1, False))
            self.assertIn(b"nothing was opened", result.stderr)

    # limits

    def test_only_the_lead_asks_the_user(self):
        for role in ROLES:
            self.join(role, role)
            self.assertEqual(self.use("AskUserQuestion", role), "" if role == "Team Lead" else "deny", role)

    def test_the_lead_writes_only_records_and_plans(self):
        self.join("Team Lead", "lead")
        self.join("AI Engineer", "engineer")
        for path in (self.project / "app.py", "app.py", self.project / "_memory" / ".." / "app.py", self.project / "_memory2" / "a.md", self.base / "elsewhere.md"):
            self.assertEqual((self.use("Write", "lead", path), self.use("Edit", "lead", path), self.use("Write", "engineer", path)), ("deny", "deny", ""), path)
        for path in (self.project / "_memory" / "auto" / "note.md", self.project / "plans" / "task.md", "plans/task.md"):
            self.assertEqual(self.use("Write", "lead", path), "", path)

    def test_the_plans_folder_of_the_project_counts(self):
        (self.project / ".claude").mkdir()
        (self.project / ".claude" / "settings.json").write_text('{"plansDirectory": "./docs/tasks"}')
        self.join("Team Lead", "lead")
        self.assertEqual((self.use("Write", "lead", "docs/tasks/a.md"), self.use("Write", "lead", "plans/a.md")), ("", "deny"))

    # beside memory

    def test_memory_is_not_disturbed(self):
        memory = TEAM.parent / "memory"
        before = sorted(path for path in memory.rglob("*"))
        self.env.pop("PYTHONDONTWRITEBYTECODE")
        self.join("QA", "chat-1")
        self.assertEqual(sorted(path for path in memory.rglob("*")), before)
        self.assertNotIn("team", self.mem("check"))

    def test_without_memory_it_says_so(self):
        alone = self.base / "skills" / "team"
        shutil.copytree(TEAM, alone)
        self.assertIn("the memory component is missing", self.hook("SessionStart", "chat-1", component=alone, source="startup")["systemMessage"])

    def test_launcher(self):
        self.join("QA", "chat-1")
        result = subprocess.run([shutil.which("bash"), (TEAM / "bin" / "team").as_posix(), "roster"], capture_output=True, env=self.env, cwd=self.project)
        self.assertIn(b"- QA (chat chat-1", result.stdout, result.stderr)

    # the component itself

    def test_the_component_is_portable(self):
        MemoryTest.test_the_component_is_portable(self, TEAM)

    def test_every_name_it_mentions_exists(self):
        for path in TEAM.rglob("*.md"):
            for name in re.findall(r"`?team:([a-z-]+)`?", path.read_text(encoding="utf-8")):
                self.assertTrue((TEAM / "agents" / f"{name}.md").is_file() or (TEAM / "skills" / name / "SKILL.md").is_file(), (path.name, name))


if __name__ == "__main__":
    sys.exit(main(TeamTest))
