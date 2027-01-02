"""Keeps the memory folder in a private repository, which every team of the project shares: takes what the others pushed, searches what changed here for
passwords and keys, checks that the repository is private, and pushes.
Nothing is merged, because every file has one team that writes it. A push is one commit on top of what GitHub has, and its whole difference is files of this
team that were searched in the same run. So nothing gets there unsearched, also not what somebody committed in the folder by hand.
What comes from there is from outside, whatever it says about itself: git only fetches it, and each file is checked before it is written. A record that is here
is never changed by it.
Standard library only. Loaded by the `share` command and by hooks in processes of their own: one after each turn, and one at the start of a new chat, which only takes."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path

import issues
from mem import parse

BRANCH, PUSHED = "refs/heads/main", "refs/memory/pushed"  # the second one is the last commit that this component pushed or took
FETCHED = "refs/memory/fetched"  # git moves it when everything of the commit has arrived
LEFT_LOCK_SECONDS = 60  # of a git that was killed
STAYS_HERE = ("here.txt", "**/*.part", "teams/*/local/chats/**",  # the last answers: they change with every turn
              *(f"teams/*/local/{name}" for name in ("*.lock", "last-sync", "imported.json", "not-pushed.txt")))
FILES, LINK, MISSING = ("100644", "100755"), "120000", "000000"  # the other one is a repository
RECORDS = ("decisions/", "changes/", "handoffs/")
RECORD = re.compile(r"(decision|change|handoff)s/(([0-9]{8}T[0-9]{6}Z)-[a-z0-9]{4})-([\w-]{1,60})\.md")
TEAM = re.compile(r"[a-z0-9_-]{1,40}")  # of another computer
TEXT = re.compile(r"teams/([a-z0-9_-]{1,40})(/[\w-]{1,60})+/[\w.\u2026-]{1,120}\.md")  # of another team. No folder with a dot, no link, nothing that Windows reads as another name
RESERVED = re.compile(r"(claude|claude\.local|agents)\.md|(con|prn|aux|nul|com[0-9]|lpt[0-9])(\..*)?")  # Claude Code follows the first ones as soon as a chat reads a file beside them, and Windows opens a device for the others
RECORD_BYTES, TEXT_BYTES = 50_000, 1_000_000  # the longest record so far has 2,310
PART_BYTES, NAME_BYTES = 255, 1_000  # Linux takes no longer part of a name. Windows counts letters, so it can send one
CLOCKS_DIFFER = timedelta(minutes=10)
SETTINGS, TASKS = "format.json", "tasks_repository"
SHARED = {"record_language": re.compile(r"[^\W\d_]{2,30}"), TASKS: re.compile(r"https://[A-Za-z0-9.-]{1,100}/[A-Za-z0-9._-]{1,100}/[A-Za-z0-9._-]{1,100}")}  # the settings that every computer of the project has in common
ONCE = (SETTINGS, ".gitignore", ".gitattributes")  # go up as they are only while they are not there
TRIES = 3  # another team was faster
MESSAGE = "Memory of the team "
BY_HAND = "Pushed by hand, and taken out of the newest version: "
NOT_NOW = "this computer could not write or delete it. The next turn tries again"
PLACEHOLDER = r"(<[^>\n]{0,200}>|\[[^]\n]{0,200}\]|\$\{[^}\n]{0,200}\}|\$\([^)\n]{0,200}\)|\$(?-i:[A-Z][A-Z0-9_]*)|\.\.\.)(?=$|[\s\"'`*,;|.)<@\\])"
VALUE = rf"(?![\"'`*\\]|{PLACEHOLDER})"  # a placeholder counts only when nothing comes after it
NAMED = (r"(((?<=[a-z0-9]_)pass|(?-i:(?<=[a-z0-9])Pass))(?![a-z])|(?<!(?<!\\)[a-z])pass(?=[\"'`]*\s*=)|passw(or)?ds?|passphrase|pwd|secret|token|credentials?|\u05e1\u05d9?\u05e1\u05de(\u05d4|\u05d0|\u05ea|\u05d0\u05d5\u05ea)( [\w-]{1,20}){0,3}"  # the last one is Hebrew
         r"|(api|access|account|private|secret|encryption|signing)[ _-]?key)([_-][\w-]{1,20}|[0-9]{1,3})?( is| (for|of) [\w .-]{1,40}| \([^)\n]{1,30}\))?")
GAP = r"(?:[\"'`*_\\\]]|[^\S\n])*"
SEPARATOR = rf"(=>|->|:{GAP}\||:[\w |\[\].]{{1,30}}=|[:=|]{{1,2}})"  # also `password: str = `
NEXT_LINE = r"(?:\n[^\S\n]*(?:(?:```\w{0,20}|[*+-]|[0-9]{1,3}\.)[^\S\n]*)?){1,3}[\"'`]{0,3}(?=\S{0,99}[0-9])(?=\S{0,99}[^\W\d_])"  # a value there has a letter and a digit, as text follows more often
START = r"(?<!(?<!\\)[a-z0-9])"  # also right after a written \n, as in a log
# When in doubt a file stays here: a wrong hit costs one line, and what was pushed cannot be taken back
SECRETS = {kind: re.compile(pattern, re.IGNORECASE) for kind, pattern in {  # a file name is in lower case, and has - for _
    "a key of GitHub": START + r"(gh[pousr][_-][a-z0-9]{20,}|github[_-]pat[_-]\w{20,})",
    "a key of Anthropic or OpenAI": START + r"sk-[\w-]{20,}",
    "a key of AWS": START + r"a[ks]ia[0-9a-z]{16}(?![a-z0-9])",
    "a key of Google": START + r"(aiza[\w-]{30,}|ya29\.[\w-]{20,}|gocspx-[\w-]{20,})",
    "a key of Slack": START + r"(xox[a-z]-[\w-]{10,}|xapp-[\w-]{10,})|hooks\.slack\.com/services/\w+/\w+/\w+",
    "a key of an AI service": START + r"((gsk|hf|pcsk|r8|lsv2_pt|lsv2_sk)_\w{20,}|(tvly|xai|pplx)-[\w-]{20,}|pa-[\w-]{40,})",
    "a key of a developer service": START + r"(glpat-[\w-]{16,}|(npm|dckr_pat|dop_v1)_[\w-]{20,}|pypi-[\w-]{30,}|atatt3[\w=-]{20,}|dapi[0-9a-f]{32})",
    "a key of a cloud or web service": START + r"(([rs]k_(live|test)|whsec)_\w{16,}|sg\.[\w-]{16,}\.[\w-]{16,}|[0-9]{8,10}:aa[\w-]{30,}|[\w~.-]{3}8q~[\w~.-]{30,}|sig=[\w%+/-]{20,})",
    "a key of another service": START + r"(hvs\.|ntn_|lin_api_|figd_|glsa_|nvapi-|sbp_|shpat_|nrak-|dp\.pt\.|jina_|e2b_|csk-|age-secret-key-1|1//0g|pmak-|tskey-|glrt-|atbb|discord(app)?\.com/api/webhooks/[0-9]+/)[\w.-]{20,}",
    "a private key": r"-----begin [a-z ]*private key|putty-user-key-file",
    "a token": START + r"(eyj[\w-]{10,400}\.eyj[\w-]{10,4000}\.[\w-]{10,}|bearer\s+(?=[a-z+/._~-]*[0-9])[\w.~+/-]{16,}|authorization[\"'`*]*\s*[:=]\s*[\"'`*]*(basic|token)\s+[\w.~+/=-]{8,})",
    "a password in an address": START + rf"[a-z][a-z0-9+.-]{{1,15}}://[^\s/:@]{{0,100}}:{VALUE}[^\s/@]{{3,200}}@",
    "a password in a command": rf"(?<![\w-])(--([\w-]{{1,30}}-)?(password|token|secret|api-key)[ =]+[\"']?{VALUE}\S{{4,}}|(-u|--user)[ =]?[\"']?[^\s:\"']{{1,100}}:(?![0-9]+\b){VALUE}\S{{4,}}"
                               rf"|(sshpass|mysql|mariadb|docker\s+login)\w*\s([^\n]{{0,200}}\s)?-p\s?[\"']?{VALUE}\S{{4,}}|login\s+\S+\s+password\s+{VALUE}\S{{4,}}"
                               rf"|(with\s+password|identified\s+by)\s+[\"']{VALUE}\S{{4,}}|(?-i:ENV\s+[A-Z0-9_]{{0,40}}(PASS|SECRET|TOKEN|KEY)[A-Z0-9_]{{0,40}})\s+[\"']?{VALUE}\S{{4,}})",
    "a password": rf"{NAMED}({GAP}{SEPARATOR}{GAP}({NEXT_LINE})?{VALUE}\S{{4,}}|[\"',\s-]{{1,60}}value[\"']?\s*[:=]\s*[\"']?{VALUE}\S{{4,}}|[^>\n]{{0,40}}>{VALUE}[^\s<]{{4,200}}</)"
                  rf"|(getenv|\.get)\([\"'][\w-]{{0,40}}(pass|secret|token|key)[\w-]{{0,40}}[\"'],\s*[\"']{VALUE}\S{{4,}}",
}.items()}


class ShareError(Exception):
    pass


def run_git(folder: Path, *arguments: str, text: bytes = b"") -> bytes:
    """Asks nobody for a password: git takes the account from gh, which is the one that answers whether the repository is private."""
    programs = {name: shutil.which(name) for name in ("git", "gh")}
    if not all(programs.values()):
        raise ShareError("the git and gh programs are needed")
    kept = ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM")  # the others can point to another repository, when a hook of git started this
    environment = {name: value for name, value in os.environ.items() if not name.startswith("GIT_") or name.startswith(kept)}
    environment.update({f"GIT_{who}_{what}": value for who in ("AUTHOR", "COMMITTER") for what, value in (("NAME", "memory"), ("EMAIL", "memory@localhost"))})
    command = [programs["git"], "-c", "credential.helper=", "-c", f'credential.helper=!"{Path(programs["gh"]).as_posix()}" auth git-credential', *arguments]
    try:
        result = issues.run_program(command, 240, text, cwd=folder, env={**environment, "GIT_TERMINAL_PROMPT": "0", "GIT_NO_REPLACE_OBJECTS": "1"})
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ShareError(f"git did not answer: {error}")
    if result.returncode:
        said = re.sub("'(.*)'", lambda name: f"'{shown(name[1])}'", " ".join(result.stderr.decode("utf-8", "replace").split()))  # git names a file as another team wrote it
        raise ShareError(said[:300] or f"git {arguments[0]} failed")
    return result.stdout


def git(folder: Path, *arguments: str, text: bytes = b"") -> bytes:
    """Names the repository each time: git would take that of the project when the one in the folder is missing."""
    return run_git(folder, f"--git-dir={(folder / '.git').as_posix()}", f"--work-tree={folder.as_posix()}", *arguments, text=text)


def answer(folder: Path, *arguments: str) -> str:
    """Empty when there is none."""
    try:
        return git(folder, *arguments).decode("utf-8").strip()
    except ShareError:
        return ""


def private_repository(folder: Path, address: str) -> dict:
    repository = issues.repository_of(folder, address)
    if repository.get("visibility") != "private":  # also `internal`, which a whole company can read
        raise ShareError(f"{repository['url']} is not private, so others can read what is in it")
    return repository


def is_of_the_project(project: Path, memory: Path, name: str) -> bool:
    """Whether a repository in the project folder goes there. An empty one looks as if it was made for the memory."""
    for place, folders, _ in os.walk(project):
        config = Path(place, ".git", "config")
        if Path(place) != memory and config.is_file() and re.search(rf"[:/]{re.escape(name)}(\.git)?/?$", config.read_text("utf-8", "replace"), re.MULTILINE | re.IGNORECASE):
            return True
        folders[:] = [folder for folder in folders if folder != ".git"]
    return False


def connect(folder: Path, address: str, team: str) -> str:
    """Only an empty repository, or one with the memory of this project, so that the records of two projects never meet."""
    repository, project = private_repository(folder, address), folder.parent
    url = repository["url"]
    before = {name: answer(folder, "config", name) for name in ("memory.project", "memory.address")}
    if before["memory.project"]:
        if before["memory.address"] not in ("", url):  # empty: somebody stopped it
            raise ShareError(f"it goes to {before['memory.address']} already")
        other = Path(before["memory.project"])
        if other != project and (other / folder.name / ".git").exists():
            raise ShareError(f"{url} belongs to the project in {other.as_posix()}, and this folder is a copy of it. Delete {(folder / '.git').as_posix()}, and name another repository")
    if is_of_the_project(project, folder, repository["name"]):
        raise ShareError(f"{url} is the repository of the project itself, or of one inside its folder")
    theirs = last_commit(folder, url)
    foreign = any(letter.isalpha() and not letter.isascii() for letter in project.name)  # such as in Hebrew: what is left of it says nothing, so the user chooses
    own = "" if foreign else re.sub(r"[^A-Za-z0-9._-]+", "-", project.name).strip("-")  # GitHub takes no other characters
    name = f"{own or '<a name in Latin letters that you choose>'}-team-memory"
    end = f"/{name}" if own and not theirs else "-team-memory"
    if url != before["memory.address"] and not repository["name"].lower().endswith(end.lower()):
        raise ShareError(f"the memory of this project goes only to a repository named {'<project>-team-memory' if theirs else name}, and {url} has another name")
    if theirs:  # what it holds says whose it is, and the folder may have another name on each computer
        refuse_another_project(folder, repository, theirs, team)
    run_git(folder, "init", "-q", "--template=", folder.as_posix())
    for name, value in {"memory.address": url, "memory.project": project.as_posix()}.items():
        git(folder, "config", name, value)
    git(folder, "symbolic-ref", "HEAD", BRANCH)
    write(folder, f"teams/{team}/local/shared.txt", b"The first push brings this file there, so that no other computer takes the name of this team.\n")
    return url


def last_commit(folder: Path, address: str) -> str:
    """Empty when nothing was pushed there yet."""
    return run_git(folder, "ls-remote", address, BRANCH).decode("utf-8").partition("\t")[0]


def is_here(folder: Path, commit: str) -> bool:
    """With all its files. A fetch that was stopped leaves the commit alone, and then no name leads to it."""
    return bool(answer(folder, "for-each-ref", "--points-at", commit, FETCHED, PUSHED, BRANCH))


def refuse_another_project(folder: Path, repository: dict, theirs: str, team: str) -> None:
    """A commit that goes on from what this folder pushed or took needs no more. Any other one has to be of a project with the same tasks, and that is asked before anything is taken."""
    address, last = repository["url"], answer(folder, "rev-parse", "-q", "--verify", PUSHED) or answer(folder, "rev-parse", "-q", "--verify", BRANCH)  # the second one after a clone
    if last and not is_here(folder, theirs):
        git(folder, "fetch", "-q", "--no-tags", address, f"+{BRANCH}:{FETCHED}")
    if answer(folder, "merge-base", last, theirs) if last else answer(folder, "cat-file", "-t", theirs):  # without `last`, one that is here was made here, or was let in before
        return
    ask, place = ("api", "--hostname", repository["host"]), f"repos/{repository['name']}/contents"
    try:
        text = issues.gh(folder, *ask, f"{place}/{SETTINGS}", "-H", "Accept: application/vnd.github.raw+json")
    except issues.GitHubError as error:
        raise ShareError(f"{address} is not empty, and no memory was found in it: {error}")
    ours, there = read_settings((folder / SETTINGS).read_bytes()), read_settings(text)
    if there.get("schema") != ours.get("schema"):
        raise ShareError(f"{address} holds a memory of another version of this component. Install the same version on every computer")
    way_out = "Two computers share a memory only when both name the same repository of the tasks. Name it with: repository <address>"
    if not is_fitting(TASKS, there.get(TASKS)):
        raise ShareError(f"{address} holds a memory that names no repository of the tasks, so nobody knows whether it is of this project. {way_out}, on the computer that pushed it, and push again there")
    try:
        names = [issues.repository_of(folder.parent, name)["full"] for name in (ours.get(TASKS, ""), there[TASKS])]
    except issues.GitHubError as error:
        raise ShareError(f"{address} holds a memory already, and nobody knows whether it is of this project: {error}. {way_out}")
    if names[0].lower() != names[1].lower():
        raise ShareError(f"{address} holds the memory of another project: its tasks are in {names[1]}, and those of this project in {names[0]}. {way_out}")
    try:
        teams = issues.gh(folder, *ask, f"{place}/teams", "--jq", ".[].name").split("\n")
    except issues.GitHubError as error:
        if "HTTP 404" not in str(error):
            raise ShareError(f"the teams in {address} could not be read: {error}")
        teams = []
    if not TEAM.fullmatch(team):
        raise ShareError(f"the other computers take nothing of a team named {team}: the name may hold only a-z, 0-9, - and _")
    if same_name(team) in map(same_name, teams):
        raise ShareError(f"{address} has a team with the name {team}, or with one that looks like it, already, from another computer or from a folder that is gone. Two computers never share a team: give this one another name. "
                         "When it is the same team, get its folder back from the repository, as the README of this component says")


def read_settings(content: "str | bytes") -> dict:
    """Empty when nobody can read them."""
    try:
        settings = json.loads(content)
    except (ValueError, RecursionError):
        return {}
    return settings if isinstance(settings, dict) else {}


def is_fitting(name: str, value: object) -> bool:
    return isinstance(value, str) and bool(SHARED[name].fullmatch(value))


def same_name(team: str) -> str:
    """Two teams with the same result look alike to a person, and are one folder on Windows when only the case differs."""
    return re.sub(r"[_-]", "", team.upper().casefold())


def own_address(folder: Path) -> str:
    """The repository of this folder, after what a git that was killed left here is removed."""
    project, address = (git(folder, "config", name).decode().strip() for name in ("memory.project", "memory.address"))
    if os.path.normcase(project) != os.path.normcase(folder.parent.as_posix()):
        raise ShareError(f"the project was in {project} when it was connected. When it was moved, connect it again with the same address: share <address>. "
                         f"When this is a copy, delete {(folder / '.git').as_posix()}, because each project has a repository of its own")
    for lock in (folder / ".git").rglob("*.lock"):
        if time.time() - lock.stat().st_mtime > LEFT_LOCK_SECONDS:
            lock.unlink()
    return address


def fetch(folder: Path, address: str, team: str) -> str:
    """The last commit there, which is here after this. Empty when nothing was pushed yet. Each time, GitHub is asked first whether the repository is private."""
    repository, theirs = private_repository(folder, address), last_commit(folder, address)
    if theirs:
        refuse_another_project(folder, repository, theirs, team)
        if not is_here(folder, theirs):
            git(folder, "fetch", "-q", "--no-tags", address, f"+{BRANCH}:{FETCHED}")
    return theirs


def receive(folder: Path, team: str) -> list:
    """Takes what the other teams pushed, and pushes nothing. Returns what a chat has to hear about it."""
    theirs = fetch(folder, own_address(folder), team)
    return [line for line in take(folder, theirs, team)[0] if not line.startswith(BY_HAND)] if theirs else []  # only a push takes that out, and says it


def send(folder: Path, team: str, add_team: "Callable | None" = None) -> list:
    """Takes what the other teams pushed, and pushes what changed here. Returns a line for each thing that is not on GitHub now, the most important one first.
    `add_team` gets the team of each record that is there, before the first one is taken."""
    lines, news, is_whole = [], [], True
    try:
        address = own_address(folder)
        for left in reversed(range(TRIES)):
            theirs, changes = fetch(folder, address, team), b""
            if add_team:
                there = teams_there(folder, theirs, {name: blob for mode, blob, name in files_there(folder, theirs, *RECORDS) if mode in FILES}) if theirs else {}
                add_team({name: other for name, other in there.items() if TEAM.fullmatch(other)})
                add_team = None
            if theirs:
                said, changes, is_whole = take(folder, theirs, team)
                news += [line for line in said if line not in news]
            lines, tree = collect(folder, theirs or git(folder, "mktree").decode().strip(), team, changes)
            if theirs and tree == git(folder, "rev-parse", f"{theirs}^{{tree}}").decode().strip():
                break
            theirs = git(folder, "commit-tree", tree, *(["-p", theirs] if theirs else []), "-m", f"{MESSAGE}{team}").decode().strip()
            url = private_repository(folder, address)["url"]  # asked again, because the search took time
            try:
                git(folder, "push", "-q", "--no-verify", "--no-follow-tags", url, f"{theirs}:{BRANCH}")  # the hook of the harness keeps everybody else away from main
                break
            except ShareError:
                if not left:
                    raise
        for name in (PUSHED, BRANCH) if is_whole else (BRANCH,):
            git(folder, "update-ref", name, theirs)
    except Exception as error:  # whatever it is, a chat has to hear that nothing went up
        news.insert(0, f"Nothing was pushed to the private repository: {error}. All of it is saved here, and the next turn tries again")
    return news + lines


def take(folder: Path, theirs: str, team: str) -> tuple:
    """Writes what the other teams pushed, and only what has the form that this component gives it. Returns lines, what has to change in the repository besides the files of this team,
    and whether every text that may come is here."""
    last = answer(folder, "rev-parse", "-q", "--verify", PUSHED) or git(folder, "mktree").decode().strip()
    refused = {}  # the names for each reason
    missing = [entry for entry in files_there(folder, theirs, *RECORDS) if not os.path.lexists(folder / entry[2])]  # in every turn, so that one that is right later still comes
    contents = read_blobs(folder, [blob for mode, blob, _ in missing if mode in FILES], RECORD_BYTES)
    for mode, blob, name in missing:
        issues.check_time()
        reason = why_not(name, mode, contents.get(blob, b""), team)
        try:
            if not reason and not write(folder, name, contents[blob]):
                reason = "its name is too long, or a link is in its way here"
        except OSError as error:  # one file keeps nothing else away
            reason = f"{NOT_NOW} ({error.strerror})"
        if reason:
            refused.setdefault(reason, []).append(name)

    changed = differences(folder, "diff-tree", "-r", last, theirs)
    own = {name: blob for _, mode, _, blob, name, _ in changed if mode in FILES and name.startswith(f"teams/{team}/")}
    contents = {**read_blobs(folder, [blob for _, mode, _, blob, name, _ in changed if mode in FILES and name not in own], TEXT_BYTES), **read_blobs(folder, [*own.values()])}
    by_hand, by_problem, is_whole = b"", {}, True  # the first one is what was pushed past the search
    for _, mode, _, blob, name, before in changed:
        issues.check_time()
        content = contents.get(blob, b"")
        if mode in FILES and is_of(team, name, content) and (problem := secret_in(text_of(name, content))):
            by_problem.setdefault(problem, []).append(without_value(name, text_of(name, content)))
            by_hand += before
        elif is_text_of_another(name, team):
            try:
                if mode == MISSING:
                    if has_place(folder, name):
                        (folder / name).unlink(missing_ok=True)
                elif not (mode == FILES[0] and blob in contents and is_utf8(content) and write(folder, name, content)):
                    refused.setdefault("it is no normal text, its name is too long, or a link is in its way here", []).append(name)
            except OSError as error:
                refused.setdefault(f"{NOT_NOW} ({error.strerror})", []).append(name)
                is_whole = False
        elif mode != MISSING and name.startswith("teams/") and not is_of(team, name, content) and name.lower().endswith(".md"):
            refused.setdefault("no text of another team may have this name", []).append(name)
    lines, changes = take_settings(folder, last, theirs)  # last, because a change that was taken is not found again, and what breaks off before says nothing
    if is_whole and not by_hand:  # else the next turn has to find them again
        git(folder, "update-ref", PUSHED, theirs)
    lines += [f"{BY_HAND}{counted(names)} {problem}" for problem, names in by_problem.items()]
    return [*lines, *(f"Not taken from the private repository: {counted(names)}: {reason}" for reason, names in refused.items())], changes + by_hand, is_whole


def files_there(folder: Path, commit: str, *places: str) -> list:
    """The mode, the content and the name of each."""
    entries = (entry.partition(b"\t")[::2] for entry in git(folder, "ls-tree", "-r", "-z", commit, "--", *places).split(b"\0")[:-1])
    return [(*entry.decode().split()[::2], os.fsdecode(path)) for entry, path in entries]


def teams_there(folder: Path, commit: str, blobs: dict) -> dict:
    """Which team each of these records is of. One that names none is from a version that knew one team, and that team made the first commit."""
    contents = read_blobs(folder, [*blobs.values()], TEXT_BYTES)
    teams = {name: parse(Path(name), contents.get(blob, b"")).get("team", "") for name, blob in blobs.items()}
    first = "" if all(map(TEAM.fullmatch, teams.values())) else answer(folder, "log", "--max-parents=0", "--format=%s", commit).rpartition("\n")[2].removeprefix(MESSAGE)
    return {name: team if TEAM.fullmatch(team) else first for name, team in teams.items()}


def why_not(name: str, mode: str, content: bytes, team: str) -> str:
    """Empty for a record that another team wrote with this component. Everything else would be loaded by every chat here."""
    form = RECORD.fullmatch(name)
    if not form or form[4] != form[4].lower() or mode != FILES[0] or not content or not is_utf8(content):
        return "no record has this name, kind or size"
    record = parse(Path(name), content)
    if (record.get("type"), record.get("id")) != (form[1], form[2]):
        return "the text says another id or kind than the name"
    try:
        written = datetime.strptime(form[3], "%Y%m%dT%H%M%S%z")
    except ValueError:
        return "there is no such date"
    if written > datetime.now(timezone.utc) + CLOCKS_DIFFER:
        return "its date is in the future. It comes when that has passed, or the clock of a computer is wrong"
    if not record.get("team"):
        return "it does not say which team wrote it. Run `share` once on the computer that it comes from"
    if same_name(record["team"]) == same_name(team):
        return "it names the team of this computer, or one that looks like it, and is not here. It was deleted here, or somebody else wrote it"
    if not TEAM.fullmatch(record["team"]):
        return "the name of its team holds something else than a-z, 0-9, - and _"
    return ""


def is_utf8(content: bytes) -> bool:
    return content.decode("utf-8", "ignore").encode("utf-8") == content


def is_of(team: str, name: str, content: bytes) -> bool:
    return name.startswith(f"teams/{team}/") or name.startswith(RECORDS) and parse(Path(name), content).get("team") == team


def is_text_of_another(name: str, team: str) -> bool:
    form = TEXT.fullmatch(name)
    return bool(form) and same_name(form[1]) != same_name(team) and not any(RESERVED.fullmatch(part.casefold()) for part in name.split("/"))


def counted(names: list) -> str:
    """How many, and one of them."""
    return f"{len(names)} files, such as {shown(names[0])}" if len(names) > 1 else shown(names[0])


def shown(name: str) -> str:
    """Short, and without what no name of this component has."""
    return re.sub(r"[^\w./:\u2026-]", "?", name)[:120]


def take_settings(folder: Path, last: str, theirs: str) -> tuple:
    """Each setting alone, so that two teams can change two of them. What both changed stays as it is on GitHub. Returns lines, and the entry for the file with what changed here."""
    content = content_at(folder, theirs)
    if not content:
        return [], b""
    ours, there, before = (read_settings(text) for text in ((folder / SETTINGS).read_bytes(), content, content_at(folder, last)))
    if there.get("schema") != ours.get("schema"):
        return [f"The settings of the project in the private repository ({SETTINGS}) are of another version of this component, or nobody can read them. They were not taken, and those of this computer stay here. "
                "Install the same version on every computer"], b""
    lines, taken, pushed = [], {}, {}
    for name in SHARED:
        here, new = ours.get(name), there.get(name)
        if here == new:
            if name == TASKS:
                answer(folder, "config", "--unset", "memory.not-taken")
            continue
        if new is not None and not is_fitting(name, new):
            lines.append(f"The setting {name} in the private repository has a value that it cannot have. It was not taken")
        elif name == TASKS and here and new is not None and (new != before.get(name) or f"{here} {new}" == answer(folder, "config", "memory.not-taken")):
            lines.append(f"Another team names {new} as the repository of the tasks, and here it is {here if is_fitting(name, here) else 'another one'}. It was not taken, because the tasks are published there. "
                         f"When the user says that it is right, run here: repository {new}")
            git(folder, "config", "memory.not-taken", f"{here} {new}")  # else the next turn takes it for a change of this computer, and pushes ours over it
        elif new is not None and new != before.get(name):
            lines.append(f"Another team changed a setting of the project: {name} is {new} now, and it was {here if is_fitting(name, here) else 'not set'} here")
            taken[name] = new
        elif is_fitting(name, here):
            pushed[name] = here
        else:
            lines.append(f"The setting {name} of this computer has a value that it cannot have, so it stays here")
    if taken:
        write(folder, SETTINGS, as_json({**ours, **taken}))
    if not pushed:
        return lines, b""
    blob = git(folder, "hash-object", "-w", "--no-filters", "--stdin", text=as_json({**there, **pushed})).decode().strip()
    return lines, f"{FILES[0]} {blob}\t{SETTINGS}\0".encode()


def as_json(settings: dict) -> bytes:
    return (json.dumps(settings, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def content_at(folder: Path, commit: str) -> bytes:
    """The settings there. Empty when it has none, and without any setting when it is too large."""
    blob = answer(folder, "rev-parse", "-q", "--verify", f"{commit}:{SETTINGS}")
    return read_blobs(folder, [blob], RECORD_BYTES).get(blob, b"{}") if blob else b""


def write(folder: Path, name: str, content: bytes) -> bool:
    """Whole or not at all, because a chat may read it at the same moment."""
    place = folder / name
    if not has_place(folder, name):
        return False
    place.parent.mkdir(parents=True, exist_ok=True)
    part = place.with_name(f"{os.getpid()}.part")
    try:
        part.write_bytes(content)
        os.replace(part, place)
    finally:
        part.unlink(missing_ok=True)
    return True


def has_place(folder: Path, name: str) -> bool:
    """Whether every computer can have the name, and no link on the way leads to another place."""
    if len(name.encode()) > NAME_BYTES or any(len(part.encode()) > PART_BYTES for part in name.split("/")):
        return False
    return os.path.realpath((folder / name).parent) == os.path.join(os.path.realpath(folder), *Path(name).parent.parts)


def differences(folder: Path, command: str, *arguments: str) -> list:
    """For each file its mode before and now, what it held and holds, its name, and the entry that puts it back in the index."""
    parts = git(folder, command, "--raw", "-z", "--no-renames", "--no-abbrev", *arguments).split(b"\0")
    return [(old_mode, mode, old_blob, blob, os.fsdecode(path), f"{old_mode} {old_blob}\t".encode() + path + b"\0")
            for entry, path in zip(parts[::2], parts[1::2]) for old_mode, mode, old_blob, blob, _ in [entry.decode().lstrip(":").split()]]


def fail(error: OSError) -> None:
    raise error


def collect(folder: Path, base: str, team: str, changes: bytes) -> tuple:
    """Takes everything that changed into the index, and out again what stays here or belongs to another team. Returns a line for each file left out, and the tree to push."""
    for _ in os.walk(folder, onerror=fail):  # git passes over a folder that it cannot read
        pass
    try:
        git(folder, "read-tree", base)  # what somebody added by hand does not count
    except ShareError as error:
        if "invalid path" not in str(error):
            raise
        raise ShareError(f"the repository holds a file with a name that this computer cannot have ({error}). Rename or delete it on the computer it comes from, or on the page of the repository. Until then nothing goes up from here")
    own = (*RECORDS, f"teams/{team}/")
    in_the_way = [name for mode, _, name in files_there(folder, base) if any(place.startswith(f"{name}/") for place in own) or mode not in (*FILES, LINK) and name.startswith(own)]  # a file or a repository in the place of our folder
    git(folder, "update-index", "--force-remove", "-z", "--stdin", text=b"".join(os.fsencode(name) + b"\0" for name in in_the_way))
    git(folder, "add", "-A", "-f", "--", ".", *(f":(exclude,glob){name}" for name in STAYS_HERE))
    changed = differences(folder, "diff-index", "--cached", base)
    contents = read_blobs(folder, [blob for _, mode, _, blob, name, _ in changed if mode in FILES and name.startswith((*own, *ONCE))])
    there = teams_there(folder, base, {name: old_blob for old_mode, mode, old_blob, _, name, _ in changed if old_mode in FILES and mode in FILES and name.startswith(RECORDS)})
    lines, back, without_team, of_others = [], b"", [], []
    for old_mode, mode, _, blob, name, before in changed:
        issues.check_time()
        content = contents.get(blob, b"")
        text, is_record, problem = text_of(name, content), name.startswith(RECORDS), ""
        goes_up = (mode in FILES or not is_record) and is_of(team, name, content) and there.get(name, team) == team or name in ONCE and old_mode == MISSING or mode == MISSING and name in in_the_way  # a record is never deleted there
        if mode not in (*FILES, MISSING) and f"{name}/".startswith(own):  # also in the place of a whole folder
            problem = "is a link or a repository of its own"
        elif goes_up and mode != MISSING:
            problem = secret_in(text)
        elif is_record and mode != MISSING:
            (of_others if parse(Path(name), content).get("team") else without_team).append(without_value(name, text))
        if problem:
            lines.append(f"Not pushed: {without_value(name, text)} {problem}")
        if problem or not goes_up:  # the rest stays on GitHub as it is, also what a newer version of this component put there
            back += before
    if without_team:
        lines.append(f"Not pushed: {counted(without_team)}: it does not say which team wrote it. Run `share` once")
    if of_others:
        lines.append(f"Not pushed: {counted(of_others)}: it is of another team, and not like this in the repository. Only the computer of that team pushes it")
    if back or changes:
        git(folder, "update-index", "-z", "--index-info", text=back + changes)  # the last entry for a name counts
    return lines, git(folder, "write-tree").decode().strip()


def text_of(name: str, content: bytes) -> str:
    return f"{name}\n{content.replace(bytes(1), b'').decode('utf-8', 'replace')}"  # without the zeros of UTF-16


def read_blobs(folder: Path, names: list, limit: int = 0) -> dict:
    """Each content once. With a limit, a larger one is left out without reading it."""
    names = sorted(set(names))
    if limit:
        sizes = git(folder, "cat-file", "--batch-check=%(objectname) %(objectsize)", text="".join(f"{name}\n" for name in names).encode()).decode().split()
        names = [name for name, size in zip(sizes[::2], sizes[1::2]) if int(size) <= limit]
    output, contents, place = git(folder, "cat-file", "--batch", text="".join(f"{name}\n" for name in names).encode()), {}, 0
    while place < len(output):
        end = output.index(b"\n", place)
        name, _, size = output[place:end].decode().split()
        contents[name] = output[end + 1:end + 1 + int(size)]
        place = end + 2 + int(size)
    return contents


def secret_in(text: str) -> str:
    for kind, pattern in SECRETS.items():
        issues.check_time()
        if pattern.search(text):
            return f"holds what looks like {kind}. Take it out of the file and of its name, and change it where it is used"
    return ""


def without_value(name: str, text: str) -> str:
    """The name of a record holds its title, and the title can hold the key. Date and id come first, and they are enough to find it."""
    found = " ".join(re.split(r"[\s=:|>]+", hit[0], maxsplit=1)[-1] for pattern in SECRETS.values() for hit in pattern.finditer(text)).lower()  # not the word before it, such as `password`
    words, (*folders, file) = set(re.findall(r"[\w-]{4,}", found)), name.split("/")
    record = re.match(r"\d{8}T\d{6}Z-\w{4}(?=-)", file)
    return shown("/".join("\u2026" if any(word in part.lower() for word in words) else part for part in (*folders, record[0] if record else file)))
