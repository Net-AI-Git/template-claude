"""Keeps the memory folder in a private repository: searches what changed for passwords and keys, checks that the repository is private, and pushes.
Every push is one commit on top of what GitHub has, made from an index whose whole difference was searched in the same run. So nothing gets there
unsearched, also not what somebody committed in the folder by hand.
Standard library only. Loaded by the `share` command and by a hook in the background, never by a hook that a chat waits for."""
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import issues

BRANCH, PUSHED = "refs/heads/main", "refs/remotes/origin/main"  # the second one is what GitHub had after the last push
LEFT_LOCK_SECONDS = 60  # of a git that was killed
STAYS_HERE = ("here.txt", "**/*.part", "teams/*/local/chats/**",  # the last answers: they change with every turn
              *(f"teams/*/local/{name}" for name in ("*.lock", "last-sync", "imported.json", "not-pushed.txt")))
FILES = ("100644", "100755")  # the other modes are links and repositories
PLACEHOLDER = (r"<[^>\n]*>|\[[^]\n]*\]|\([^)\n]*\)|\{[^}\n]*\}|\$[{(]|\$(?-i:[A-Z][A-Z0-9_]*)(?![\w-])|%(\w+%|[s(])|\.\.\.|\u2026")
VALUE = rf"(?![\"'`*]|{PLACEHOLDER})"
NAMED = (r"((?<=[a-z0-9]_)pass(?![a-z])|(?<![a-z])pass(?=[\"'`]*\s*=)|passw(or)?ds?|passphrase|pwd|secret|token|credentials?|\u05e1\u05d9\u05e1\u05de\u05d4"  # the last one is Hebrew
         r"|(api|access|account|private|secret|encryption|signing)[ _-]?key)([_-][\w-]{1,20})?( for [\w .-]{1,20}| \([^)\n]{1,30}\))?")
# When in doubt a file stays here: a wrong hit costs one line, and what was pushed cannot be taken back
SECRETS = {kind: re.compile(pattern, re.IGNORECASE) for kind, pattern in {  # a file name is in lower case, and has - for _
    "a key of GitHub": r"(?<![a-z0-9])(gh[pousr][_-][a-z0-9]{20,}|github[_-]pat[_-]\w{20,})",
    "a key of Anthropic or OpenAI": r"(?<![a-z0-9])sk-[\w-]{20,}",
    "a key of AWS": r"(?<![a-z0-9])a[ks]ia[0-9a-z]{16}(?![a-z0-9])",
    "a key of Google": r"(?<![a-z0-9])(aiza[\w-]{30,}|ya29\.[\w-]{20,}|gocspx-[\w-]{20,})",
    "a key of Slack": r"(?<![a-z0-9])(xox[a-z]-[\w-]{10,}|xapp-[\w-]{10,})|hooks\.slack\.com/services/\w+/\w+/\w+",
    "a key of an AI service": r"(?<![a-z0-9])((gsk|hf|pcsk|r8|lsv2_pt|lsv2_sk)_\w{20,}|(tvly|xai|pplx)-[\w-]{20,}|pa-[\w-]{40,})",
    "a key of a developer service": r"(?<![a-z0-9])(glpat-[\w-]{16,}|(npm|dckr_pat|dop_v1)_[\w-]{20,}|pypi-[\w-]{30,}|atatt3[\w=-]{20,}|dapi[0-9a-f]{32})",
    "a key of a cloud or web service": r"(?<![a-z0-9])(([rs]k_(live|test)|whsec)_\w{16,}|sg\.[\w-]{16,}\.[\w-]{16,}|[0-9]{8,10}:aa[\w-]{30,}|[\w~.-]{3}8q~[\w~.-]{30,}|sig=[\w%+/-]{20,})",
    "a private key": r"-----begin [a-z ]*private key|putty-user-key-file",
    "a token": r"(?<![a-z0-9])(eyj[\w-]{10,}\.eyj[\w-]{10,}\.[\w-]{10,}|bearer\s+(?=[a-z+/._~-]*[0-9])[\w.~+/-]{16,}|authorization[\"'`*]*\s*[:=]\s*[\"'`*]*basic\s+[\w+/=]{8,})",
    "a password in an address": rf"(?<![a-z0-9])[a-z][a-z0-9+.-]{{1,15}}://[^\s/:@]*:{VALUE}[^\s/@]{{3,}}@",
    "a password in a command": rf"(?<![\w-])(--(password|token|secret|api-key)[ =]+[\"']?{VALUE}\S{{4,}}|(-u|--user)[ =]?[\"']?[^\s:\"']+:(?![0-9]+\b){VALUE}\S{{4,}}"
                               rf"|(sshpass|mysql|mariadb)\w*\s([^\n]{{0,200}}\s)?-p\s?[\"']?{VALUE}\S{{4,}}|login\s+\S+\s+password\s+{VALUE}\S{{4,}})",
    "a password": rf"{NAMED}([\"'`*_ \t]*(=>|->|[:=|]{{1,2}})[\"'`*_ \t]*{VALUE}\S{{4,}}|[^>\n]{{0,40}}>{VALUE}[^\s<]{{4,}}</)",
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
    command = [programs["git"], "-c", "credential.helper=", "-c", f'credential.helper=!"{Path(programs["gh"]).as_posix()}" auth git-credential', *arguments]
    try:
        result = subprocess.run(command, cwd=folder, env={**environment, "GIT_TERMINAL_PROMPT": "0"}, input=text, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=240)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ShareError(f"git did not answer: {error}")
    if result.returncode:
        raise ShareError(" ".join(result.stderr.decode("utf-8", "replace").split())[:300] or f"git {arguments[0]} failed")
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
        raise ShareError(f"{repository['url']} is not private")
    return repository


def connect(folder: Path, address: str) -> str:
    """Only an empty repository, or the one that already holds this folder, so that the records of two projects never meet."""
    url, project = private_repository(folder, address)["url"], folder.parent
    before = {name: answer(folder, "config", name) for name in ("memory.project", "remote.origin.url")}
    if before["memory.project"]:
        if before["remote.origin.url"] != url:
            raise ShareError(f"it goes to {before['remote.origin.url']} already")
        other = Path(before["memory.project"])
        if other != project and (other / folder.name / ".git").exists():
            raise ShareError(f"{url} belongs to the project in {other.as_posix()}, and this folder is a copy of it. Delete {(folder / '.git').as_posix()}, and name another repository")
    theirs = run_git(folder, "ls-remote", url).decode("utf-8").partition("\t")[0]
    if theirs and not answer(folder, "cat-file", "-t", theirs):
        raise ShareError(f"{url} is not empty, and what it holds does not come from this folder")
    run_git(folder, "init", "-q", "--template=", folder.as_posix())
    if not theirs:  # what an earlier repository had does not count here
        git(folder, "update-ref", "-d", PUSHED)
    for name, value in {"remote.origin.url": url, "memory.project": project.as_posix()}.items():
        git(folder, "config", name, value)
    git(folder, "symbolic-ref", "HEAD", BRANCH)
    return url


def send(folder: Path, team: str) -> list:
    """Pushes what changed. Returns a line for each thing that is not on GitHub now."""
    lines = []
    try:
        project = answer(folder, "config", "memory.project")
        if os.path.normcase(project) != os.path.normcase(folder.parent.as_posix()):
            raise ShareError(f"the project was in {project} when it was connected. When it was moved, connect it again with the same address: share <address>. "
                             f"When this is a copy, delete {(folder / '.git').as_posix()}, because each project has a repository of its own")
        for lock in (folder / ".git").rglob("*.lock"):
            if time.time() - lock.stat().st_mtime > LEFT_LOCK_SECONDS:
                lock.unlink()
        pushed = answer(folder, "rev-parse", "-q", "--verify", PUSHED)
        lines, tree = collect(folder, pushed or git(folder, "mktree").decode().strip())
        if tree != answer(folder, "rev-parse", "-q", "--verify", f"{pushed}^{{tree}}"):
            push(folder, tree, pushed, team)
    except (ShareError, issues.GitHubError, OSError) as error:
        lines.append(f"Nothing was pushed to the private repository: {error}. All of it is saved here, and the next turn tries again")
    return lines


def collect(folder: Path, base: str) -> tuple:
    """Takes everything that changed into the index, and out again what stays here. Returns a line for each file left out, and the tree to push."""
    git(folder, "add", "-A", "-f", "--", ".", *(f":(exclude,glob){name}" for name in STAYS_HERE))
    parts = git(folder, "diff-index", "--cached", "--raw", "-z", "--no-renames", "--no-abbrev", base).split(b"\0")
    changed = [(*entry.decode().lstrip(":").split(), path) for entry, path in zip(parts[::2], parts[1::2])]
    contents = read_blobs(folder, [blob for _, mode, _, blob, _, _ in changed if mode in FILES])
    lines, back = [], b""
    for old_mode, mode, old_blob, blob, _, path in changed:
        name = os.fsdecode(path)
        problem = "" if mode == "000000" else secret_in(name, contents[blob]) if mode in FILES else "is a link or a repository of its own"
        if problem:
            lines.append(f"Not pushed: {without_value(name)} {problem}")
            back += f"{old_mode} {old_blob}\t".encode() + path + b"\0"
    if back:
        git(folder, "update-index", "-z", "--index-info", text=back)
    return lines, git(folder, "write-tree").decode().strip()


def read_blobs(folder: Path, names: list) -> dict:
    output, contents, place = git(folder, "cat-file", "--batch", text="".join(f"{name}\n" for name in names).encode()), {}, 0
    while place < len(output):
        end = output.index(b"\n", place)
        name, _, size = output[place:end].decode().split()
        contents[name] = output[end + 1:end + 1 + int(size)]
        place = end + 2 + int(size)
    return contents


def secret_in(name: str, content: bytes) -> str:
    text = f"{name}\n{content.replace(bytes(1), b'').decode('utf-8', 'replace')}"  # without the zeros of UTF-16
    kind = next((kind for kind, pattern in SECRETS.items() if pattern.search(text)), "")
    return f"holds what looks like {kind}. Take it out of the file and of its name, and change it where it is used" if kind else ""


def without_value(name: str) -> str:
    """The name of a record holds its title, and the title can hold the key. Date and id come first."""
    folder, _, file = name.rpartition("/")
    is_in_name = any(pattern.search(name) for pattern in SECRETS.values())
    return f"a file in {folder or 'the memory folder'}" if is_in_name else f"{folder}/{file[:22]}{'…' if len(file) > 22 else ''}".lstrip("/")


def push(folder: Path, tree: str, pushed: str, team: str) -> None:
    url = private_repository(folder, answer(folder, "config", "remote.origin.url"))["url"]
    theirs = run_git(folder, "ls-remote", url, BRANCH).decode("utf-8").partition("\t")[0]
    if theirs != pushed and not (theirs and answer(folder, "cat-file", "-t", theirs)):  # a push that was killed at its end is known here
        raise ShareError(f"{url} holds something else than after the last push")
    author = [part for name in ("user.name=memory", "user.email=memory@localhost") for part in ("-c", name)]
    commit = git(folder, *author, "commit-tree", tree, *(["-p", theirs] if theirs else []), "-m", f"Memory of the team {team}").decode().strip()
    git(folder, "push", "-q", url, f"{commit}:{BRANCH}")
    for name in (PUSHED, BRANCH):
        git(folder, "update-ref", name, commit)
