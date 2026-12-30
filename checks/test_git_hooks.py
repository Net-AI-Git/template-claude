"""Runs real git commands against a throwaway server, as a chat and as the user's own terminal. Run: python tests/harness/test_git_hooks.py [check names]"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_memory import HARNESS, main

SETTINGS = json.loads((HARNESS / "settings.json").read_text(encoding="utf-8"))
SHELLS = {"bash": [shutil.which("bash"), "-c"], **({"powershell": ["powershell.exe", "-NoProfile", "-Command"]} if os.name == "nt" else {})}
COMMIT = "git commit -q --allow-empty"


class GitHooksTest(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="git hooks ")).resolve()  # with a blank in the name
        self.server, self.project, self.tree = (self.base / name for name in ("server.git", "project", "tree"))
        config = self.base / "gitconfig"
        config.write_text("[user]\nname = check\nemail = check@example.com\n[init]\ndefaultBranch = develop\n[advice]\ndetachedHead = false\n")
        self.env = {**os.environ, "GIT_CONFIG_GLOBAL": str(config), "GIT_CONFIG_NOSYSTEM": "1", "CLAUDE_PROJECT_DIR": str(self.project)}
        self.env.pop("CLAUDECODE", None)
        self.git(self.base, "init", "-q", "--bare", str(self.server))
        self.git(self.base, "init", "-q", str(self.project))
        shutil.copytree(HARNESS / "hooks", self.project / ".claude" / "hooks")
        self.git(self.project, "commit", "-q", "--allow-empty", "-m", "start")
        self.git(self.project, "remote", "add", "origin", str(self.server))
        self.git(self.project, "push", "-q", "origin", "develop", "develop:main")
        self.git(self.project, "worktree", "add", "-q", "-b", "feature/a", str(self.tree))
        self.git(self.tree, "commit", "-q", "--allow-empty", "-m", "only on the server from now on")
        self.git(self.tree, "push", "-q", "origin", "feature/a")
        self.git(self.tree, "reset", "-q", "--soft", "HEAD~1")
        self.git(self.tree, "commit", "-q", "--allow-empty", "-m", "own work")
        self.install()

    def tearDown(self):
        shutil.rmtree(self.base, ignore_errors=True)

    def git(self, folder, *arguments):
        return subprocess.run(["git", "-C", str(folder), *arguments], env=self.env, check=True, capture_output=True, text=True, encoding="utf-8").stdout.strip()

    def install(self):
        for group in SETTINGS["hooks"]["SessionStart"]:
            for hook in group["hooks"]:
                if "hooks/git/" in hook["command"]:
                    self.assertNotIn("matcher", group)
                    subprocess.run([shutil.which("bash"), "-c", hook["command"]], env=self.env, check=True, capture_output=True)

    def state(self):
        return self.git(self.server, "for-each-ref", "--format=%(refname) %(objectname)"), self.git(self.project, "rev-parse", "HEAD")

    def run_as(self, chat, command, folder=None, shell="bash"):
        """What the command printed, and whether it changed the server or the main folder."""
        before = self.state()
        result = subprocess.run([*SHELLS[shell], command], cwd=folder or self.tree, env={**self.env, **({"CLAUDECODE": "1"} if chat else {})}, capture_output=True, text=True, encoding="utf-8", errors="replace")
        return " ".join((result.stdout + result.stderr).split()), self.state() != before

    def refused(self, why, *commands, **where):
        for command in commands:
            said, changed = self.run_as(True, command, **where)
            self.assertFalse(changed, command)
            self.assertIn(why, said, command)

    def works(self, *commands, chat=True, **where):
        for command in commands:
            said, changed = self.run_as(chat, command, **where)
            self.assertTrue(changed, (command, said))

    # what QA found in the version that read the text of a command is among these
    def test_a_push_into_a_shared_branch_is_refused(self):
        self.refused("it goes straight into main", "git push origin HEAD:main", "git push origin HEAD:heads/main", "git.exe push origin HEAD:main" if os.name == "nt" else "git push origin HEAD:refs/heads/main",
                     f"{COMMIT} -m 'title\n\n# notes' && git push origin HEAD:main", f"{COMMIT} -m 'Don'\\''t ask' && git push origin HEAD:main && echo 'pushed'",
                     "git status # don't worry\ngit push origin HEAD:main # it's fine", f"\"{Path(sys.executable).as_posix()}\" -c \"import subprocess; subprocess.run(['git', 'push', 'origin', 'HEAD:main'])\"")
        self.refused("it goes straight into develop", "git push origin HEAD:develop")

    def test_a_push_that_overwrites_the_server_is_refused_and_no_way_around_is_offered(self):
        self.refused("a push by force is forbidden", "git push --force origin feature/a", "git push origin +feature/a", "git push -4f origin feature/a", "git -c alias.p=push p -f origin feature/a", "git push --mirr origin",
                     f"{COMMIT} -m \"Guard: deny `git push --force origin feature/a` for everyone\"")
        self.assertNotIn("--no-verify", self.run_as(True, "git push --force origin feature/a")[0])
        self.assertNotIn("--no-verify", self.run_as(True, "git push --force origin feature/a HEAD:main")[0])

    def test_deleting_a_branch_on_the_server_is_refused(self):
        self.refused("it deletes feature/a on the server", "git push origin --delete feature/a", "git push origin :feature/a")

    def test_a_refusal_holds_when_nobody_reads_it(self):
        for command in ("echo x > file && git add file && (git commit -m x && git push origin HEAD:main) 2>&1 | head -3", "git push -v --force origin feature/a 2>&1 | head -1", "git push -v origin --delete feature/a 2>&1 | head -1"):
            self.assertFalse(self.run_as(True, command)[1], command)
        self.assertFalse(self.run_as(True, f"(git log --oneline -1; sleep 1; {COMMIT} -m x) 2>&1 | head -1", folder=self.project)[1], "commit")

    def test_a_commit_outside_a_worktree_branch_is_refused(self):
        (self.project / "sub").mkdir()
        self.refused("this is not a branch in a worktree", f"{COMMIT} -m x", f"cd sub && {COMMIT} -m x", "git switch -q -c feature/b && " + f"{COMMIT} -m x", folder=self.project)
        self.refused("this is not a branch in a worktree", f"if cd ../project; then {COMMIT} -m x; fi", "git --git-dir ../project/.git --work-tree ../project commit -q --allow-empty -m x",
                     f"git switch -q --track origin/main && {COMMIT} -m x", f"git switch -q --detach && {COMMIT} -m x")

    @unittest.skipUnless("powershell" in SHELLS, "only on Windows")
    def test_the_same_in_powershell(self):
        self.refused("it goes straight into main", "git.exe push origin HEAD:main", shell="powershell")
        self.refused("a push by force is forbidden", "git push --for`ce origin feature/a", shell="powershell")
        self.refused("this is not a branch in a worktree", f"Push-Location ../project; {COMMIT} -m x", shell="powershell")
        self.works(f"{COMMIT} -m x; git push origin HEAD:feature/new", shell="powershell")

    def test_a_branch_in_a_worktree_is_free(self):
        self.works(f"{COMMIT} -m x && git push -u origin HEAD:feature/new  # no --force here", f"{COMMIT} -m y && git push origin HEAD:feature/new", "git tag v1 && git push origin v1",
                   f"git switch -q -c feature/c develop && {COMMIT} -m x && git push origin feature/c", f"{COMMIT} -F - <<'E' && git push origin feature/c\nUse a fence:\n```\ngit push --force origin main\n```\nE")
        (self.tree / "sub").mkdir()
        self.works(f"{COMMIT} -m x && git push origin feature/c", folder=self.tree / "sub")

    def test_the_user_can_let_it_through(self):
        self.works("git push --no-verify origin HEAD:main")
        self.works(f"{COMMIT} --no-verify -m x", folder=self.project)
        self.assertFalse([rule for rule in SETTINGS["permissions"]["ask"] if " commit" in rule or " push" in rule])  # they would ask in a worktree too

    def test_the_terminal_of_the_user_is_free(self):
        self.works("git push origin HEAD:main", "git push --force origin feature/a", "git push origin --delete feature/a", chat=False)
        self.works(f"{COMMIT} -m x", folder=self.project, chat=False)

    def test_it_reaches_every_repository_and_leaves_the_hooks_of_others(self):
        for name in ("service", "with own hook", "with own folder"):
            self.git(self.base, "init", "-q", str(self.project / name))
        (self.project / "with own hook" / ".git" / "hooks").mkdir(exist_ok=True)
        own = self.project / "with own hook" / ".git" / "hooks" / "pre-push"
        own.write_text("#!/bin/sh\nexit 0\n")
        self.git(self.project / "with own folder", "config", "core.hooksPath", ".husky")
        shutil.rmtree(self.project / ".git" / "hooks")
        self.env["CLAUDE_PROJECT_DIR"] = str(self.project)
        self.install()
        self.install()
        found = {path.relative_to(self.project).as_posix() for name in ("pre-push", "pre-commit") for path in self.project.glob(f"**/.git/hooks/{name}")}
        self.assertEqual(found, {".git/hooks/pre-push", ".git/hooks/pre-commit", "service/.git/hooks/pre-push", "service/.git/hooks/pre-commit", "with own hook/.git/hooks/pre-push", "with own hook/.git/hooks/pre-commit"})
        self.assertEqual(own.read_text(), "#!/bin/sh\nexit 0\n")

    def test_a_chat_that_starts_in_a_worktree_installs_them_too(self):
        shutil.rmtree(self.project / ".git" / "hooks")
        shutil.copytree(HARNESS / "hooks", self.tree / ".claude" / "hooks")
        self.env["CLAUDE_PROJECT_DIR"] = str(self.tree)
        self.install()
        self.refused("it goes straight into main", "git push origin HEAD:main")

    def test_scratch_files_have_their_folder_and_are_never_committed(self):
        scratch, harness = (self.project / "tests" / name for name in ("tmp", "harness"))
        self.env["CLAUDE_PROJECT_DIR"] = str(self.project)
        self.install()
        self.assertTrue(scratch.is_dir())
        self.assertFalse(harness.exists(), "nobody has the tests of the harness before they are copied")
        for folder in (scratch / "7", harness, self.project / "tests" / "of_a_service"):
            folder.mkdir()
            (folder / "test_x.py").write_text("x = 1\n")
        self.install()
        self.assertEqual(self.git(self.project, "status", "--porcelain", "--untracked-files=all", "tests"), "?? tests/of_a_service/test_x.py")
        shutil.rmtree(scratch)
        self.install()
        self.assertTrue((scratch / ".gitignore").is_file())

    def test_the_scripts_keep_their_line_endings_on_windows(self):
        for path in (HARNESS / "hooks" / "git").iterdir():
            self.assertNotIn(b"\r", path.read_bytes(), path.name)
        said = subprocess.run(["git", "-C", str(HARNESS), "check-attr", "eol", "hooks/git/pre-push"], capture_output=True, text=True).stdout
        self.assertIn("eol: lf", said)


if __name__ == "__main__":
    sys.exit(main(GitHooksTest))
