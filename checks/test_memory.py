"""Runs the memory component as a chat would, in throwaway projects with a throwaway home folder. Run: python tests/harness/test_memory.py [check names]
CHECK_PYTHON names another interpreter to run the component with."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.dont_write_bytecode = True  # a file left in the component fails the check that reads all of it
HARNESS = Path(os.environ.get("HARNESS") or Path(__file__).resolve().parents[2] / ".claude").resolve()  # the installed one, or the worktree that is named
COMPONENT = HARNESS / "skills" / "memory"
MEM = COMPONENT / "bin" / "mem.py"
PYTHON = os.environ.get("CHECK_PYTHON", sys.executable)
OWN = Path("_team", "teams", {"win32": "windows", "darwin": "mac"}.get(sys.platform, "linux"))  # of a team without a name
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
        command = ["git", "-c", "user.name=check", "-c", "user.email=check@example.com", "-C", str(folder), *arguments]
        return subprocess.run(command, check=True, capture_output=True, text=True).stdout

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

    # the move from the folder that versions before 0.5.0 used

    def old_project(self, name="linux"):
        old = self.project / "_memory"
        old.mkdir()
        (old / "format.json").write_text('{"schema": 1, "record_language": "Hebrew"}\n')
        self.decide("Before the move")
        self.hook("Stop", last_assistant_message="the last words")
        (old / "auto" / "MEMORY.md").write_text("- a note\n")
        if name:
            (old / "team").mkdir()
            (old / "team" / "name.txt").write_text(f"{name}\n")
        return old

    def files(self, folder, leave_out=()):
        return {path.relative_to(folder).as_posix(): path.read_bytes() for path in folder.rglob("*") if path.is_file() and path.name not in leave_out}

    def test_without_a_move_the_old_folder_goes_on(self):
        old = self.old_project()
        start = self.hook("SessionStart")
        self.assertIn("The memory is still in _memory", start)
        self.assertEqual((self.settings()["autoMemoryDirectory"], (self.project / "_team").exists()), ((old / "auto").as_posix(), False))
        self.assertEqual(self.decide("Another one").parent, old / "decisions")

    def test_the_move_brings_every_file_and_a_second_one_does_nothing(self):
        old, new = self.old_project("alpha"), self.project / "_team"
        self.hook("SessionStart")
        before = self.files(old)
        said = self.mem("move")
        self.assertFalse(old.exists())
        expected = {f"teams/alpha/{name}" if name.split("/")[0] in ("auto", "local", "team") else name: content for name, content in before.items()}
        self.assertEqual(self.files(new), {**expected, "here.txt": b"alpha\n"})
        away = list((self.project / "tests" / "tmp" / "55").glob("_*"))
        self.assertEqual([self.files(folder) for folder in away], [before])
        self.assertIn(away[0].as_posix(), said)
        self.assertEqual(self.settings()["autoMemoryDirectory"], (new / "teams" / "alpha" / "auto").as_posix())
        self.assertIn("nothing to do", self.mem("move"))
        self.assertEqual(self.files(new), {**expected, "here.txt": b"alpha\n"})
        start = self.hook("SessionStart", source="resume")
        self.assertIn("the last words", start)
        self.assertNotIn("_memory", start)
        self.assertEqual(self.mem("check"), "no problems found")

    def test_a_team_without_a_name_is_not_moved(self):
        old = self.old_project(name="")
        before = self.files(old)
        self.assertIn("team name <name>", self.mem("move", fails=True))
        self.assertEqual((self.files(old), (self.project / "_team").exists()), (before, False))

    def test_what_chats_write_during_the_move_is_there_afterwards(self):
        """Records, last answers, and a hook that started before the switch and still writes to the old folder after it."""
        old, new, done, late = self.old_project(), self.project / "_team", threading.Event(), []
        copied = []

        def write_records(chat):
            written = []
            while not done.is_set():
                written.append(self.decide(f"Record {len(written)} of chat {chat}").name)
            return written

        def write_late():
            while not (new / "format.json").is_file():
                time.sleep(0.0001)
            copied.append(len(list((new / "teams" / "linux" / "local" / "reports").glob("*.md"))))
            for number in range(5):
                (old / "changes" / f"late-{number}.md").write_text("late")
                (old / "local" / "chats" / "slow.md").write_text(f"answer {number}")
                late.append(number)
                time.sleep(0.1)

        for number in range(300):  # so that the copy takes a while
            (old / "local" / "reports" / f"old-{number}.md").write_text("old " * 500)
        with ThreadPoolExecutor(4) as pool:
            chats, slow = [pool.submit(write_records, chat) for chat in range(3)], pool.submit(write_late)
            time.sleep(0.3)
            try:
                self.mem("move")
            finally:
                done.set()
            slow.result()
            names = [name for chat in chats for name in chat.result()]
        self.assertFalse(old.exists())
        self.assertGreater(len(names), 10)
        self.assertEqual(copied, [300], "the new folder counts only when all of it is there")
        self.assertEqual(set(names) - {path.name for path in (new / "decisions").iterdir()}, set())
        self.assertEqual(sum(1 for number in late if (new / "changes" / f"late-{number}.md").is_file()), 5)
        self.assertEqual((new / "teams" / "linux" / "local" / "chats" / "slow.md").read_text(), "answer 4")

    def move_with(self, fault, *direction):
        """The move in a process of its own, with one fault put in at an exact moment."""
        start = f"""import os, shutil, sys, time
from pathlib import Path
sys.path.insert(0, {str(MEM.parent)!r})
import mem
project, rename, copy = Path.cwd(), Path.rename, shutil.copy2
"""
        code = f"{start}{fault}\nsys.argv = ['mem', 'move', *{direction}]\nsys.exit(mem.main())"
        return subprocess.run([PYTHON, "-c", code], cwd=self.project, env=self.env, capture_output=True, stdin=subprocess.DEVNULL, timeout=60, text=True)

    def test_a_file_written_after_the_switch_reaches_the_new_folder_before_the_old_one_is_away(self):
        self.old_project()
        result = self.move_with("""
time.sleep = lambda seconds: (project / "_memory" / "changes" / "slow.md").write_text("by a hook that started before the switch")
Path.rename = lambda source, target: (rename(source, target), os._exit(9))""")
        self.assertEqual((result.returncode, (self.project / "_team" / "changes" / "slow.md").is_file()), (9, True))

    def test_a_move_that_broke_off_after_the_rename_is_finished_by_the_next_one_and_only_once(self):
        self.old_project()
        self.hook("SessionStart")
        write_and_rename = """
def write_and_rename(source, target):
    if source.parent == project:
        (source / "changes" / "late.md").write_text("written just before the rename")
    return rename(source, target)
time.sleep = lambda seconds: None
Path.rename = write_and_rename"""
        killed = f"{write_and_rename}\nPath.rename = lambda source, target: (write_and_rename(source, target), os._exit(9))"
        open_file = f"""{write_and_rename}
def copy_or_refuse(source, target):
    if source.name == "late.md":
        raise PermissionError(13, "open", str(source))
    return copy(source, target)
shutil.copy2 = copy_or_refuse"""
        for fault, code, direction in ((killed, 9, ()), (killed, 9, ("--back",)), (open_file, 1, ()), (open_file, 1, ("--back",))):
            target = self.project / ("_memory" if direction else "_team")
            late = target / "changes" / "late.md"
            with self.subTest(code=code, direction=direction):
                self.assertEqual((self.move_with(fault, *direction).returncode, late.exists()), (code, False))
                self.mem("move", *direction)
                self.assertTrue(late.is_file())
                self.assertEqual(self.settings()["autoMemoryDirectory"], (target / ("auto" if direction else "teams/linux/auto")).as_posix())
                late.unlink()
                self.assertIn("nothing to do", self.mem("move", *direction))
                self.assertFalse(late.exists(), "what was deleted after the move does not come back")

    def test_chats_that_write_without_a_pause_do_not_keep_the_move_from_ending(self):
        (self.old_project() / "changes" / "first.md").write_text("one")
        result = self.move_with("""
def write_and_copy(source, target):
    if source.parent == project / "_memory" / "changes" and not (project / "_team" / "format.json").exists():
        (source.parent / f"{time.time_ns()}.md").write_text("one more")
    return copy(source, target)
time.sleep = lambda seconds: None
shutil.copy2 = write_and_copy""")
        self.assertEqual(result.returncode, 0)
        self.assertGreater(len(list((self.project / "_team" / "changes").iterdir())), 3)

    def test_of_two_versions_the_one_in_the_folder_that_counts_stays_and_the_other_one_is_kept(self):
        self.old_project()
        in_old, in_new = self.project / "_memory" / "auto" / "MEMORY.md", self.project / "_team" / "teams" / "linux" / "auto" / "MEMORY.md"
        self.mem("move")
        for number, (direction, counts, other) in enumerate((((), in_new, in_old), (("--back",), in_new, in_old), ((), in_old, in_new), (("--back",), in_old, in_new))):
            if not counts.exists():
                self.mem("move", *(["--back"] if counts == in_old else []))
            full = f"- a full index {number}\n" * 20
            counts.write_text(full)
            other.parent.mkdir(parents=True)
            other.write_text(f"- one line {number}\n")
            os.utime(other, (time.time() + 60,) * 2)  # also when it is the newer one
            said = self.mem("move", *direction)
            index = in_old if direction else in_new
            with self.subTest(direction=direction, counts=counts.parts[-3]):
                self.assertEqual(index.read_text(), full)
                kept = [path for path in (self.project / "tests" / "tmp" / "55").rglob("MEMORY.md") if path.read_text() == f"- one line {number}\n"]
                self.assertEqual([path.as_posix() in said for path in kept], [True], said)

    def test_a_file_that_is_written_after_the_switch_stays_as_the_folder_that_counts_has_it(self):
        in_old, in_new = "_memory/auto/MEMORY.md", "_team/teams/linux/auto/MEMORY.md"
        for writes, expected, named in (([in_new, in_old], in_new, True), ([in_old, in_new], in_new, True), ([in_new], in_new, False), ([in_old], in_old, False)):
            for before in ("nothing", "a copy"):  # which a move that broke off left behind
                shutil.rmtree(self.project)
                self.project.mkdir()
                old = self.old_project()
                if before == "a copy":
                    shutil.copytree(old / "auto", self.project / "_team" / "teams" / "linux" / "auto")
                result = self.move_with(f"""
def write(seconds):
    for path in {writes}:
        (project / path).write_text(path)
        pause(0.02)
pause, time.sleep = time.sleep, write""")
                with self.subTest(writes=writes, before=before):
                    self.assertEqual((result.returncode, (self.project / in_new).read_text()), (0, expected), result.stderr)
                    self.assertEqual("Two versions" in result.stdout, named, result.stdout)
                    kept = [path.read_text() for path in (self.project / "tests" / "tmp" / "55").rglob("MEMORY.md")]
                    self.assertEqual(set(writes) - {expected}, set(kept) & set(writes) - {expected})

    @unittest.skipIf(os.name == "nt", "a link needs extra rights on Windows")
    def test_the_move_takes_no_link(self):
        old, outside = self.old_project(), self.base / "outside"
        outside.mkdir()
        (outside / "private.md").write_text("not of this project")
        (old / "changes" / "file.md").symlink_to(outside / "private.md")
        (old / "auto" / "folder").symlink_to(outside)
        (old / ".gitignore").unlink()
        said = self.mem("move")
        self.assertEqual([said.count(f"/{name}") for name in ("changes/file.md", "auto/folder")], [1, 1], said)
        self.assertNotIn(b"not of this project", self.files(self.project / "_team").values())
        self.assertEqual((self.project / "_team" / ".gitignore").read_text(), "*\n")
        old.symlink_to(outside)
        self.hook("SessionStart")
        self.assertFalse((outside / ".gitignore").exists())
        old.unlink()
        for link in (old, self.project / "tests" / "tmp" / "55" / "_memory-1-unfinished"):
            link.symlink_to(outside)
            before = self.files(self.project / "_team")
            self.assertIn(link.as_posix(), self.mem("move", fails=True))
            self.assertEqual(self.files(self.project / "_team"), before)
            link.unlink()
        (self.project / "tests" / "tmp" / "55" / "-unfinished").mkdir()
        (self.project / "tests" / "tmp" / "55" / "_memory-notes-unfinished").write_text("a file")
        self.assertIn("nothing to do", self.mem("move"))

    def test_an_empty_old_folder_asks_for_no_move(self):
        old = self.old_project()
        self.mem("move")
        (old / "auto").mkdir(parents=True)  # Claude Code does this in a chat from before the move
        for _ in range(2):  # the first start adds a .gitignore
            self.assertNotIn("is there again", self.hook("SessionStart"))
        (old / "auto" / "note.md").write_text("a note")
        self.assertIn("is there again", self.hook("SessionStart"))

    @unittest.skipIf(os.name == "nt" or not os.getuid(), "there it cannot be locked away with chmod")
    def test_an_old_folder_that_cannot_be_read_does_not_stop_the_start(self):
        old = self.old_project()
        self.mem("move")
        (old / "auto").mkdir(parents=True)
        (old / "auto" / "note.md").write_text("a note")
        for folder, rights in ((old / "auto", 0o444), (old / "auto", 0), (old, 0o444), (old, 0)):
            folder.chmod(rights)
            text = self.hook("SessionStart")
            folder.chmod(0o755)
            self.assertIn("# Project memory", text)
            self.assertIn("is there again", text)

    def test_the_move_names_the_place_where_the_other_version_is(self):
        self.project = self.project.with_name("work-unfinished")
        self.project.mkdir()
        old = self.old_project()
        self.mem("move")
        (old / "auto").mkdir(parents=True)
        for folder, text in ((old / "auto", "the other one"), (self.project / "_team" / "teams" / "linux" / "auto", "stays")):
            (folder / "task-unfinished-notes.md").write_text(text)
        said = self.mem("move")
        self.assertEqual(Path(re.search(r"the other one is (.+)", said)[1]).read_text(), "the other one")

    @unittest.skipIf(os.name == "nt" or not os.getuid(), "there it cannot be locked away with chmod")
    def test_a_folder_that_cannot_be_read_stops_the_move(self):
        old = self.old_project()
        for rights in (0, 0o444):  # not listed, and listed but not entered
            (old / "auto").chmod(rights)
            try:
                self.assertRegex(self.mem("move", fails=True), f"{(old / 'auto').as_posix()}.* cannot be read")
                self.assertFalse((self.project / "_team" / "format.json").exists())
            finally:
                (old / "auto").chmod(0o755)
        self.mem("move")
        self.assertTrue((self.project / "_team" / "teams" / "linux" / "auto" / "MEMORY.md").is_file())

    def test_a_move_that_broke_off_goes_on(self):
        old, new = self.old_project(), self.project / "_team"
        (new / "decisions").mkdir(parents=True)
        (new / "changes").mkdir()
        (new / "changes" / "half.md.123.part").write_text("ha")
        (new / "teams" / "linux" / "auto").mkdir(parents=True)
        shutil.copy2(old / "auto" / "MEMORY.md", new / "teams" / "linux" / "auto" / "MEMORY.md")
        (old / "auto" / "MEMORY.md").write_text("- a note from after it broke off\n")
        before = self.files(old)
        self.assertEqual(self.decide("Written after it broke off").parent, old / "decisions")
        self.mem("move")
        self.assertEqual(len(list((new / "decisions").iterdir())), 2)
        self.assertEqual((new / "teams" / "linux" / "auto" / "MEMORY.md").read_bytes(), before["auto/MEMORY.md"])

        shutil.copytree(next((self.project / "tests" / "tmp" / "55").glob("_*")), old)  # now it broke off after the switch
        later = new / "teams" / "linux" / "auto" / "MEMORY.md"
        later.write_text("- a note, and one more\n")
        self.assertIn("_memory is there again", self.hook("SessionStart"))
        self.mem("move")
        self.assertEqual((old.exists(), later.read_text()), (False, "- a note, and one more\n"))

    def test_no_folder_of_the_memory_gets_into_a_commit_also_when_the_one_from_before_is_there_again(self):
        self.old_project()
        self.git(self.project, "init", "-q")
        for direction, before, notes in ((), "_memory", "auto"), (("--back",), "_team", "teams/linux/auto"):
            def write_again():
                (self.project / before / notes).mkdir(parents=True)
                (self.project / before / notes / "late.md").write_text("a note at the old path")
                (self.project / before / "here.txt").write_text("linux")

            self.mem("move", *direction)
            write_again()
            self.mem("move", *direction)
            self.assertNotRegex(self.git(self.project, "status", "--porcelain", "-uall"), "_memory|_team")
            write_again()
            self.hook("SessionStart")
            self.assertNotRegex(self.git(self.project, "status", "--porcelain", "-uall"), "_memory|_team")
            shutil.rmtree(self.project / before)

    def test_the_file_with_the_name_of_the_team_leads_nowhere_else(self):
        self.old_project()
        self.mem("move")
        before = self.files(self.base)
        for name in ("../../docs", (self.base / "outside").as_posix(), "..", ""):
            (self.project / "_team" / "here.txt").write_text(name)
            self.assertIn("here.txt does not hold the name of a team", self.hook("Stop", last_assistant_message="the last words"), name)
            self.assertIn("here.txt does not hold the name of a team", self.hook("SessionStart"), name)
            self.assertEqual(self.files(self.base, ["here.txt"]), {path: content for path, content in before.items() if not path.endswith("here.txt")}, name)

    def test_the_way_back_keeps_what_was_written_since(self):
        old, new = self.old_project(), self.project / "_team"
        self.hook("SessionStart")
        self.mem("move")
        record = self.decide("After the move")
        (new / "teams" / "linux" / "auto" / "MEMORY.md").write_text("- a note from after the move\n")
        self.hook("Stop", last_assistant_message="words after the move")
        expected = {name.removeprefix("teams/linux/"): content for name, content in self.files(new, ["here.txt"]).items()}
        self.mem("move", "--back")
        self.assertFalse(new.exists())
        self.assertEqual(self.files(old), expected)
        self.assertTrue((old / "decisions" / record.name).is_file())
        self.assertEqual(self.settings()["autoMemoryDirectory"], (old / "auto").as_posix())
        self.assertEqual(self.decide("And on").parent, old / "decisions")
        self.mem("move")
        self.assertEqual(len(list((new / "decisions").iterdir())), 3)

    def settings(self):
        return json.loads((self.project / ".claude" / "settings.local.json").read_text())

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
            self.assertEqual(self.decide(cwd=folder).parent, self.project / "_team" / "decisions", folder)
        relative = self.base / "work" / "relative"
        self.git(self.project, "worktree", "add", "-q", str(relative), "-b", "three")
        (relative / "deep").mkdir()
        (relative / ".git").unlink()  # hidden on Windows, so it cannot be written over
        (relative / ".git").write_text("gitdir: ../project/.git/worktrees/relative\n")
        for folder in (relative, relative / "deep"):
            self.assertEqual(self.decide(cwd=folder).parent, self.project / "_team" / "decisions", folder)
        self.assertEqual([path for path in self.base.rglob("_team")], [self.project / "_team"])

    def test_a_project_without_git(self):
        sub = self.project / "sub"
        sub.mkdir()
        self.decide()
        self.assertEqual(self.decide(cwd=sub).parent, self.project / "_team" / "decisions")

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
            self.assertEqual(self.decide(cwd=folder).parent, self.project / "_team" / "decisions", folder)
        self.assertEqual([path for path in self.base.rglob("_team")], [self.project / "_team"])

    def test_the_harness_never_gets_a_memory_of_its_own(self):
        """Also when the project has none yet, and in a copy that got one before this was so."""
        harness, _, tree, *_ = self.folder_of_repositories()
        self.assertEqual(self.decide(cwd=tree).parent, self.project / "_team" / "decisions")
        shutil.copytree(self.project / "_team", harness / "_team")
        self.assertEqual(self.decide("Another one", cwd=harness).parent, self.project / "_team" / "decisions")

    def test_a_repository_with_a_memory_keeps_it(self):
        _, _, _, service, deep, tree = self.folder_of_repositories()
        self.hook("SessionStart", service, source="startup")
        self.hook("SessionStart", source="startup")
        for folder in (service, deep, tree):
            self.assertEqual(self.decide(cwd=folder).parent, service / "_team" / "decisions", folder)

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
            self.assertEqual(self.decide(cwd=folder).parent, separate / "_team" / "decisions", folder)
        self.assertEqual(list((self.project / "_team" / "decisions").iterdir()), [])

    def test_a_worktree_inside_the_harness_of_a_repository(self):
        self.git(self.project, "init", "-q")
        self.git(self.project, "commit", "-q", "--allow-empty", "-m", "first")
        tree = self.project / ".claude" / "worktrees" / "one"
        self.git(self.project, "worktree", "add", "-q", str(tree), "-b", "one")
        for folder in (tree, self.project / ".claude", self.project):
            self.assertEqual(self.decide(cwd=folder).parent, self.project / "_team" / "decisions", folder)
        self.assertEqual(list(self.base.rglob("_team")), [self.project / "_team"])

    def test_only_a_record_or_a_new_chat_creates_the_folder(self):
        for command in (["list", "decision"], ["digest"], ["check"], ["changelog"]):
            self.assertIn("no memory folder", self.mem(*command, fails=True))
        self.assertEqual(list(self.project.iterdir()), [])

    def test_no_folder_in_home_temp_or_config(self):
        for folder in (self.home, self.temp, self.temp / "x", self.home / ".claude", self.home / ".claude" / "x"):
            folder.mkdir(exist_ok=True)
            self.assertEqual(self.hook("SessionStart", folder, source="startup"), "")
            self.assertIn("no memory folder is created", self.mem("list", "decision", cwd=folder, fails=True))
            self.assertFalse((folder / "_team").exists())

    def test_a_trial_in_the_scratch_folder_never_reaches_the_project(self):
        self.hook("SessionStart", source="startup")
        plain, repository = (self.project / "tests" / "tmp" / "7" / name for name in ("plain", "repository"))
        for folder in (plain / "deep", repository):
            folder.mkdir(parents=True)
        self.git(repository, "init", "-q")
        for is_repository in (False, True):
            if is_repository:
                self.git(self.project, "init", "-q")
            for folder in (plain / "deep", repository, plain.parent):
                self.assertEqual(self.hook("SessionStart", folder, source="startup"), "")
                self.assertRegex(self.mem("new", "decision", "A trial", "--by", "user", text="Why: x.", cwd=folder, fails=True),
                                 "no memory folder is created .* run the command again from the project root")
        self.assertEqual(list((self.project / "_team" / "decisions").iterdir()), [])
        for trial in (plain, repository):
            (trial / "_team").mkdir()
            shutil.copy(self.project / "_team" / "format.json", trial / "_team")
            self.assertEqual(self.decide(cwd=trial).parent, trial / "_team" / "decisions")
        self.assertEqual(self.decide(cwd=self.project / "tests" / "tmp").parent, self.project / "_team" / "decisions")

    def test_nothing_else_is_written_in_the_project_root(self):
        self.git(self.project, "init", "-q")
        self.hook("SessionStart", source="startup")
        self.decide()
        self.hook("Stop", last_assistant_message="done")
        self.hook("PostCompact", compact_summary="summary", trigger="auto")
        self.hook("SubagentStop", agent_id="a1", agent_type="x", last_assistant_message="report")
        self.assertEqual(sorted(path.name for path in self.project.iterdir()), [".claude", ".git", "_team"])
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
        self.assertEqual(json.loads(first), {"permissions": {"allow": ["Read"]}, "autoMemoryDirectory": (self.project / OWN / "auto").as_posix()})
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
            self.assertEqual(settings["autoMemoryDirectory"], (project / OWN / "auto").as_posix())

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
        new = self.project / OWN / "auto" / "MEMORY.md"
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
        new = self.project / OWN / "auto"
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
        new = self.project / OWN / "auto" / "MEMORY.md"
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
        self.assertEqual((self.project / OWN / "auto" / "outer.md").read_text(), "outer")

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
        self.assertEqual((self.project / OWN / "auto" / "MEMORY.md").read_text(), "- old note")

    def test_a_read_only_exclude_file_does_not_stop_the_connection(self):
        self.git(self.project, "init", "-q")
        exclude = self.project / ".git" / "info" / "exclude"
        exclude.write_bytes(b"# caf\xe9\n")
        exclude.chmod(0o444)
        text = self.hook("SessionStart", **self.old_memory(self.project)[1])
        exclude.chmod(0o666)
        self.assertNotIn("systemMessage", text)
        self.assertTrue((self.project / OWN / "auto" / "MEMORY.md").exists())
        self.assertTrue((self.project / ".claude" / "settings.local.json").exists())

    # records

    def test_a_long_title_is_kept_and_shortened_only_in_lists(self):
        path = self.decide("word " * 60 + "end")
        self.assertIn("word end", path.read_text(encoding="utf-8"))
        self.assertNotIn("word end", self.mem("digest"))

    def test_one_record_can_retire_two(self):
        for link, *new in (("--replaces", "decision", "--by", "user"), ("--closes", "handoff")):
            text = "Why: y" if new[0] == "decision" else "Next: y"
            old = [self.record_id(Path(self.mem("new", *new, title, text=text))) for title in ("First old", "Second old")]
            self.assertIn("with the id zzzz", self.mem("new", *new, "Both", link, old[0], link, "zzzz", text=text, fails=True))
            self.assertIn("Second old", self.mem("list", new[0]))
            path = Path(self.mem("new", *new, "Both", link, old[0], link, old[1], text=text))
            self.assertNotIn(" old", self.mem("list", new[0]))
            self.assertNotIn("missing", self.mem("check"))
            path.write_text(path.read_text().replace(old[1], "zzzz"))
            self.assertRegex(self.mem("check"), "missing .*zzzz")
            path.unlink()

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
        self.assertEqual(list((self.project / "_team").glob("*s/*.md")), [])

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
        self.assertEqual([path.name for path in (self.project / OWN / "local" / "chats").iterdir()], [f"{CHAT}.md"])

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
        self.assertIn("_team", json.loads(self.hook("SubagentStart", agent_id="a1", agent_type="Explore"))["hookSpecificOutput"]["additionalContext"])
        self.hook("SubagentStop", agent_id="a1", agent_type="Explore", last_assistant_message="Found three files.")
        self.hook("SubagentStop", agent_id="a2", last_assistant_message="internal")
        reports = list((self.project / OWN / "local" / "reports").iterdir())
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
        path = self.project / "_team" / "format.json"
        path.write_text('{"schema": 1, "record_language": "French"}', encoding="utf-8-sig")
        self.assertIn("written in French", self.hook("SessionStart", source="startup"))

    def test_the_start_text_stays_short(self):
        self.hook("SessionStart", source="startup")
        folder = self.project / "_team"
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
        (self.project / "_team" / "format.json").write_text('{"schema": 99}')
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
        (self.project / OWN / "auto" / "MEMORY.md").write_text("- x\n" * 250)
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
    print(f"{len(results) - failed} of {len(results)} checks passed for {HARNESS.as_posix()}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(MemoryTest))
