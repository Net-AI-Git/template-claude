"""Runs the tasks of the memory component against a stand-in for GitHub, in throwaway projects. Run: python checks/test_tasks.py [check names]
Everything runs in this process. No check starts gh or reaches a network."""
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from test_memory import MEM, PYTHON, MemoryTest, main

URL = "https://github.com/owner/project"


def load(name):
    """A copy for one check, because the checks run side by side."""
    spec = importlib.util.spec_from_file_location(f"{name}_under_check", MEM.parent / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class GitHub:
    """Answers what gh answers. `during` holds what somebody else does in the middle of a sync, by the call it follows."""

    def __init__(self, failure):
        self.failure, self.issues, self.labels, self.calls, self.during = failure, {}, set(), [], {}
        self.may_write, self.pull_requests, self.broken = True, {}, ()
        self.origin, self.moved = URL, {}  # what stands at an address where no Issue of owner/project is: an Issue that moved, or an error

    def run(self, root, name, *arguments, text=""):
        if name == "git":
            if not self.origin:
                raise self.failure("fatal: not a git repository")
            return f"{self.origin}.git"
        self.calls.append(arguments)
        if arguments[:2] == self.broken:
            raise self.failure("no network")
        answer = getattr(self, arguments[0])(*arguments[1:], text=text)
        self.during.pop(arguments[1] if arguments[0] == "issue" else "list" if "--paginate" in arguments else "", lambda: None)()
        return answer

    def api(self, *arguments, text):
        address, path = arguments[2].removeprefix("repos/"), arguments[2].partition("repos/owner/project")[2]
        if address in self.moved:
            if isinstance(self.moved[address], str):
                raise self.failure(self.moved[address])
            return json.dumps(self.moved[address])
        if not path:
            return json.dumps({"name": "owner/project", "url": URL, "push": self.may_write})
        chosen = self.issues.values() if path.startswith("/issues?") else [self.issues[path.rpartition("/")[2]]]
        return "\n".join(map(json.dumps, chosen))

    def add(self, title, body="", **fields):
        number = str(len(self.issues) + 1)
        self.issues[number] = {"number": int(number), "title": title, "body": body, "state": "open", "state_reason": None, "author_association": "OWNER",
                               "url": f"{URL}/issues/{number}", "labels": [], **fields}
        return self.issues[number]

    def issue(self, action, *arguments, text):
        option = {name: arguments[place + 1] for place, name in enumerate(arguments) if name.startswith("--")}
        assert option["--repo"] == "github.com/owner/project"
        label = option.get("--add-label") or option.get("--label")
        if label and label not in self.labels:
            raise self.failure(f"could not change the Issue: '{label}' not found")
        if action == "create":
            time.sleep(0.2)
            return self.add(option["--title"], text, labels=[label])["url"]
        issue = self.issues[arguments[0]]
        if action == "edit":
            issue["title"] = option.get("--title", issue["title"])
            issue["body"] = text if "--body-file" in option else issue["body"]
            issue["labels"] = [name for name in issue["labels"] if name not in option.get("--remove-label", "").split(",")] + ([label] if label else [])
        else:
            issue.update({"state": "open", "state_reason": None} if action == "reopen" else {"state": "closed", "state_reason": option["--reason"].replace(" ", "_")})
        return ""

    def label(self, action, name, *arguments, text):
        self.labels.add(name)
        return ""

    def pr(self, action, address, *arguments, text):
        return json.dumps({"state": self.pull_requests[address]})


class TaskTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="tasks-check-")).resolve()
        self.mem, issues = load("mem"), load("issues")
        self.github = GitHub(issues.GitHubError)
        issues.run, self.mem.github = self.github.run, lambda: issues
        self.mem.create_folder(self.root / "_memory")
        (self.root / "plans").mkdir()

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def sync(self, *names, **options):
        return "\n".join(self.mem.sync_with_github(self.root, names, **options))

    def write(self, name="a", state="approved", text="First text.", header=""):
        path = self.root / "plans" / name / f"{name}.md"
        path.parent.mkdir(exist_ok=True)
        path.write_text(f"---\nstate: {state}\n{header}---\n# {name}\n{text}\n", encoding="utf-8")
        return path

    def edit(self, path, old, new):
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new), encoding="utf-8")

    def synced(self, **options):
        """A document and its Issue that say the same."""
        path = self.write(**options)
        self.assertIn("Issue opened", self.sync())
        return path, self.github.issues[str(len(self.github.issues))]

    # both directions

    def test_a_task_gets_an_issue_that_holds_its_text_and_nothing_else(self):
        path, issue = self.synced()
        self.assertEqual((issue["title"], issue["body"], issue["labels"], issue["state"]), ("a", "First text.", ["approved"], "open"))
        self.assertIn(f"\nissue: {URL}/issues/1\n", path.read_text(encoding="utf-8"))
        before, self.github.calls = path.read_text(encoding="utf-8"), []
        self.assertEqual((self.sync(), path.read_text(encoding="utf-8"), len(self.github.calls)), ("", before, 2))

    def test_what_changes_in_the_document_reaches_the_issue(self):
        path, issue = self.synced()
        path.write_text(path.read_text(encoding="utf-8").replace("state: approved", "state: In-progress").replace("# a", "# b").replace("First", "Second"), encoding="utf-8")
        self.assertIn("Sent to GitHub: b: title, text, state", self.sync())
        self.assertEqual((issue["title"], issue["body"], issue["labels"]), ("b", "Second text.", ["in progress"]))
        for state, reason in (("done", "completed"), ("dropped", "not_planned"), ("approved", None)):
            self.mem.change_document(path, state=state)
            self.sync("a.md")
            self.assertEqual((issue["state_reason"], issue["labels"]), (reason, [] if reason else ["approved"]))
        self.assertEqual(self.sync(), "")

    def test_a_name_in_a_task_notifies_nobody_and_both_sides_stay_equal(self):
        path, issue = self.synced(text="Ask @someone or _@other_, see https://example.com/@someone.")
        shown = lambda: issue["body"].replace("\u200b", "|")
        self.assertEqual((shown(), self.sync()), ("Ask @|someone or _@|other_, see https://example.com/@someone.", ""))
        self.edit(path, "Ask", "Tell")
        self.sync()
        self.assertEqual(shown(), "Tell @|someone or _@|other_, see https://example.com/@someone.")
        issue["body"] += " Or @others."
        self.sync()
        self.assertIn("Tell @someone or _@other_, see https://example.com/@someone. Or @others.", path.read_text(encoding="utf-8"))
        self.assertEqual(self.sync(), "")
        for text, sent in (("|https://example.com|@name|", "|https://example.com|@|name|"), ("<https://example.com>@name", "<https://example.com>@|name"),
                           ("www.example.com/@name", "www.example.com/@name"), ("HTTPS://example.com/@name", "HTTPS://example.com/@name")):
            with self.subTest(text):
                self.write(text=text, name=str(len(self.github.issues)))
                self.sync()
                self.assertEqual(self.github.issues[str(len(self.github.issues))]["body"].replace("\u200b", "|"), sent)

    def test_what_changes_in_the_issue_reaches_the_document(self):
        path, issue = self.synced(header="owner: QA\n")
        self.edit(path, "# a", "A note.\n# a")
        issue.update(title="b", body="First text.\r\n\r\nAdded at the end, see #7", labels=["approved", "on hold", "help wanted"])
        self.assertIn("Taken from GitHub: a: title, text, state, approved -> on hold", self.sync())
        text = path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\nstate: on hold\nowner: QA\n") and text.endswith("---\nA note.\n# b\nFirst text.\n\nAdded at the end, see #7\n"), text)
        self.assertEqual(issue["labels"], ["on hold", "help wanted"])
        for change, state in (({"state": "closed", "state_reason": "completed"}, "done"), ({"state": "open"}, "idea"), ({"state": "closed", "state_reason": "duplicate"}, "dropped")):
            issue.update(change)
            self.sync()
            self.assertIn(f"\nstate: {state}\n", f"\n{path.read_text(encoding='utf-8')}")
        self.assertEqual(self.sync(), "")

    def test_an_issue_that_the_user_opens_becomes_a_task(self):
        self.write("same")
        self.github.add("same", "From the user, after #1")
        self.github.add("Ready", labels=["Approved"])
        self.github.add("Old", state="closed")
        self.assertIn("New from GitHub: approved: Ready (ready.md)", self.sync())
        self.assertIn("state: idea", (self.root / "plans" / "same-1" / "same-1.md").read_text(encoding="utf-8"))
        self.assertEqual((len(list((self.root / "plans").iterdir())), self.sync()), (3, ""))

    # nothing is lost

    def test_a_part_that_changed_on_both_sides_is_written_on_neither(self):
        path, issue = self.synced()
        self.edit(path, "First text.", "Text of the agent.")
        issue.update(body="Text of the user.", state="closed", state_reason="completed")
        self.assertIn("text changed in the document and on GitHub", self.sync())
        text = path.read_text(encoding="utf-8")
        self.assertTrue("state: done" in text and "Text of the agent." in text, text)
        self.assertEqual(issue["body"], "Text of the user.")
        self.assertIn("To settle: a: text", self.sync())
        self.edit(path, "Text of the agent.", "Text of both.")
        self.assertIn("Sent to GitHub: a: text", self.sync("a.md", is_settled=True))
        self.assertEqual((issue["body"], self.sync()), ("Text of both.", ""))

    def test_a_document_tied_by_hand_to_an_issue_that_says_something_else(self):
        self.github.add("a", "Text of the user.", labels=["approved"])
        path = self.write(header=f"issue: {URL}/issues/1\n")
        self.assertIn("To settle: a: text", self.sync())
        self.assertEqual(("First text." in path.read_text(encoding="utf-8"), self.github.issues["1"]["body"]), (True, "Text of the user."))

    def test_a_document_that_another_chat_saves_during_the_sync_is_kept(self):
        for moment, change in (("list", {"labels": ["on hold"]}), ("edit", {"title": "b", "labels": ["approved", "on hold"]})):
            path, issue = self.synced(name=moment)
            issue.update(change)
            self.github.during[moment] = lambda: self.edit(path, "First text.", "Text of another chat.")
            self.sync()
            self.assertIn("Text of another chat.", path.read_text(encoding="utf-8"), moment)
            self.sync()
            self.assertEqual((issue["body"], self.sync()), ("Text of another chat.", ""), moment)

    def test_a_text_that_another_chat_saves_while_the_issue_brings_one_is_kept(self):
        path, issue = self.synced()
        issue.update(body="Text of the user.", labels=["approved", "on hold"])
        self.github.during["edit"] = lambda: self.edit(path, "First text.", "Text of another chat.")
        self.assertIn("Left for the next sync: a: text", self.sync())
        self.assertIn("To settle: a: text", self.sync())
        self.assertEqual(("Text of another chat." in path.read_text(encoding="utf-8"), issue["body"]), (True, "Text of the user."))

    def test_an_issue_that_changes_during_the_sync_is_kept(self):
        path, issue = self.synced()
        self.edit(path, "First text.", "Text of the agent.")
        self.github.during["list"] = lambda: issue.update(body="Text of the user.")
        self.assertIn("To settle", self.sync())
        self.assertEqual(issue["body"], "Text of the user.")

    def test_a_sync_that_breaks_off_is_finished_by_the_next_one(self):
        path, issue = self.synced()
        self.edit(path, "First text.", "Second text.")
        self.mem.change_document(path, state="done")
        self.github.broken = ("issue", "close")
        self.assertIn("a was not synced: no network. The document is saved", self.sync())
        self.github.broken = ()
        self.sync()
        self.assertEqual((issue["body"], issue["state"], self.sync()), ("Second text.", "closed", ""))

    # where it must not write

    def test_without_github_the_task_is_saved_and_one_line_says_so(self):
        self.github.may_write = False
        self.write()
        self.assertIn("nothing was synced: this account may not write to", self.sync())
        environment = {"PATH": str(self.root), "SYSTEMROOT": "C:/Windows", "HOME": str(self.root.parent), "USERPROFILE": str(self.root.parent)}
        result = subprocess.run([PYTHON, "-I", "-S", "-X", "utf8", str(MEM), "new", "task", "Try it"], input=b"Because.", capture_output=True, cwd=self.root, env=environment)
        self.assertEqual(result.returncode, 0, result.stderr)
        path, line = result.stdout.decode("utf-8").splitlines()
        self.assertTrue(Path(path).is_file() and line.startswith("GitHub: nothing was synced: the git program is not installed"), line)

    # where the tasks are

    def test_the_tasks_can_be_in_another_repository_and_the_project_needs_no_git(self):
        self.github.origin = ""
        path = self.write()
        self.assertIn("nothing was synced: fatal: not a git repository", self.sync())
        for address, may_write, problem in (("github.com/owner/project", False, "may not write to"), ("project", True, "project is not a repository on GitHub")):
            self.github.may_write = may_write
            with self.assertRaisesRegex(self.mem.MemError, problem):
                self.run_command("repository", address)
        self.assertIn("nothing was synced: fatal: not a git repository", self.sync())
        self.run_command("repository", "github.com/owner/project")
        self.assertIn(f"Issue opened: a: {URL}/issues/1", self.sync())
        self.assertEqual((self.sync(), self.mem.read_format(self.root / "_memory")["record_language"]), ("", "English"))
        self.assertNotIn(URL, "".join(file.read_text(encoding="utf-8") for file in (self.root / ".claude").glob("**/*") if file.is_file()))
        self.github.may_write = False
        self.assertIn("nothing was synced: this account may not write to", self.sync())

    def move(self, path, issue, **changes):
        """The document names an Issue of another repository, which has moved to this one."""
        old = f"owner/old/issues/{issue['number'] + 40}"
        self.edit(path, f"issue: {issue['url']}", f"issue: https://github.com/{old}")
        self.github.moved[old] = issue
        issue.update(changes)

    def test_a_document_goes_with_its_issue_to_another_repository(self):
        (path, issue), (other, second) = self.synced(), self.synced(name="b")
        self.move(path, issue, body="First text, after #1.")
        self.move(other, second)
        self.edit(other, "First text.", "Text of the agent.")
        answer = self.sync()
        for line in (f"Issue moved: a: {URL}/issues/1", "Taken from GitHub: a: text", f"Issue moved: b: {URL}/issues/2", "Sent to GitHub: b: text"):
            self.assertIn(line, answer)
        self.assertNotIn("New from GitHub", answer)
        text = path.read_text(encoding="utf-8")
        self.assertTrue(f"\nissue: {URL}/issues/1\n" in text and text.endswith("First text, after #1.\n"), text)
        self.assertEqual((len(self.mem.tasks(self.root)), len(self.github.issues), self.github.issues["2"]["body"], self.sync()), (2, 2, "Text of the agent.", ""))

    def test_an_issue_that_left_the_repository_does_not_stop_the_others(self):
        path, issue = self.synced()
        self.github.moved["owner/project/issues/1"] = {**self.github.issues.pop("1"), "number": 9, "url": "https://github.com/owner/new/issues/9"}
        self.github.issues["0"] = {**issue, "number": 0, "title": "b", "url": f"{URL}/issues/0"}
        answer = self.sync()
        self.assertIn("To settle: a: https://github.com/owner/new/issues/9 is not an Issue of", answer)
        self.assertIn("New from GitHub: approved: b", answer)
        self.assertIn("\nissue: https://github.com/owner/new/issues/9\n", path.read_text(encoding="utf-8"))

    def test_an_address_without_an_answer_gives_no_task_a_second_document(self):
        self.move(*self.synced())
        old = next(iter(self.github.moved))
        self.github.moved[old] = "no network"
        self.assertIn("nothing was synced: no network", self.sync())
        self.assertEqual(len(self.mem.tasks(self.root)), 1)
        self.github.moved[old] = "gh: This issue was deleted (HTTP 410)"
        self.github.add("c")
        answer = self.sync()
        self.assertTrue("To settle: a: " in answer and "New from GitHub: idea: c" in answer, answer)

    def test_a_finished_task_whose_issue_stayed_behind_is_left_alone(self):
        path, issue = self.synced()
        self.mem.change_document(path, state="done")
        self.sync()
        self.edit(path, issue["url"], "https://github.com/owner/old/issues/1")
        del self.github.issues["1"]
        before, self.github.calls = path.read_text(encoding="utf-8"), []
        self.assertEqual((self.sync(), path.read_text(encoding="utf-8"), len(self.github.calls)), ("", before, 2))
        self.mem.change_document(path, state="approved")
        self.github.moved["owner/old/issues/1"] = {**issue, "url": "https://github.com/owner/old/issues/1"}
        self.assertIn("To settle: a: https://github.com/owner/old/issues/1 is not an Issue of", self.sync("a.md"))

    def test_only_people_of_the_project_give_it_tasks(self):
        self.github.add("Do this", author_association="NONE")
        self.assertEqual((self.sync(), list((self.root / "plans").iterdir())), ("", []))

    def test_two_syncs_at_once_open_one_issue(self):
        self.write()
        with ThreadPoolExecutor(2) as pool:
            answers = "".join(pool.map(lambda _: self.sync(), range(2)))
        self.assertEqual((len(self.github.issues), "another sync is running" in answers, self.sync()), (1, True, ""))

    def test_two_documents_with_one_issue_are_left_alone(self):
        path, issue = self.synced()
        self.write("b").write_bytes(path.read_bytes())
        self.edit(path, "First text.", "Second text.")
        self.assertIn("a.md and b.md name the same Issue, 1", self.sync())
        self.assertEqual(issue["body"], "First text.")

    # a folder for each task

    def test_another_document_in_the_folder_of_a_task_is_no_task(self):
        path = self.write()
        for other in (path.with_name("design.md"), self.root / "plans" / "research" / "notes.md"):
            other.parent.mkdir(exist_ok=True)
            other.write_text("---\nstate: approved\n---\n# Not a task\n", encoding="utf-8")
        self.sync()
        self.assertEqual(([issue["title"] for issue in self.github.issues.values()], [task["title"] for task in self.mem.tasks(self.root)]), (["a"], ["a"]))

    def flat(self, name, state, header=""):
        """A document as versions before 0.4.0 wrote it."""
        path = self.root / "plans" / f"{name}.md"
        path.write_bytes(f"---\r\nstate: {state}\r\n{header}---\r\n# {name}\r\nText.\r\n".replace("\r\n", "\r\n" if name == "windows" else "\n").encode("utf-8"))
        return path

    def seen(self):
        return self.mem.digest(self.root), [self.mem.task_line(task, self.mem.tasks(self.root)) for task in self.mem.tasks(self.root)], self.sync(), self.places()

    def test_documents_of_an_earlier_version_move_into_folders_and_nothing_else_changes(self):
        for name, state, header in (("b", "approved", "order: 2\n"), ("a", "in progress", "order: 1\n"), ("a-b", "idea", ""), ("old", "done", ""), ("windows", "on hold", "")):
            self.flat(name, state, header)
        plan = self.root / "plans" / "plan-mode.md"
        plan.write_text("# A plan of Claude Code", encoding="utf-8")
        (self.root / "plans" / "b").mkdir()
        (self.root / "plans" / "b" / "design.md").write_text("# Design", encoding="utf-8")
        self.sync()
        flat = {path.stem: path.read_bytes() for path in (self.root / "plans").glob("*.md") if path != plan}
        before, count = self.seen(), len(self.github.issues)
        with self.assertRaisesRegex(self.mem.MemError, "a task with this name exists"):
            self.mem.new_task(self.root, "Old", "Again.")
        for _ in range(2):
            self.run_command("folders")
            self.assertEqual((self.seen(), len(self.github.issues)), (before, count))
            self.assertEqual({path.stem: path.read_bytes() for path in (self.root / "plans").glob("*/*.md") if path.stem == path.parent.name}, flat)
            self.assertEqual([path.name for path in (self.root / "plans").iterdir() if path.is_file()], ["plan-mode.md"])

    def test_a_move_that_broke_off_is_finished_and_another_text_is_never_overwritten(self):
        for name in ("same", "other"):
            old = self.flat(name, "approved")
            self.write(name).write_bytes(old.read_bytes())
        self.edit(old, "Text.", "Changed.")
        self.run_command("folders")
        self.assertEqual([path.name for path in (self.root / "plans").glob("*.md")], ["other.md"])
        self.assertIn("Changed.", old.read_text(encoding="utf-8"))
        self.assertIn("Text.", (self.root / "plans" / "other" / "other.md").read_text(encoding="utf-8"))

    def test_no_document_moves_during_a_sync(self):
        old = self.flat("a", "approved")
        self.github.during["list"] = lambda: self.assertRaisesRegex(self.mem.MemError, "a sync is running", self.run_command, "folders")
        self.sync()
        self.assertTrue(old.is_file())
        self.run_command("folders")
        self.assertEqual((old.exists(), self.sync(), len(self.github.issues)), (False, "", 1))

    # order, ties and the reminder

    def test_every_chat_sees_the_order_and_what_comes_next(self):
        for name, state, created in (("late", "approved", "2026-01-03"), ("early", "approved", "2026-01-02"), ("now", "in progress", "2026-01-04"), ("later", "idea", "2026-01-01")):
            self.write(name, state, header=f"created: {created}\n")
        lines = ["1. in progress: now (now.md)", "2. approved: early (early.md)", "3. approved: late (late.md)", "Next: early (early.md)"]
        self.assertIn("\n".join(lines), self.mem.digest(self.root))
        self.mem.command_next(self.root, self.mem.parse_arguments(["next", "late"]))
        self.assertIn("1. approved: late (late.md)\n2. in progress: now (now.md)\n3. approved: early (early.md)\nNext: late (late.md)", self.mem.digest(self.root))
        with self.assertRaisesRegex(self.mem.MemError, "is not open"):
            self.mem.command_next(self.root, self.mem.parse_arguments(["next", "later"]))

    def run_command(self, *arguments):
        self.mem.COMMANDS[arguments[0]](self.root, self.mem.parse_arguments(arguments))

    def places(self):
        """The labels with a place, by the title of the Issue."""
        return {issue["title"]: " ".join(label for label in issue["labels"] if label.startswith("order: ")) for issue in self.github.issues.values()}

    def test_only_next_writes_places_and_every_open_issue_gets_one(self):
        for name, state in (("a", "approved"), ("b", "approved"), ("c", "in progress"), ("d", "idea")):
            self.write(name, state)
        self.sync()
        self.assertEqual(self.places(), {"a": "", "b": "", "c": "", "d": ""})
        self.run_command("next", "b")
        after = {"a": "order: 3", "b": "order: 1", "c": "order: 2", "d": ""}
        self.assertEqual(self.places(), after)
        self.run_command("state", "b", "done")
        self.write("e")
        self.github.calls = []
        self.assertIn("Issue opened: e", self.sync())
        self.assertEqual((self.places(), [call[1] for call in self.github.calls if call[0] == "issue"]), ({**after, "e": ""}, ["create"]))
        self.run_command("next", "a")
        self.assertEqual(self.places(), {"a": "order: 1", "b": "", "c": "order: 2", "d": "", "e": "order: 3"})
        self.github.calls = []
        self.assertEqual((self.sync(), len(self.github.calls)), ("", 2))

    def test_a_label_that_was_changed_by_hand_counts(self):
        for name in "ab":
            self.write(name)
        self.sync()
        self.run_command("next", "a")
        labels, order = self.github.issues["1"]["labels"], lambda: [task["title"] for task in self.mem.queue(self.mem.tasks(self.root))]
        labels[:] = ["approved", "Order: 7", "help wanted", "order: by phone"]
        self.assertEqual((self.sync(), order()), ("Taken from GitHub: the order of the tasks", ["b", "a"]))
        labels[1] = "order: 2"
        same = "To settle: a.md and b.md have the same place, 2. Put the one that comes first there, with: next"
        self.assertEqual((self.sync(), self.sync()), (f"Taken from GitHub: the order of the tasks\n{same}", same))
        self.run_command("next", "b")
        self.assertEqual((self.sync(), order(), self.places()), ("", ["b", "a"], {"a": "order: 2 order: by phone", "b": "order: 1"}))
        labels.remove("order: 2")
        self.assertEqual((self.sync(), order(), self.places()), ("", ["b", "a"], {"a": "order: by phone", "b": "order: 1"}))

    def test_an_order_that_did_not_reach_github_is_reported(self):
        for name in "ab":
            self.write(name)
        self.sync()
        self.run_command("next", "a")
        lock = self.root / "_memory" / "local" / "sync.lock"
        for start, end in ((lambda: setattr(self.github, "broken", ("issue", "edit")), lambda: setattr(self.github, "broken", ())),
                           (lambda: setattr(self.github, "origin", ""), lambda: setattr(self.github, "origin", URL)), (lock.touch, lock.unlink)):
            start()
            with mock.patch.object(self.mem, "print", create=True) as printed:
                self.run_command("next", "b")
            end()
            self.assertTrue(printed.call_args[0][0].startswith("1. approved: b") and printed.call_args[0][0].endswith(self.mem.ORDER_NOT_SAVED), printed.call_args)
            self.assertEqual((self.sync(), self.places()), ("Taken from GitHub: the order of the tasks", {"a": "order: 1", "b": "order: 2"}))

    # two computers with one order

    def on(self, computer, *arguments):
        """A sync there, or a command. Both computers have their own documents, and the Issues in common."""
        root, self.root = self.root, self.root / computer
        try:
            self.mem.create_folder(self.root / "_memory")
            if not arguments:
                return self.sync()
            with mock.patch.object(self.mem, "print", create=True) as printed:
                self.run_command(*arguments)
            return printed.call_args[0][0]
        finally:
            self.root = root

    def order(self, computer):
        return " ".join(task["title"] for task in self.mem.queue(self.mem.tasks(self.root / computer)))

    def two_computers(self):
        """The Issues c, a, b, d in this order on both, with a gap in the numbers. d has no place yet."""
        for name in "abc":
            self.github.add(name, labels=["approved", f"order: {'bca'.index(name) + 2}"])
        self.github.issues["3"]["labels"][1] = "order: 1"
        self.github.add("d", labels=["in progress"])
        self.github.labels = {"approved", "in progress", *(f"order: {place}" for place in range(1, 9))}
        return self.places()

    def settled(self):
        self.two_computers()
        for computer in ("one", "two"):
            self.on(computer)
        self.on("one", "next", "c")
        self.on("two")
        self.assertEqual((self.order("one"), self.order("two")), ("c b a d", "c b a d"))

    def test_a_computer_without_documents_takes_the_order_and_changes_no_label(self):
        before = self.two_computers()
        self.github.calls = []
        for computer in ("one", "two", "one", "two"):
            self.on(computer)
            self.assertEqual((self.order(computer), self.places()), ("c b a d", before))
        self.assertEqual([call for call in self.github.calls if call[0] != "api"], [])

    def test_a_new_order_on_one_computer_reaches_the_other(self):
        self.settled()
        self.on("one", "next", "a", "d")
        after = self.places()
        self.assertEqual(after, {"a": "order: 1", "d": "order: 2", "c": "order: 3", "b": "order: 4"})
        self.assertEqual((self.on("two"), self.order("two"), self.places()), ("Taken from GitHub: the order of the tasks", "a d c b", after))
        self.on("two", "state", "a", "done")
        self.assertEqual((self.on("one"), self.order("one"), self.places()), ("Taken from GitHub: a: state, approved -> done", "d c b", after))
        self.assertEqual((self.on("two"), self.on("one")), ("", ""))

    def test_the_first_next_after_the_update_counts(self):
        """Versions before 0.4.1 wrote the labels and left no place in the documents."""
        for place, name in enumerate("abc", 1):
            self.write(name, header=f"issue: {self.github.add(name, 'First text.', labels=['approved', f'order: {place}'])['url']}\n")
        self.run_command("next", "c")
        self.assertEqual((self.places(), self.sync()), ({"c": "order: 1", "a": "order: 2", "b": "order: 3"}, ""))

    def test_a_computer_that_does_not_know_a_new_issue_keeps_its_place(self):
        self.settled()
        self.github.add("z", labels=["approved"])
        self.on("one")
        self.on("one", "next", "z")
        after = self.places()
        self.on("two", "state", "a", "in progress")
        self.assertEqual(self.places(), after)
        self.on("one", "next", "b", "z")
        self.on("two", "next", "a")
        self.assertEqual((self.on("one"), self.order("one"), self.order("two")), ("Taken from GitHub: the order of the tasks", "a b z c d", "a b z c d"))

    def test_a_sync_while_the_other_computer_writes_its_order_undoes_nothing(self):
        for written in range(1, 6):
            with self.subTest(written=written):
                self.tearDown()
                self.setUp()
                for place, name in enumerate("abcdef", 1):
                    self.github.add(name, labels=["approved", f"order: {place}"])
                for computer in ("one", "two", "one", "two"):
                    self.on(computer)
                sync = lambda: self.on("two")
                for _ in range(written - 1):
                    sync = lambda after=sync: self.github.during.update(edit=after)
                self.github.during["edit"] = sync
                self.on("one", "next", "e")
                self.assertEqual(self.github.during, {})
                for computer in ("two", "one", "two"):
                    self.on(computer)
                self.assertEqual((self.order("one"), self.order("two")), ("e a b c d f", "e a b c d f"))
                self.assertEqual(self.places(), {name: f"order: {place}" for place, name in enumerate("eabcdf", 1)})

    def test_an_order_that_breaks_off_is_said_on_both_computers(self):
        self.settled()
        self.github.during["edit"] = lambda: setattr(self.github, "broken", ("issue", "edit"))
        self.assertIn(self.mem.ORDER_NOT_SAVED, self.on("one", "next", "b"))
        self.github.broken = ()
        for computer in ("two", "one"):
            self.assertIn("To settle: b.md and c.md have the same place, 2", self.on(computer))
        self.on("one", "next", "b")
        self.assertEqual((self.on("two"), self.on("one"), self.order("two"), self.order("one")), ("", "", "b c a d", "b c a d"))

    def test_a_follow_up_shows_what_it_continues(self):
        self.synced(name="first")
        self.assertEqual(self.mem.tie(self.root, ["#1"]), "Follows: #1 (first.md)")
        self.write("second", text="Follows: first.md")
        self.write("third", text="It broke after #1.")
        text = self.mem.digest(self.root)
        self.assertTrue(all(f"approved: {name} ({name}.md, follows first.md)" in text for name in ("second", "third")), text)
        self.assertEqual(self.mem.tie(self.root, ["second", "first"]), "Follows: second.md, #1 (first.md)")

    def test_a_merged_task_that_is_still_open_is_reported_until_it_is_closed(self):
        merged = "https://github.com/other/repository/pull/4"
        self.github.pull_requests = {merged: "MERGED", f"{URL}/pull/4": "OPEN"}
        path = self.write(header=f"pr: {merged}\n")
        self.write("b", header=f"pr: {URL}/pull/4\n")
        self.sync()
        self.assertEqual(self.sync(), f"Merged and still open: a: {merged}")
        self.mem.change_document(path, state="done")
        self.assertNotIn("Merged", self.sync())


if __name__ == "__main__":
    sys.exit(main(TaskTest))
