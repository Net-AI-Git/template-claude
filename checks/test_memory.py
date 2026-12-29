"""Runs the memory component as a chat would, in throwaway projects with a throwaway home folder. Run: python checks/test_memory.py [check names]
CHECK_PYTHON names another interpreter to run the component with."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.dont_write_bytecode = True  # a file left in the component fails the check that reads all of it
COMPONENT = Path(__file__).resolve().parent.parent / "skills" / "memory"
MEM = COMPONENT / "bin" / "mem.py"
PYTHON = os.environ.get("CHECK_PYTHON", sys.executable)
CHAT = "11112222-aaaa-bbbb-cccc-333344445555"
HEBREW = "\u05e9\u05dc\u05d5\u05dd \u05e2\u05d5\u05dc\u05dd"


class MemoryTest(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="memory-check-")).resolve()
        self.home, self.temp, self.project = self.base / "home", self.base / "temp", self.base / "work" / "project"
        for folder in (self.home / ".claude", self.temp, self.project):
            folder.mkdir(parents=True)
        self.env = {**os.environ, "HOME": str(self.home), "USERPROFILE": str(self.home), "TEMP": str(self.temp), "TMP": str(self.temp),
                    "TMPDIR": str(self.temp), "CLAUDE_CODE_SESSION_ID": CHAT, "PYTHONDONTWRITEBYTECODE": "1"}
        for name in ("CLAUDE_CONFIG_DIR", "CLAUDE_PROJECT_DIR", "PYTHONUTF8", "PYTHONIOENCODING"):
            self.env.pop(name, None)

    def tearDown(self):
        shutil.rmtree(self.base, ignore_errors=True)

    def git(self, folder, *arguments):
        subprocess.run(["git", "-c", "user.name=check", "-c", "user.email=check@example.com", "-C", str(folder), *arguments], check=True, capture_output=True)

    def mem(self, *arguments, text="", cwd=None, fails=False):
        result = subprocess.run([PYTHON, str(MEM), *arguments], input=text.encode("utf-8"), capture_output=True, cwd=cwd or self.project, env=self.env)
        self.assertEqual(result.returncode, 1 if fails else 0, result.stderr.decode("utf-8", "replace"))
        return (result.stderr if fails else result.stdout).decode("utf-8").replace("\r\n", "\n").strip()

    def hook(self, name, project=None, raw=None, **event):
        project = project or self.project
        event = {"hook_event_name": name, "session_id": CHAT, "cwd": str(project), **event}
        result = subprocess.run([PYTHON, str(MEM), "hook"], input=raw if raw is not None else json.dumps(event, ensure_ascii=False).encode("utf-8"),
                                capture_output=True, cwd=project, env={**self.env, "CLAUDE_PROJECT_DIR": str(project)})
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, b"")
        return result.stdout.decode("utf-8").strip()

    def decide(self, title="Use one file per record", *arguments, **options):
        return Path(self.mem("new", "decision", title, "--by", "user", *arguments, text="Why: a shared file loses lines.", **options))

    def record_id(self, path):
        return re.search(r"^id: .*-(\w{4})$", path.read_text(encoding="utf-8"), re.MULTILINE).group(1)

    # where the memory lives

    def test_one_memory_folder_from_everywhere_in_the_project(self):
        self.git(self.project, "init", "-q")
        (self.project / "a.txt").write_text("a")
        self.git(self.project, "add", "a.txt")
        self.git(self.project, "commit", "-qm", "first")
        nested, inner = self.project / "nested", self.project / ".harness" / "deep"
        nested.mkdir()
        inner.mkdir(parents=True)
        self.git(self.project / ".harness", "init", "-q")
        outside, inside = self.base / "work" / "tree", self.project / ".harness" / "trees" / "t"
        self.git(self.project, "worktree", "add", "-q", str(outside), "-b", "one")
        self.git(self.project, "worktree", "add", "-q", str(inside), "-b", "two")
        for folder in (self.project, nested, inner, outside, inside):
            self.assertEqual(self.decide(cwd=folder).parent, self.project / "_memory" / "decisions", folder)
        relative = self.base / "work" / "relative"
        self.git(self.project, "worktree", "add", "-q", str(relative), "-b", "three")
        (relative / "deep").mkdir()
        (relative / ".git").unlink()  # hidden on Windows, so it cannot be written over
        (relative / ".git").write_text("gitdir: ../project/.git/worktrees/relative\n")
        for folder in (relative, relative / "deep"):
            self.assertEqual(self.decide(cwd=folder).parent, self.project / "_memory" / "decisions", folder)
        self.assertEqual([path for path in self.base.rglob("_memory")], [self.project / "_memory"])

    def test_a_project_without_git(self):
        sub = self.project / "sub"
        sub.mkdir()
        self.decide()
        self.assertEqual(self.decide(cwd=sub).parent, self.project / "_memory" / "decisions")

    def folder_of_repositories(self):
        """A project folder that is no repository and holds two, the harness and a service, each with a worktree outside of the project."""
        folders = []
        for name in (".claude", "service"):
            repository, tree = self.project / name, self.base / "work" / f"tree-of-{name}"
            repository.mkdir()
            self.git(repository, "init", "-q")
            self.git(repository, "commit", "-q", "--allow-empty", "-m", "first")
            self.git(repository, "worktree", "add", "-q", str(tree), "-b", "one")
            (repository / "deep").mkdir()
            folders += [repository, repository / "deep", tree]
        return folders

    def test_a_project_folder_that_holds_repositories(self):
        folders = self.folder_of_repositories()
        self.hook("SessionStart", source="startup")
        for folder in (self.project, *folders):
            self.assertEqual(self.decide(cwd=folder).parent, self.project / "_memory" / "decisions", folder)
        self.assertEqual([path for path in self.base.rglob("_memory")], [self.project / "_memory"])

    def test_the_harness_never_gets_a_memory_of_its_own(self):
        """Also when the project has none yet, and in a copy that got one before this was so."""
        harness, _, tree, *_ = self.folder_of_repositories()
        self.assertEqual(self.decide(cwd=tree).parent, self.project / "_memory" / "decisions")
        shutil.copytree(self.project / "_memory", harness / "_memory")
        self.assertEqual(self.decide("Another one", cwd=harness).parent, self.project / "_memory" / "decisions")

    def test_a_repository_with_a_memory_keeps_it(self):
        _, _, _, service, deep, tree = self.folder_of_repositories()
        self.hook("SessionStart", service, source="startup")
        self.hook("SessionStart", source="startup")
        for folder in (service, deep, tree):
            self.assertEqual(self.decide(cwd=folder).parent, service / "_memory" / "decisions", folder)

    def test_a_repository_with_its_own_copy_of_the_component_is_a_project_of_its_own(self):
        """Before it has a memory too: otherwise its records, and its tasks, went to the project around it."""
        self.hook("SessionStart", source="startup")
        separate, tree = self.project / "separate", self.base / "work" / "tree"
        (separate / ".claude" / "skills").mkdir(parents=True)
        shutil.copytree(COMPONENT, separate / ".claude" / "skills" / "memory")
        self.git(separate, "init", "-q")
        self.git(separate, "commit", "-q", "--allow-empty", "-m", "first")  # the copy is not in git, so the worktree has none
        self.git(separate, "worktree", "add", "-q", str(tree), "-b", "one")
        for folder in (tree, separate, separate / ".claude" / "skills"):
            self.assertEqual(self.decide(cwd=folder).parent, separate / "_memory" / "decisions", folder)
        self.assertEqual(list((self.project / "_memory" / "decisions").iterdir()), [])

    def test_a_worktree_inside_the_harness_of_a_repository(self):
        self.git(self.project, "init", "-q")
        self.git(self.project, "commit", "-q", "--allow-empty", "-m", "first")
        tree = self.project / ".claude" / "worktrees" / "one"
        self.git(self.project, "worktree", "add", "-q", str(tree), "-b", "one")
        for folder in (tree, self.project / ".claude", self.project):
            self.assertEqual(self.decide(cwd=folder).parent, self.project / "_memory" / "decisions", folder)
        self.assertEqual(list(self.base.rglob("_memory")), [self.project / "_memory"])

    def test_only_a_record_or_a_new_chat_creates_the_folder(self):
        for command in (["list", "decision"], ["digest"], ["check"], ["changelog"]):
            self.assertIn("no memory folder", self.mem(*command, fails=True))
        self.assertEqual(list(self.project.iterdir()), [])

    def test_no_folder_in_home_temp_or_config(self):
        for folder in (self.home, self.temp, self.temp / "x", self.home / ".claude", self.home / ".claude" / "x"):
            folder.mkdir(exist_ok=True)
            self.assertEqual(self.hook("SessionStart", folder, source="startup"), "")
            self.assertIn("no memory folder is created", self.mem("list", "decision", cwd=folder, fails=True))
            self.assertFalse((folder / "_memory").exists())

    def test_nothing_else_is_written_in_the_project_root(self):
        self.git(self.project, "init", "-q")
        self.hook("SessionStart", source="startup")
        self.decide()
        self.hook("Stop", last_assistant_message="done")
        self.hook("PostCompact", compact_summary="summary", trigger="auto")
        self.hook("SubagentStop", agent_id="a1", agent_type="x", last_assistant_message="report")
        self.assertEqual(sorted(path.name for path in self.project.iterdir()), [".claude", ".git", "_memory"])
        self.assertEqual([path.name for path in (self.project / ".claude").iterdir()], ["settings.local.json"])
        status = subprocess.run(["git", "-C", str(self.project), "status", "--porcelain", "-uall"], capture_output=True, text=True).stdout
        self.assertEqual(status, "")

    # built-in memory

    def test_settings_are_added_and_kept(self):
        folder = self.project / ".claude"
        folder.mkdir()
        (folder / "settings.json").write_text('{"plansDirectory": "./docs/plans"}')
        (folder / "settings.local.json").write_text('{"permissions": {"allow": ["Read"]}}')
        self.hook("SessionStart", source="startup")
        first = (folder / "settings.local.json").read_text(encoding="utf-8")
        self.assertEqual(json.loads(first), {"permissions": {"allow": ["Read"]}, "autoMemoryDirectory": (self.project / "_memory" / "auto").as_posix()})
        self.hook("SessionStart", source="startup")
        self.assertEqual((folder / "settings.local.json").read_text(encoding="utf-8"), first)
        self.assertIn("docs/plans/try-it/try-it.md", self.mem("new", "task", "Try it", text="Because."))

    def test_another_memory_folder_is_left_alone(self):
        (self.project / ".claude").mkdir()
        path = self.project / ".claude" / "settings.local.json"
        path.write_text('{"autoMemoryDirectory": "D:/mine"}')
        self.assertIn("left as it is", self.hook("SessionStart", source="startup"))
        self.assertEqual(path.read_text(), '{"autoMemoryDirectory": "D:/mine"}')

    def test_a_moved_or_copied_project_corrects_its_path(self):
        self.hook("SessionStart", source="startup")
        self.decide("Made before the move")
        moved = self.base / "work" / "moved"
        shutil.copytree(self.project, moved)
        self.assertIn("Made before the move", self.hook("SessionStart", moved, source="startup"))
        for project in (self.project, moved):
            settings = json.loads((project / ".claude" / "settings.local.json").read_text(encoding="utf-8"))
            self.assertEqual(settings["autoMemoryDirectory"], (project / "_memory" / "auto").as_posix())

    def test_broken_settings_are_not_overwritten(self):
        (self.project / ".claude").mkdir()
        path = self.project / ".claude" / "settings.local.json"
        path.write_text('{"a": 1,')
        self.assertIn("systemMessage", self.hook("SessionStart", source="startup"))
        self.assertEqual(path.read_text(), '{"a": 1,')

    def test_existing_builtin_memory_is_copied_once(self):
        old = self.home / ".claude" / "projects" / "key" / "memory"
        old.mkdir(parents=True)
        (old / "MEMORY.md").write_text("- old note", encoding="utf-8")
        transcript = str(old.parent / f"{CHAT}.jsonl")
        self.assertIn("were copied", self.hook("SessionStart", source="startup", transcript_path=transcript))
        new = self.project / "_memory" / "auto" / "MEMORY.md"
        self.assertEqual(new.read_text(encoding="utf-8"), "- old note")
        self.assertTrue((old / "MEMORY.md").exists())
        new.write_text("- newer", encoding="utf-8")
        (self.project / ".claude" / "settings.local.json").unlink()
        self.hook("SessionStart", source="startup", transcript_path=transcript)
        self.assertEqual(new.read_text(encoding="utf-8"), "- newer")

    def old_memory(self, project, text="- old note"):
        folder = self.home / ".claude" / "projects" / project.name / "memory"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "MEMORY.md").write_text(text, encoding="utf-8")
        return folder, {"source": "startup", "transcript_path": str(folder.parent / f"{CHAT}.jsonl")}

    def test_notes_the_first_chat_still_wrote_to_the_old_folder(self):
        old, start = self.old_memory(self.project)
        self.hook("SessionStart", **start)
        (old / "late.md").write_text("late", encoding="utf-8")
        (old / "MEMORY.md").write_text("- old note\n- late", encoding="utf-8")
        self.assertIn("2 files", self.hook("SessionStart", **start))
        new = self.project / "_memory" / "auto"
        self.assertEqual(((new / "late.md").read_text(), (new / "MEMORY.md").read_text()), ("late", "- old note\n- late"))
        (new / "MEMORY.md").write_text("- changed here", encoding="utf-8")
        self.assertNotIn("were copied", self.hook("SessionStart", **start))
        (old / "MEMORY.md").write_text("- changed there", encoding="utf-8")
        self.assertIn("Merge what is missing by hand", self.hook("SessionStart", **start))
        self.assertEqual((new / "MEMORY.md").read_text(), "- changed here")
        self.assertNotIn("by hand", self.hook("SessionStart", **start))

    @unittest.skipUnless(os.name == "nt", "only Windows gives one folder two spellings")
    def test_a_deleted_note_stays_deleted_when_the_folder_is_spelled_differently(self):
        old, start = self.old_memory(self.project)
        new = self.project / "_memory" / "auto" / "MEMORY.md"
        new.parent.mkdir(parents=True)
        new.write_text("- old note", encoding="utf-8")
        self.assertNotIn("were copied", self.hook("SessionStart", **start))
        new.unlink()
        for path in (start["transcript_path"], start["transcript_path"].replace("project", "PROJECT")):
            self.assertNotIn("were copied", self.hook("SessionStart", source="startup", transcript_path=path))
            self.assertFalse(new.exists())

    def test_a_nested_project_that_came_first_does_not_hide_the_outer_notes(self):
        nested = self.project / "nested"
        nested.mkdir()
        self.git(self.project, "init", "-q")
        self.git(nested, "init", "-q")
        self.hook("SessionStart", nested, **self.old_memory(nested, "- nested")[1])
        old, start = self.old_memory(self.project, "- outer")
        (old / "outer.md").write_text("outer", encoding="utf-8")
        self.assertIn("by hand", self.hook("SessionStart", **start))
        self.assertEqual((self.project / "_memory" / "auto" / "outer.md").read_text(), "outer")

    @unittest.skipUnless(sys.platform == "win32", "exclusive locks are a Windows matter")
    def test_a_locked_old_note_is_copied_the_next_time(self):
        import ctypes
        old, start = self.old_memory(self.project)
        (old / "free.md").write_text("free", encoding="utf-8")
        ctypes.windll.kernel32.CreateFileW.restype = ctypes.c_void_p
        lock = ctypes.windll.kernel32.CreateFileW(str(old / "MEMORY.md"), 0x80000000, 0, None, 3, 0, None)
        self.assertIn("will be tried again", self.hook("SessionStart", **start))
        ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(lock))
        self.hook("SessionStart", **start)
        self.assertEqual((self.project / "_memory" / "auto" / "MEMORY.md").read_text(), "- old note")

    def test_a_read_only_exclude_file_does_not_stop_the_connection(self):
        self.git(self.project, "init", "-q")
        exclude = self.project / ".git" / "info" / "exclude"
        exclude.write_bytes(b"# caf\xe9\n")
        exclude.chmod(0o444)
        text = self.hook("SessionStart", **self.old_memory(self.project)[1])
        exclude.chmod(0o666)
        self.assertNotIn("systemMessage", text)
        self.assertTrue((self.project / "_memory" / "auto" / "MEMORY.md").exists())
        self.assertTrue((self.project / ".claude" / "settings.local.json").exists())

    # records

    def test_a_long_title_is_kept_and_shortened_only_in_lists(self):
        path = self.decide("word " * 60 + "end")
        self.assertIn("word end", path.read_text(encoding="utf-8"))
        self.assertNotIn("word end", self.mem("digest"))

    def test_an_option_that_does_not_fit_is_refused(self):
        self.assertIn("--closes fits only a handoff", self.mem("new", "change", "x", "--closes", "abcd", text="Checked: y", fails=True))
        self.assertIn("--closes fits only a handoff", self.mem("new", "task", "x", "--closes", "abcd", text="Needed.", fails=True))
        self.assertFalse((self.project / "plans" / "x.md").exists())
        self.assertIn("--replaces fits only a decision", self.mem("new", "handoff", "x", "--replaces", "abcd", text="Next: y", fails=True))

    def test_replaced_decision_leaves_the_list_but_not_the_disk(self):
        first = self.decide("Old way")
        self.decide("New way", "--replaces", self.record_id(first))
        self.assertNotIn("Old way", self.mem("list", "decision"))
        self.assertIn("Old way", self.mem("list", "decision", "--all"))
        self.assertNotIn("Old way", self.mem("digest"))

    def test_handoff_is_open_until_closed(self):
        path = Path(self.mem("new", "handoff", "Part one", "--to", "qa", text="Next: run the checks."))
        self.assertIn("Part one (to: qa)", self.mem("digest"))
        moved = Path(self.mem("new", "handoff", "Part two", "--to", "docs", "--closes", self.record_id(path), text="Next: write it down."))
        self.assertNotIn("Part one", self.mem("digest"))
        self.assertIn("Part two", self.mem("digest"))
        self.mem("new", "handoff", "Finished", "--closes", self.record_id(moved), text="All done.")
        self.assertNotIn("Open handoffs", self.mem("digest"))

    def test_incomplete_records_are_refused(self):
        self.assertIn("Why:", self.mem("new", "decision", "x", "--by", "user", text="because", fails=True))
        self.assertIn("--by", self.mem("new", "decision", "x", text="Why: y", fails=True))
        self.assertIn("Checked:", self.mem("new", "change", "x", text="did it", fails=True))
        self.assertIn("empty", self.mem("new", "change", "x", fails=True))
        self.assertIn("no decision with the id zzzz", self.mem("new", "decision", "x", "--by", "user", "--replaces", "zzzz", text="Why: y", fails=True))
        self.assertEqual(list((self.project / "_memory").glob("*s/*.md")), [])

    def test_a_file_that_another_chat_is_replacing_is_read_a_moment_later(self):
        sys.path.insert(0, str(MEM.parent))
        import mem
        busy = mock.Mock(read_text=mock.Mock(side_effect=[PermissionError, PermissionError, "---\nname: QA\n---\n# QA\n"]))
        self.assertEqual(mem.parse(busy)["name"], "QA")

    def test_eight_writers_at_once_lose_nothing(self):
        self.hook("SessionStart", source="startup")
        with ThreadPoolExecutor(8) as pool:
            paths = list(pool.map(lambda number: self.decide(f"Decision {number}"), range(48)))
            list(pool.map(lambda number: self.hook("Stop", last_assistant_message=f"message {number}"), range(24)))
        self.assertEqual(len(set(paths)), 48)
        titles = self.mem("list", "decision")
        self.assertTrue(all(f"Decision {number} (" in titles for number in range(48)))
        self.assertEqual([path.name for path in (self.project / "_memory" / "local" / "chats").iterdir()], [f"{CHAT}.md"])

    def test_hebrew_text_and_paths(self):
        project = self.base / "work" / HEBREW
        project.mkdir()
        self.hook("SessionStart", project, source="startup")
        self.decide(HEBREW, cwd=project)
        self.hook("Stop", project, last_assistant_message=HEBREW)
        text = self.hook("SessionStart", project, source="compact")
        self.assertEqual(text.count(HEBREW) >= 3, True)
        self.assertIn(HEBREW, json.loads((project / ".claude" / "settings.local.json").read_text(encoding="utf-8"))["autoMemoryDirectory"])

    # what a chat is told

    def test_the_chat_gets_its_own_state_back_after_compaction(self):
        self.hook("SessionStart", source="startup")
        self.hook("Stop", last_assistant_message="I finished the parser. Next is the report.")
        self.hook("PostCompact", compact_summary="The long summary.", trigger="auto")
        self.assertNotIn("finished the parser", self.hook("SessionStart", source="startup"))
        for source in ("compact", "resume"):
            text = self.hook("SessionStart", source=source)
            self.assertIn("finished the parser", text)
            self.assertIn("Summary of an earlier compaction", text)

    def test_subagents(self):
        self.hook("SessionStart", source="startup")
        self.assertIn("_memory", json.loads(self.hook("SubagentStart", agent_id="a1", agent_type="Explore"))["hookSpecificOutput"]["additionalContext"])
        self.hook("SubagentStop", agent_id="a1", agent_type="Explore", last_assistant_message="Found three files.")
        self.hook("SubagentStop", agent_id="a2", last_assistant_message="internal")
        reports = list((self.project / "_memory" / "local" / "reports").iterdir())
        self.assertEqual(len(reports), 1)
        self.assertIn("Found three files.", reports[0].read_text(encoding="utf-8"))

    def test_tasks_come_from_the_plans_folder(self):
        self.hook("SessionStart", source="startup")
        path = Path(self.mem("new", "task", "Build the report", text="Users ask for it.").splitlines()[0])
        self.assertEqual(path, self.project / "plans" / "build-the-report" / "build-the-report.md")
        self.assertIn("Ideas not planned yet: 1", self.mem("digest"))
        self.assertIn("Build the report: idea -> in progress", self.mem("state", "build", "in progress"))
        self.assertEqual(self.mem("list", "task"), "1. in progress: Build the report (build-the-report.md)")
        (self.project / "plans" / "free-text.md").write_text("# no header")
        self.assertIn("1. in progress: Build the report (build-the-report.md)", self.mem("digest"))
        self.assertIn("a task with this name exists", self.mem("new", "task", "Build the report", text="Again.", fails=True))

    def test_task_titles_in_hebrew(self):
        paths = {self.mem("new", "task", title, text="Because.") for title in (HEBREW, f"{HEBREW} 2", "!!!", "???")}
        self.assertEqual(len(paths), 4)

    def test_a_state_written_differently_still_counts(self):
        self.hook("SessionStart", source="startup")
        (self.project / "plans").mkdir()
        for name, state in (("a", "In progress"), ("b", "in-progress "), ("c", "in_progress"), ("d", "doing it")):
            (self.project / "plans" / f"{name}.md").write_text(f"---\nstate: {state}\n---\n# Task {name}\n", encoding="utf-8-sig")
        text = self.mem("digest")
        self.assertTrue(all(f"in progress: Task {name}" in text for name in "abc"), text)
        self.assertIn("- doing it: d.md", text)
        self.assertIn("is not one of", self.mem("check"))

    def test_format_file_saved_with_a_byte_order_mark(self):
        self.hook("SessionStart", source="startup")
        path = self.project / "_memory" / "format.json"
        path.write_text('{"schema": 1, "record_language": "French"}', encoding="utf-8-sig")
        self.assertIn("written in French", self.hook("SessionStart", source="startup"))

    def test_the_start_text_stays_short(self):
        self.hook("SessionStart", source="startup")
        folder = self.project / "_memory"
        for number in range(300):
            for kind in ("decision", "handoff"):
                (folder / f"{kind}s" / f"20260101T000000Z-{number:04}-x.md").write_text(f"---\ntype: {kind}\nid: 20260101T000000Z-{number:04}\nby: user\n---\n# {'Long title ' * 14}{number}\n")
        (self.project / "plans").mkdir()
        for number in range(30):
            (self.project / "plans" / f"{number}.md").write_text(f"---\nstate: approved\n---\n# {'Long plan ' * 95}\n")
        self.hook("Stop", last_assistant_message="x" * 20000)
        text = self.hook("SessionStart", source="compact")
        self.assertLess(len(text), 9000)
        self.assertIn("## This chat before", text)

    def test_unknown_structure_version(self):
        self.hook("SessionStart", source="startup")
        (self.project / "_memory" / "format.json").write_text('{"schema": 99}')
        self.assertIn("structure version 99", self.hook("SessionStart", source="startup"))
        self.assertIn("does not know", self.mem("list", "decision", fails=True))

    def test_a_failing_hook_speaks_and_does_not_block(self):
        self.assertIn("systemMessage", self.hook("SessionStart", raw=b"not json"))
        self.assertIn("systemMessage", self.hook("NoSuchEvent") or "systemMessage")

    def test_launcher_without_python(self):
        bash = shutil.which("bash")
        env = {**self.env, "PATH": str(self.temp)}
        command = f'dirname() {{ echo "${{1%/*}}"; }}; export -f dirname; "{Path(bash).as_posix()}" "{(COMPONENT / "bin" / "mem").as_posix()}" hook'
        result = subprocess.run([bash, "-c", command], capture_output=True, env=env, input=b"{}")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("no Python interpreter", json.loads(result.stdout)["systemMessage"])

    def test_launcher_never_passes_on_an_error_code_from_a_hook(self):
        (self.temp / "python3").write_bytes(b"#!/bin/sh\necho 'Unknown option: -I' >&2\nexit 2\n")
        (self.temp / "python").write_bytes(f'#!/bin/sh\nexec "{Path(shutil.which(PYTHON)).as_posix()}" "$@"\n'.encode())  # not every computer has one
        for name in ("python3", "python"):
            (self.temp / name).chmod(0o755)
        env = {**self.env, "PATH": f"{self.temp}{os.pathsep}{self.env['PATH']}", "CLAUDE_PROJECT_DIR": str(self.project)}
        event = json.dumps({"hook_event_name": "SessionStart", "source": "startup", "session_id": CHAT, "cwd": str(self.project)}).encode()
        result = subprocess.run([shutil.which("bash"), (COMPONENT / "bin" / "mem").as_posix(), "hook"], capture_output=True, env=env, input=event)
        self.assertEqual(result.returncode, 0)
        self.assertIn(b"# Project memory", result.stdout, result.stderr)

    def test_launcher(self):
        self.hook("SessionStart", source="startup")
        result = subprocess.run([shutil.which("bash"), (COMPONENT / "bin" / "mem").as_posix(), "digest"], capture_output=True, env=self.env, cwd=self.project)
        self.assertIn(b"# Project memory", result.stdout, result.stderr)

    def test_changelog_and_check(self):
        self.hook("SessionStart", source="startup")
        self.mem("new", "change", "Report handles an empty table", text="Checked: one real run.\nNot checked: large files.")
        self.assertRegex(self.mem("changelog"), r"(?s)## \d{4}-\d\d-\d\d\n- Report handles an empty table")
        self.assertEqual(self.mem("check"), "no problems found")
        (self.project / "_memory" / "auto" / "MEMORY.md").write_text("- x\n" * 250)
        self.assertIn("250 lines", self.mem("check"))

    # the component itself

    def test_the_component_is_portable(self, component=COMPONENT):
        names = {"src", "tests", "scripts", "evaluations", "observability_audit", "templates", "main.py", "values.yaml", "Chart.yaml", "Dockerfile", ".dockerignore"}
        for path in component.rglob("*"):
            self.assertNotIn(path.name, names)
            if path.is_file():
                raw = path.read_bytes()
                text = raw.decode("utf-8")
                self.assertNotIn(b"\r\n", raw, path)
                self.assertIsNone(re.search(r"[\u0590-\u05ff\u200e\u200f\u202a-\u202e\u2066-\u2069]", text), path)
                self.assertIsNone(re.search(r"[A-Za-z]:[\\/](Users|home)|/home/|/Users/", text), path)


def main(case) -> int:
    chosen = sys.argv[1:] or unittest.defaultTestLoader.getTestCaseNames(case)
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda name: case(name).run(), chosen))
    for name, result in zip(chosen, results):
        for _, trace in result.failures + result.errors:
            print(f"FAILED {name}\n{trace}")
    failed = sum(not result.wasSuccessful() for result in results)
    print(f"{len(results) - failed} of {len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(MemoryTest))
