"""Pushes the memory folder to a throwaway repository on this computer, with real git and a stand-in for what GitHub answers. Run: python tests/harness/test_share.py [check names]
No check reaches a network."""
import json
import os
import random
import shutil
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from test_memory import CHAT, COMPONENT, MEM, PYTHON, MemoryTest, main

URL = "https://github.com/owner/team"
GH = '''import json, sys
from pathlib import Path
state = json.loads((Path(__file__).parent / "github.json").read_text())
if sys.argv[1:2] == ["api"]:
    with open(Path(__file__).parent / "calls.txt", "a") as calls:
        calls.write(sys.argv[4] + "\\n")
    answer = state.get(sys.argv[4])
    if not answer:
        sys.exit("error connecting to api.github.com")
    print(json.dumps({"name": sys.argv[4][6:], "url": "https://github.com/" + sys.argv[4][6:], "push": True, **answer}))
'''
# Every form once. {W} is a made-up password and {K} a made-up key: filled in here, so that no search finds them in this file
W, K = "Sesame" + "-1234", "aB3dE9fG2h"
FORMS = """
password = {W}
**Password:** {W}
**API key**: {W}
- `password`: `{W}`
| password | {W} |
DB_PASS={W}
SMTP_PASS: {W}
PASSWORD='$ecret-{K}'
PASSWORD=ab12
'password' => '{W}'
password -> {W}
Password (prod): {W}
password for db: {W}
password_prod={W}
"api_key": "{W}"
client_secret: {W}
SECRET_KEY_BASE={K}{K}
ENCRYPTION_KEY={K}{K}
export TOKEN={K}
aws_secret_access_key = {K}{K}{K}{K}
AccountKey={K}{K}{K}==
\u05e1\u05d9\u05e1\u05de\u05d4: {W}
<password>{W}</password>
tool --password {W}
curl -u admin:{W} https://x.example
mysql -u root -p{W}
sshpass -p {W} ssh x
machine x login y password {W}
postgres://admin:{W}@db.example.com/x
Authorization: Bearer {K}{K}
Authorization: Basic {K}{K}=
eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.{K}{K}
ghp_{K}{K}{K}{K}
github_pat_{K}{K}{K}{K}
sk-ant-api03-{K}{K}{K}
sk-proj-{K}{K}{K}
AKIAIOSF{K}EX
AIza{K}{K}{K}{K}
xoxb-123456789012-{K}
{\\"password\\": \\"{W}\\"}
{"log": "one\\nghp_{K}{K}{K}"}
{"log": "one\\nDB_PASS={W}"}
- name: DB_PASSWORD§  value: {W}
{"name": "DB_PASSWORD", "value": "{W}"}
| **Password:** | {W} |
password1: {W}
PASSWORD2={W}
password is: {W}
Password of admin: {W}
password for the big database of the customer: {W}
dbPass: "{W}"
dbPass = "{W}"
config["password"] = "{W}"
os.environ["DB_PASSWORD"] = "{W}"
os.getenv("DB_PASSWORD", "{W}")
password: str = "{W}"
password: str | None = "{W}"
ENV DB_PASSWORD {W}
docker login -u bob -p {W}
tool --db-password {W}
tool --client-secret {W}
tool --access-token {W}
CREATE USER bob WITH PASSWORD '{W}'
CREATE USER bob IDENTIFIED BY '{W}'
Authorization: Token {W}
hvs.{K}{K}{K}
ntn_{K}{K}{K}
lin_api_{K}{K}{K}
figd_{K}{K}{K}
glsa_{K}{K}{K}
nvapi-{K}{K}{K}
sbp_{K}{K}{K}
shpat_{K}{K}{K}
NRAK-{K}{K}{K}
dp.pt.{K}{K}{K}
jina_{K}{K}{K}
e2b_{K}{K}{K}
csk-{K}{K}{K}
AGE-SECRET-KEY-1{K}{K}{K}
1//0g{K}{K}{K}
PMAK-{K}{K}{K}
tskey-{K}{K}{K}
glrt-{K}{K}{K}
ATBB{K}{K}{K}
https://discord.com/api/webhooks/123456789/{K}{K}{K}
password:§{W}
Password:§§```text§{W}§```
**DB password**:§§- `{W}`
token =§    "{W}"
password:¤{W}
password¤: {W}
סיסמא: {W}
סיסמת הדאטהבייס: {W}
הסיסמה לשרת: {W}
password: <ab>{W}
password: [ab]{W}
password = ${ab}{W}
password: (ab){W}
pass={W}
gsk_{K}{K}{K}{K}{K}
hf_{K}{K}{K}{K}
lsv2_pt_{K}{K}{K}{K}_{K}
tvly-{K}{K}{K}
pcsk_{K}{K}{K}{K}{K}
xai-{K}{K}{K}{K}{K}{K}{K}
pplx-{K}{K}{K}{K}
r8_{K}{K}{K}{K}
pa-{K}{K}{K}{K}
glpat-{K}{K}
npm_{K}{K}{K}{K}
dckr_pat_{K}{K}{K}
dop_v1_{K}{K}{K}{K}{K}{K}
pypi-AgEIcHlwaS5vcmc{K}{K}{K}
ATATT3{K}{K}{K}
dapi{H}{H}
sk_live_{K}{K}{K}
whsec_{K}{K}{K}
SG.{K}{K}.{K}{K}{K}{K}
123456789:AA{K}{K}{K}abc
abc8Q~{K}{K}{K}abcd
https://x.blob.core.windows.net/c?sv=2023&sig={K}{K}{K}{K}%3D
-----BEGIN RSA {P} KEY-----
"""
MADE_UP = [line.replace("{W}", W).replace("{K}", K).replace("{H}", "0123456789abcdef").replace("{P}", "PRIVATE").replace("§", "\n").replace("¤", "\u00a0") for line in FORMS.strip().splitlines()]
GITHUB, AWS, SLACK = (next(line for line in MADE_UP if line.startswith(start)) for start in ("ghp_", "AKIA", "xoxb-"))
HARMLESS = """The password is not written here. token: <your token>, password = ${PASSWORD}, password: $DB_PASSWORD, token = $(cat file), api_key: [see below]
tokens: 120000, 59 of 59 pass, sk-learn, https://example.com:443/a@b, docker run -u 1000:1000, password: "", secret: {{ vault }}, pass: 12 checks, password = ...
password:

The next part of the text has 12 words. Token:
- step one
["password", "username"], data.get("token", ""), the password of the user, ENV PATH /usr/local/bin, a token is needed here, docker login, max_tokens: 4096
"""


class ShareTest(unittest.TestCase):
    git, mem, hook, decide, files, tearDown = (getattr(MemoryTest, name) for name in ("git", "mem", "hook", "decide", "files", "tearDown"))

    def setUp(self):
        MemoryTest.setUp(self)
        self.server, self.bin = self.base / "server.git", self.base / "bin"
        self.bin.mkdir()
        self.git(self.base, "init", "-q", "--bare", str(self.server))
        config = self.base / "gitconfig"
        config.write_text(f'[url "{self.server.as_uri()}"]\n\tinsteadOf = {URL}\n[core]\n\tautocrlf = true\n')
        (self.bin / "gh.py").write_text(GH)
        if os.name == "nt":
            (self.bin / "gh.cmd").write_text(f'@"{PYTHON}" "%~dp0gh.py" %*\n')
        else:
            (self.bin / "gh").write_text(f'#!/bin/sh\nexec "{PYTHON}" "{self.bin}/gh.py" "$@"\n')
            (self.bin / "gh").chmod(0o755)
        self.env.update(PATH=f"{self.bin}{os.pathsep}{os.environ['PATH']}", GIT_CONFIG_GLOBAL=str(config), GIT_CONFIG_NOSYSTEM="1")
        self.github(visibility="private")
        self.team = self.project / "_team"

    def github(self, **answer):
        (self.bin / "github.json").write_text(json.dumps({"repos/owner/team": answer, "repos/owner/other": {"visibility": "private"}}))

    def turn(self, project=None):
        """What the chat is told after the background hook at the end of a turn."""
        project = project or self.project
        result = subprocess.run([PYTHON, str(MEM), "hook", "push"], input=json.dumps({"hook_event_name": "Stop", "session_id": CHAT, "cwd": str(project)}).encode(), capture_output=True, cwd=project,
                                env={**self.env, "CLAUDE_PROJECT_DIR": str(project)})
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        return json.loads(result.stdout)["systemMessage"] if result.stdout else ""

    def there(self, server=None):
        """The files in the repository, with their content."""
        server = server or self.server
        if not self.git(server, "for-each-ref"):
            return {}
        target = self.base / f"clone-{time.time_ns()}"
        self.git(self.base, "clone", "-q", "-b", "main", str(server), str(target))
        return {name: content for name, content in self.files(target).items() if not name.startswith(".git/")}

    def here(self):
        return {name: content for name, content in self.files(self.team).items() if not name.startswith(".git/")}

    def everything_in(self, server):
        """All that ever got there, also when no branch leads to it."""
        return subprocess.run(["git", "-C", str(server), "cat-file", "--batch-all-objects", "--batch"], capture_output=True, check=True).stdout

    def connected(self):
        self.decide("Before the repository")
        self.assertIn(URL, self.mem("share", URL))
        return self.team

    # what gets there

    def test_all_but_the_last_answers_and_the_control_files_gets_there(self):
        self.hook("SessionStart")
        self.decide()
        self.mem("new", "handoff", "To QA", text="Next: check.")
        self.hook("Stop", last_assistant_message="the last words")
        self.hook("PostCompact", compact_summary="a summary")
        self.hook("SubagentStop", agent_type="Explore", agent_id="a1", last_assistant_message="a report")
        own = next((self.team / "teams").iterdir())
        stays = {"here.txt", *(f"{own.relative_to(self.team).as_posix()}/local/{name}" for name in ("sync.lock", "last-sync", "imported.json", f"chats/{CHAT}.md", "chats/x.md.1.ab.part"))}
        for name in stays:
            (self.team / name).parent.mkdir(exist_ok=True)
            if not (self.team / name).exists():
                (self.team / name).write_text("")
        (own / "team").mkdir()
        for name in ("auto/here.txt", "auto/sync.lock", "auto/MEMORY.md", "team/qa.md"):  # a note may have any name
            (own / name).write_bytes(b"one\r\ntwo\n")
        self.assertIn("Everything is there", self.mem("share", URL))
        there = self.there()
        self.assertEqual(set(self.here()) - set(there), {*stays, f"{own.relative_to(self.team).as_posix()}/local/not-pushed.txt"})
        self.assertEqual({name: content for name, content in self.here().items() if name in there}, there)
        self.assertTrue(any("/summaries/" in name for name in there) and any("/reports/" in name for name in there))

    def test_a_new_record_gets_there_at_the_end_of_the_turn(self):
        self.connected()
        name = self.decide("Written later").name
        self.assertEqual(self.turn(), "")
        self.assertIn(f"decisions/{name}", self.there())
        hooks = json.loads((COMPONENT / "hooks" / "hooks.json").read_text())["hooks"]["Stop"][0]["hooks"]
        self.assertEqual([hook.get("async", False) for hook in hooks if hook["command"].endswith("/bin/mem\" hook push")], [True])

    def test_a_turn_without_a_change_pushes_nothing(self):
        self.connected()
        before = self.git(self.server, "rev-parse", "main")
        self.hook("Stop", last_assistant_message="other words")
        self.assertEqual((self.turn(), self.git(self.server, "rev-parse", "main")), ("", before))

    def test_without_a_repository_nothing_happens(self):
        self.decide()
        self.assertEqual((self.turn(), (self.team / ".git").exists()), ("", False))
        self.assertIn("share <address>", self.mem("share", fails=True))

    def test_chats_that_end_together_lose_nothing(self):
        self.connected()

        def work(number):
            names = []
            for part in range(3):
                names.append(f"decisions/{self.decide(f'Chat {number}, part {part}').name}")
                self.assertEqual(self.turn(), "")
            return names
        with ThreadPoolExecutor(6) as pool:
            names = [name for found in pool.map(work, range(6)) for name in found]
        self.assertEqual(set(names) - set(self.there()), set())

    # what must never get there

    def test_only_a_private_repository_is_taken(self):
        self.decide()
        for answer in ({"visibility": "public"}, {"visibility": "internal"}, {"visibility": None}, {}, {"visibility": "private", "push": False}):
            self.github(**answer)
            self.assertIn("nothing was pushed", self.mem("share", URL, fails=True))
        self.assertEqual(((self.team / ".git").exists(), self.there()), (False, {}))

    def test_nothing_more_goes_up_after_it_became_public(self):
        self.connected()
        before = self.there()
        self.github(visibility="public")
        name = self.decide("Not for everybody").name
        said = self.turn()
        self.assertEqual(said.count("is not private"), 1)
        self.assertEqual((self.turn(), self.there()), ("", before))
        self.assertIn("is not private", self.hook("SessionStart"))
        self.assertNotIn(b"Not for everybody", self.everything_in(self.server))
        self.github(visibility="private")
        self.assertEqual(self.turn(), "")
        self.assertIn(f"decisions/{name}", self.there())
        self.assertNotIn("is not private", self.hook("SessionStart"))

    def test_everybody_hears_that_it_became_public(self):
        """Also without a change, and when many files are held back."""
        self.connected()
        for number in range(12):
            (self.team / "changes" / f"{number}.md").write_text(AWS)
        self.turn()
        self.github(visibility="public")
        self.assertIn("is not private", self.turn())
        for said in (self.mem("share"), self.hook("SessionStart")):
            self.assertIn("is not private", said)

    def test_an_answer_that_nobody_can_read_pushes_nothing(self):
        self.connected()
        self.decide()
        before = self.there()
        for answer in ("no json", "[]", "null", "{}"):
            (self.bin / "gh.py").write_text(f"print({answer!r})")
            self.turn()
            self.assertIn("Nothing was pushed", self.mem("share"))
        self.assertEqual(self.there(), before)

    def test_a_file_with_a_password_or_a_key_stays_here(self):
        """Each form in a file of its own, at the first push and at a later one."""
        self.decide()
        notes = self.team / "changes"
        for number, line in enumerate(MADE_UP):
            (notes / f"note-{number}.md").write_bytes(f"A note.\n{line}\nThe end.\n".encode("utf-8"))
        (notes / "wide.md").write_bytes(MADE_UP[0].encode("utf-16"))
        (notes / "harmless.md").write_text(HARMLESS)
        for first in (True, False):
            said = self.mem("share", *([URL] if first else []))
            there, everything = self.there(), self.everything_in(self.server)
            self.assertEqual([MADE_UP[int(name[13:-3])] if "note-" in name else name for name in there if name.startswith("changes/")], ["changes/harmless.md"])
            self.assertEqual([line for number, line in enumerate(MADE_UP) if said.count(f"changes/note-{number}.md holds what looks like") != 1], [])
            for value in (W, K):
                self.assertEqual((value.encode() in everything, value in said), (False, False))
        (notes / "note-0.md").write_text("Taken out.\n")
        self.turn()
        self.assertEqual(self.there()["changes/note-0.md"], b"Taken out.\n")

    def test_a_long_odd_text_does_not_hold_the_search_up(self):
        self.connected()
        for number, part in enumerate((" ", "`", "a", "- ", "1. ")):
            (self.team / "changes" / f"odd-{number}.md").write_text("password:\n" + part * (100_000 // len(part)))
        started = time.time()
        self.assertEqual(self.turn(), "")
        self.assertLess(time.time() - started, 20)

    def test_a_file_that_is_there_keeps_its_last_clean_version(self):
        self.connected()
        note = self.team / "changes" / "note.md"
        note.write_text("clean\n")
        self.turn()
        note.write_text(f"not clean: {AWS}\n")
        name = self.decide("Beside it").name
        said = self.turn()
        self.assertIn("changes/note.md holds what looks like a key of AWS", said)
        self.assertEqual((self.there()["changes/note.md"], f"decisions/{name}" in self.there()), (b"clean\n", True))
        self.assertEqual(self.turn(), "")  # said once, and again at the start of a chat
        self.assertIn("a key of AWS", self.hook("SessionStart"))

    def test_a_key_in_a_title_is_neither_pushed_nor_said(self):
        self.connected()
        key = GITHUB
        record = self.decide(f"Use {key}").name
        (self.team / "changes" / f"{key}.md").write_text("only in the name")
        said = self.turn()
        self.assertEqual(said.count("a key of GitHub"), 2, said)
        self.assertIn(f"decisions/{record[:21]} holds", said)  # date and id still say which one it is
        self.decide(f"The password = {W}")
        self.assertNotIn("sesame", self.turn().lower())
        for text in (said, self.everything_in(self.server).decode("utf-8", "replace"), "\n".join(self.there())):
            self.assertNotIn(key[4:16].lower(), text.lower())

        (self.team / "changes" / f"{W}.md").write_text(f"password: {W}")
        said = self.turn()
        self.assertEqual((said.count("holds what looks like a password"), W in said), (1, False))
        compact = self.team / "changes" / f"{W}-again.md"
        compact.write_text(f'{{"password":"{W}","next":"abcd"}}')
        self.assertNotIn(W, self.turn())
        ordinary = ("password-notes.md", "github-token-rotation.md")  # these words are no value
        for name in ordinary:
            (self.team / "changes" / name).write_text(f"{name[:-3]}\npassword: {W}\ntoken = {W}")
        said = self.turn()
        self.assertEqual([f"Not pushed: changes/{name} holds" in said for name in ordinary], [True, True], said)
        folder = self.team / "changes" / key
        folder.mkdir()
        (folder / "note.md").write_text("only in the name of the folder")
        self.assertNotIn(key, self.turn())
        self.assertNotIn(key, next(self.team.glob("teams/*/local/not-pushed.txt")).read_text())

    def test_what_somebody_did_by_hand_brings_nothing_up(self):
        """The files that stay here are in the index already, git has no place to push to, and the mark of the last push is wrong."""
        self.hook("SessionStart")
        self.hook("Stop", last_assistant_message="the last words")
        self.connected()
        (self.team / "changes" / "key.md").write_text(SLACK)
        self.git(self.team, "add", "-A", "-f")
        self.git(self.team, "commit", "-q", "-m", "by hand")
        self.assertEqual(self.git(self.team, "remote"), "")
        for name in self.git(self.team, "for-each-ref", "--format=%(refname)").split():
            self.git(self.team, "update-ref", name, "HEAD")
        self.assertIn("a key of Slack", self.turn())
        self.assertEqual([name for name in self.there() if "/chats/" in name or name in ("here.txt", "changes/key.md")], [])
        for text in ("the last words", SLACK):
            self.assertNotIn(text.encode(), self.everything_in(self.server))

    @unittest.skipIf(os.name == "nt", "the hook is started by the sh of git there, and test_git_hooks.py covers it")
    def test_only_the_component_gets_past_the_guard(self):
        self.connected()
        subprocess.run(["sh", str(COMPONENT.parent.parent / "hooks" / "git" / "install.sh")], env={**self.env, "CLAUDE_PROJECT_DIR": str(self.project)}, check=True)
        self.env["CLAUDECODE"] = "1"
        name = self.decide().name
        self.assertEqual((self.turn(), f"decisions/{name}" in self.there()), ("", True))
        by_hand = subprocess.run(["git", "-C", str(self.team), "push", URL, "HEAD~1:main", "HEAD:refs/heads/develop"], capture_output=True, text=True, env=self.env)
        self.assertIn("Push refused", by_hand.stderr)

    def test_what_somebody_pushed_by_hand_is_named_and_taken_out(self):
        self.connected()
        (self.team / "changes" / "key.md").write_text(SLACK)
        self.git(self.team, "add", "-f", "changes/key.md")
        self.git(self.team, "commit", "-q", "-m", "by hand")
        subprocess.run(["git", "-C", str(self.team), "push", "-q", URL, "HEAD:main"], env=self.env, check=True)
        self.assertIn("changes/key.md", self.there())
        self.assertIn("a key of Slack", self.turn())
        self.assertNotIn("changes/key.md", self.there())

    def test_settings_of_the_user_bring_nothing_up(self):
        """An address of their own, tags that go along, and an object that stands for another one."""
        self.connected()
        with open(self.env["GIT_CONFIG_GLOBAL"], "a") as config:
            config.write("[author]\n\temail = person@example.com\n[committer]\n\temail = person@example.com\n[push]\n\tfollowTags = true\n")
        self.git(self.team, "tag", "-a", "-m", SLACK, "by-hand", "HEAD")
        note = self.team / "changes" / "note.md"
        note.write_text(AWS)
        clean = subprocess.run(["git", "-C", str(self.team), "hash-object", "-w", "--stdin"], input=b"clean", capture_output=True, check=True).stdout.decode().strip()
        self.git(self.team, "replace", self.git(self.team, "hash-object", "-w", "changes/note.md").strip(), clean)
        self.assertIn("a key of AWS", self.turn())
        self.decide()
        self.turn()
        for value in ("person@example.com", SLACK, AWS):
            self.assertNotIn(value.encode(), self.everything_in(self.server))

    def test_what_was_committed_by_hand_is_searched_too(self):
        self.connected()
        (self.team / "changes" / "by-hand.md").write_text(SLACK)
        self.git(self.team, "add", "-f", "changes/by-hand.md")
        self.git(self.team, "commit", "-q", "-m", AWS)
        self.decide("Afterwards")
        self.assertIn("a key of Slack", self.turn())
        for value in (SLACK, AWS):
            self.assertNotIn(value.encode(), self.everything_in(self.server))
        self.assertEqual(len([name for name in self.there() if name.startswith("decisions/")]), 2)

    @unittest.skipIf(os.name == "nt", "a link needs special rights there")
    def test_links_and_other_repositories_stay_here(self):
        self.connected()
        (self.base / "private.md").write_text("not of this project")
        (self.team / "changes" / "link.md").symlink_to(self.base / "private.md")
        (self.team / "changes" / "folder").symlink_to(self.base)
        self.git(self.team, "init", "-q", "changes/inner")
        self.git(self.team / "changes" / "inner", "commit", "-q", "--allow-empty", "-m", "x")
        said = self.turn()
        self.assertEqual([said.count(f"changes/{name} is a link") for name in ("link.md", "folder", "inner")], [1, 1, 1], said)
        self.assertEqual([name for name in self.there() if name.startswith("changes/")], [])
        self.assertNotIn(str(self.base).encode(), self.everything_in(self.server))

    def test_the_repository_of_the_project_gets_no_file(self):
        self.git(self.project, "init", "-q")
        (self.project / "app.py").write_text("")
        self.connected()
        tree = self.base / "tree"
        self.git(self.project, "add", "-A")
        self.git(self.project, "commit", "-q", "-m", "all")
        self.git(self.project, "worktree", "add", "-q", str(tree))
        self.decide("From a worktree", cwd=tree)
        self.turn(tree)
        self.git(self.project, "add", "-A")
        self.assertEqual((self.git(self.project, "ls-files").split(), self.git(self.project, "status", "--porcelain")), (["app.py"], ""))
        self.assertEqual(len([name for name in self.there() if name.startswith("decisions/")]), 2)
        self.git(self.project, "clean", "-q", "-fdx")
        self.assertEqual(len(list((self.team / "decisions").iterdir())), 2)

    def test_the_repository_that_started_the_command_is_left_alone(self):
        """A hook of git names its own repository to every git that runs below it."""
        self.connected()
        other = self.base / "other"
        self.git(self.base, "init", "-q", str(other))
        self.env.update(GIT_DIR=str(other / ".git"), GIT_WORK_TREE=str(other), GIT_INDEX_FILE=str(other / ".git" / "index"))
        name = self.decide().name
        self.assertEqual(self.turn(), "")
        self.assertIn(f"decisions/{name}", self.there())
        self.assertEqual((self.git(other, "for-each-ref"), (other / ".git" / "index").exists()), ("", False))

    # one repository for one project

    def test_the_empty_repository_of_the_project_itself_is_refused(self):
        self.decide()
        self.git(self.project, "init", "-q")
        for name in ("origin", "backup"):
            self.git(self.project, "remote", "add", name, f"git@github.com:owner/{'other' if name == 'origin' else 'team'}.git")
        self.assertIn("is the repository of the project itself", self.mem("share", URL, fails=True))
        shutil.rmtree(self.project / ".git")
        inside = self.project / "services" / "one"
        self.git(self.base, "init", "-q", str(inside))
        self.git(inside, "remote", "add", "origin", f"{URL}.git")
        self.assertIn("or of one inside its folder", self.mem("share", URL, fails=True))
        self.assertEqual(((self.team / ".git").exists(), self.there()), (False, {}))

    def test_two_projects_never_meet_in_one_repository(self):
        self.connected()
        first, before = self.project, self.there()
        self.project = self.base / "work" / "second"
        self.project.mkdir()
        self.decide("Of the second project")
        self.assertIn("does not come from this folder", self.mem("share", URL, fails=True))
        self.assertFalse((self.project / "_team" / ".git").exists())
        copy = self.base / "work" / "copy"
        shutil.copytree(first, copy)
        self.project = copy
        self.decide("Of the copy")
        self.assertIn("each project has a repository of its own", self.turn())
        for is_stopped in (False, True):
            if is_stopped:
                self.git(copy / "_team", "config", "--unset", "memory.address")
            self.assertIn("is a copy of it", self.mem("share", URL, fails=True))
        self.assertEqual(self.there(), before)

    def test_two_projects_that_start_with_the_same_empty_repository(self):
        refusal = self.server / "hooks" / "pre-receive"
        for name in ("one", "two"):
            self.project = self.base / "work" / name
            self.project.mkdir()
            self.decide(f"Of {name}")
            if name == "one":  # connected, and its first push fails
                refusal.write_text("#!/bin/sh\nexit 1\n")
                refusal.chmod(0o755)
            self.assertEqual("Nothing was pushed" in self.mem("share", URL), name == "one")
            refusal.unlink(missing_ok=True)
        before = self.there()
        self.project = self.base / "work" / "one"
        self.assertIn("does not come from this folder", self.turn())
        self.assertEqual(self.there(), before)

    def test_a_project_that_was_moved_goes_on(self):
        self.connected()
        moved = self.base / "work" / "moved"
        self.project.rename(moved)
        self.project = moved
        name = self.decide("After it").name
        self.assertIn("share <address>", self.turn())
        self.assertIn("Everything is there", self.mem("share", URL))
        self.assertIn(f"decisions/{name}", self.there())

    def test_another_address_is_refused(self):
        self.connected()
        self.assertIn(f"goes to {URL} already", self.mem("share", "https://github.com/owner/other", fails=True))

    def test_the_folder_comes_back_from_the_repository(self):
        self.connected()
        before = self.there()
        shutil.rmtree(self.team)
        self.git(self.project, "clone", "-q", "-b", "main", str(self.server), "_team")
        self.assertIn("Before the repository", self.hook("SessionStart"))
        name = self.decide("After the loss").name
        self.assertEqual(self.turn(), "")
        self.assertIn("Everything is there", self.mem("share", URL))
        self.assertEqual(set(self.there()) - set(before), {f"decisions/{name}"})

    def test_it_can_be_stopped_and_started_again(self):
        self.connected()
        before = self.there()
        self.git(self.team, "config", "--unset", "memory.address")
        name = self.decide("Meanwhile").name
        self.assertEqual((self.turn(), self.there()), ("", before))
        self.assertIn("Everything is there", self.mem("share", URL))
        self.assertIn(f"decisions/{name}", self.there())

    def test_another_empty_repository_gets_everything(self):
        """After a stop, and when the repository was deleted and made anew."""
        self.connected()
        for is_stopped in (True, False):
            if is_stopped:
                self.git(self.team, "config", "--unset", "memory.address")
            shutil.rmtree(self.server)
            self.git(self.base, "init", "-q", "--bare", str(self.server))
            self.assertIn("Everything is there", self.mem("share", URL))
            self.assertEqual(len([name for name in self.there() if name.startswith("decisions/")]), 1)

    # when something goes wrong

    def test_without_a_network_the_work_goes_on(self):
        self.connected()
        self.github()
        names = [f"decisions/{self.decide(f'Offline {number}').name}" for number in range(2)]
        self.assertEqual((self.turn().count("Nothing was pushed"), self.turn()), (1, ""))
        self.github(visibility="private")
        self.server.rename(self.base / "away")  # GitHub answers, and git does not reach it
        self.assertIn("Nothing was pushed", self.turn())
        (self.base / "away").rename(self.server)
        self.assertEqual(self.turn(), "")
        self.assertEqual(set(names) - set(self.there()), set())

    def test_a_push_that_was_killed_is_finished_by_the_next(self):
        self.connected()
        for number in range(12):
            self.decide(f"Record {number}")
            running = subprocess.Popen([PYTHON, str(MEM), "share"], cwd=self.project, env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            time.sleep(random.random() * 0.5)
            if os.name == "nt":
                running.kill()
            else:
                os.killpg(running.pid, 9)
            running.wait()
            for lock in self.team.rglob("*.lock"):  # as after ten minutes
                os.utime(lock, (1, 1))
        self.assertEqual(self.mem("share"), "Everything is there")
        self.assertEqual(len([name for name in self.there() if name.startswith("decisions/")]), 13)

    def test_a_push_that_got_there_before_it_was_killed(self):
        self.connected()
        last = self.git(self.team, "rev-parse", "main").strip()
        self.decide("Got there")
        self.turn()
        for title in ("", "Written since then"):
            for ref in self.git(self.team, "for-each-ref", "--format=%(refname)").split():
                self.git(self.team, "update-ref", ref, last)  # the last step was missing
            name = self.decide(title).name if title else ""
            self.assertEqual((self.turn(), f"decisions/{name}" in self.there()), ("", bool(name)))

    def test_what_a_killed_git_left_does_not_stop_the_next(self):
        self.connected()
        name = self.decide().name
        (self.team / ".git" / "index.lock").write_text("")
        self.assertIn("Nothing was pushed", self.turn())
        os.utime(self.team / ".git" / "index.lock", (1, 1))
        self.assertEqual((self.turn(), f"decisions/{name}" in self.there()), ("", True))

    def test_what_was_written_while_another_chat_pushed_does_not_wait_for_the_next_turn(self):
        self.connected()
        lock = next(self.team.glob("teams/*/local")) / "push.lock"
        lock.write_text("")
        name = self.decide().name
        with ThreadPoolExecutor(1) as pool:
            turn = pool.submit(self.turn)
            time.sleep(1)
            self.assertNotIn(f"decisions/{name}", self.there())
            lock.unlink()
            self.assertEqual(turn.result(), "")
        self.assertIn(f"decisions/{name}", self.there())

    @unittest.skipIf(os.name == "nt" or not os.getuid(), "every folder can be read there")
    def test_a_folder_that_cannot_be_read_is_named(self):
        self.connected()
        name = self.decide().name
        (self.team / "decisions").chmod(0)
        try:
            for said in (self.mem("share"), self.turn(), self.turn()):
                self.assertNotIn("Everything is there", said)
            self.assertIn("_team/decisions", self.mem("share"))
        finally:
            (self.team / "decisions").chmod(0o755)
        self.assertEqual((self.turn(), f"decisions/{name}" in self.there()), ("", True))

    @unittest.skipIf(os.name == "nt", "needs links to programs")
    def test_a_missing_program_is_said(self):
        self.connected()
        path, name = self.env["PATH"], self.decide().name
        for missing in ("gh", "git"):
            some = self.base / f"without-{missing}"
            some.mkdir()
            for program in {"gh", "git"} - {missing}:
                (some / program).symlink_to(shutil.which(program, path=path))
            self.env["PATH"] = str(some)
            next(self.team.glob("teams/*/local/not-pushed.txt")).write_text("")
            self.assertIn("the git and gh programs are needed", self.turn())
            self.assertIn("the git and gh programs are needed", self.mem("share"))
        self.env["PATH"] = path
        self.assertEqual((self.turn(), f"decisions/{name}" in self.there()), ("", True))

    def test_a_push_that_waited_leaves_the_old_folder_alone(self):
        """The last answers have another place in it."""
        self.connected()
        (self.team / "here.txt").write_text("linux\n")
        self.hook("Stop", last_assistant_message="the last words")
        lock = next(self.team.glob("teams/*/local")) / "push.lock"
        lock.write_text("")
        with ThreadPoolExecutor(1) as pool:
            turn = pool.submit(self.turn)
            time.sleep(1)
            self.mem("move", "--back")
            self.assertEqual(turn.result(), "")
        self.assertNotIn(b"the last words", self.everything_in(self.server))
        self.assertFalse(self.team.exists())

    def test_the_move_takes_the_repository_along(self):
        self.connected()
        (self.team / "here.txt").write_text("linux\n")
        (next(self.team.glob("teams/*/local")) / "push.lock").write_text("")  # a push that runs now
        self.mem("move", "--back")
        self.assertEqual(list(self.project.glob("_memory/**/push.lock")), [])
        self.assertEqual((self.turn(), (self.project / "_memory" / ".git").is_dir()), ("", True))
        self.assertEqual(list((self.project / "tests" / "tmp" / "55").glob("*/.git")), [])
        name = self.decide("In the old folder").name
        (self.project / "_memory" / "team").mkdir(exist_ok=True)
        (self.project / "_memory" / "team" / "name.txt").write_text("linux\n")
        self.mem("move")
        self.assertEqual(self.turn(), "")
        self.assertIn(f"decisions/{name}", self.there())


if __name__ == "__main__":
    sys.exit(main(ShareTest))
