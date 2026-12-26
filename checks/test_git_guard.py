"""Feeds commands to the git guard, in throwaway repositories and with a stand-in for GitHub. No command is run. Run: python checks/test_git_guard.py [check names]"""
import atexit
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_memory import PYTHON, main

HARNESS = Path(__file__).resolve().parent.parent
GUARD = HARNESS / "hooks" / "git_guard.py"
PULL = "https://github.com/owner/project/pull/"
PULL_REQUESTS = {"1": "develop", "2": "develop", "3": "main", "4": "develop"}
REVIEWS = {"1": "user_review: no", "2": "user_review: yes", "3": "user_review: no", "4": "owner: QA"}
LAB = Path(tempfile.mkdtemp(prefix="guard check ")).resolve()  # with a blank in the name
COPY, TREE, ON_MAIN, ALONE = (LAB / name for name in ("copy", "tree", "tree-on-main", "alone"))
MESSAGE = "git commit -q -F - <<'E'\nIt's about git push --force origin main\n# main\nE\n"


def git(folder, *arguments):
    subprocess.run(["git", "-c", "user.name=check", "-c", "user.email=check@example.com", "-C", str(folder), *arguments], check=True, capture_output=True)


def build():
    atexit.register(shutil.rmtree, LAB, ignore_errors=True)
    for folder, branch in ((COPY, "develop"), (ALONE, "work")):
        (folder / "sub").mkdir(parents=True)
        git(folder, "init", "-q", "-b", branch)
        git(folder, "commit", "-q", "--allow-empty", "-m", "start")
    git(COPY, "worktree", "add", "-q", "-b", "feature/my-fix", str(TREE))
    git(COPY, "worktree", "add", "-q", "-b", "main", str(ON_MAIN))
    (TREE / "sub").mkdir()
    for folder in ("_memory/team", "plans"):
        (COPY / folder).mkdir(parents=True)
    (COPY / "_memory" / "format.json").write_text('{"schema": 1, "record_language": "English"}')
    for chat, role in (("lead", "Team Lead"), ("engineer", "AI Engineer")):
        (COPY / "_memory" / "team" / f"{chat}.md").write_text(f"---\nname: {role}\nrole: {role}\nchat: {chat}\n---\n# {role}\n")
    for number, review in REVIEWS.items():  # the text of a task, which comes from GitHub too, must not count as its header
        (COPY / "plans" / f"{number}.md").write_text(f"---\nstate: in progress\npr: {PULL}{number}\n{review}\n---\n# Task\nuser_review: no\n")
    os.environ["CLAUDE_PROJECT_DIR"] = str(COPY)
    spec = importlib.util.spec_from_file_location("git_guard_under_check", GUARD)
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    ask_git = guard.ask_program

    def ask_program(folder, *command):
        if command[0] == "git":
            return ask_git(folder, *command)
        number = command[3].rpartition("/")[2]
        return [PULL_REQUESTS[number], PULL + number] if number in PULL_REQUESTS else []
    guard.ask_program = ask_program
    return guard


guard = build()


class GuardTest(unittest.TestCase):
    def expect(self, decision, commands, folder=TREE, chats=("outside", "lead", "engineer")):
        for command in commands:
            for chat in chats:
                verdict = guard.decide({"session_id": chat, "cwd": str(folder), "tool_input": {"command": command}})
                self.assertEqual((verdict or ("free",))[0], decision, (command, Path(folder).name, chat, verdict))

    def test_commit_and_push_are_free_on_a_branch_in_a_worktree(self):
        self.expect("free", ["git commit -m x", "git add . && git commit -m x && git push", "git push -u origin HEAD", "git push -u origin feature/my-fix 2>&1 | tail -3",
                             "git push origin main:feature/my-fix", "git push origin v1.0", "git push --follow-tags", "git switch -c other && git commit -m x", "cd sub && git commit -m x"])
        self.expect("free", ["git commit -m x"], TREE / "sub")
        self.expect("free", [f"git -C '{TREE}' commit -m x", f"cd '{TREE.as_posix()}' && git commit -m x && git push", f"Set-Location '{TREE}'; git push"], COPY)

    def test_a_text_that_only_talks_about_a_push_is_free(self):
        self.expect("free", [MESSAGE, MESSAGE + "git push", "git commit -m 'push --force to main'", "git commit -m @'\nIt's git push -f\n'@",
                             'git commit -m "$(cat <<\'EOF\'\nIt\'s "git push -f"\nEOF\n)"', "gh pr create --base develop --title 'gh pr merge 1' --body x"])

    def test_other_git_commands_are_left_alone(self):
        self.expect("free", ["git status; git log main", "git pull", "git merge feature/my-fix", "git stash push -f", "git fetch --force", "gh pr view 1", "ls main"], COPY)

    def test_outside_a_worktree_branch_they_ask(self):
        self.expect("ask", ["git commit -m x", MESSAGE, "git add . && git commit -m x", "git push origin feature/my-fix"], COPY)
        for folder in (COPY / "sub", ON_MAIN, ALONE, LAB):
            self.expect("ask", ["git commit -m x"], folder)
        self.expect("ask", [f"git -C '{COPY}' commit -m x", f"cd '{COPY.as_posix()}' && git commit -m x", "git switch main && git commit -m x", "git checkout - && git push", "cd nowhere && git commit -m x"])

    def test_what_cannot_be_told_and_what_deletes_asks(self):
        self.expect("ask", ["git push --all", "git push origin $BRANCH", "git push $ARGUMENTS", "git push origin ${BRANCH}", "git push origin --delete old", "git push -d origin old", "git push origin :old"])

    def test_a_push_into_a_shared_branch_asks_and_is_denied_to_the_other_members(self):
        commands = ["git push origin main", "git push origin HEAD:develop", "git push origin feature/my-fix:refs/heads/main", "git push origin 'main' 2>&1 | tail -3", 'echo "$(git push origin main)"',
                    "x=$(git push origin main)", "if true; then git push origin main; fi", "timeout 30 git -c a.b=c push origin main", MESSAGE + "git push origin main",
                    "git commit -F - <<'E' && git push origin main\ntext\nE", "# don't\ngit push origin main\necho 'x'", f"git -C '{COPY}' push"]
        self.expect("ask", commands, chats=("outside", "lead"))
        self.expect("deny", commands, chats=("engineer",))
        self.expect("ask", ["git push"], COPY, chats=("outside", "lead"))
        self.expect("deny", ["git push"], COPY, chats=("engineer",))

    def test_a_push_by_force_is_denied_to_everyone(self):
        for folder in (TREE, COPY):
            self.expect("deny", ["git push --force", "git push -f origin x", "git push origin x -f", "git push -uf origin x", "git push --force-with-lease=x:1 origin x", "git push origin +x", "git push origin '+x:y'",
                                 "git push --mirror", f"git -C '{TREE}' push origin x --force", "git -c a.b=c push -f", "git commit -m x && git push -f", "echo $(git push -f)", "git push \\\n  --force origin x"], folder)

    def test_only_the_lead_merges_and_asks_unless_the_user_gave_it_up_for_this_task(self):
        self.expect("free", ["gh pr merge 1 --merge", f"gh pr merge {PULL}1", "gh pr merge --repo=owner/project -b 'see 2' 1", "gh pr merge -R owner/project 1"], chats=("lead",))
        self.expect("ask", ["gh pr merge 2 --merge", "gh pr merge 3", "gh pr merge 4", "gh pr merge 9", "gh pr merge", "gh pr merge 1 && gh pr merge 2", "for n in 1; do gh pr merge $n; done"], chats=("lead",))
        self.expect("ask", ["gh pr merge 1"], chats=("outside",))
        self.expect("deny", ["gh pr merge 1", "cd sub && gh pr merge 2 --merge"], chats=("engineer",))

    def test_the_hook_as_claude_code_runs_it(self):
        settings = json.loads((HARNESS / "settings.json").read_text(encoding="utf-8"))
        hooks = [hook for group in settings["hooks"]["PreToolUse"] for hook in group["hooks"] if GUARD.name in hook["command"]]
        self.assertEqual({(hook["if"], hook["onFailure"]) for hook in hooks}, {(f"{shell}({what} *)", "block") for shell in ("Bash", "PowerShell") for what in ("git", "gh pr merge")})
        self.assertFalse([rule for rule in settings["permissions"]["ask"] if "git commit" in rule or "git push" in rule or "gh pr" in rule])  # a rule asks also where the hook does not
        event = {"session_id": "engineer", "cwd": str(TREE), "tool_input": {"command": "git push origin main"}}
        result = subprocess.run([PYTHON, str(GUARD)], input=json.dumps(event).encode("utf-8"), capture_output=True)
        self.assertEqual(json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"], "deny", result.stderr)


if __name__ == "__main__":
    sys.exit(main(GuardTest))
