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

BRANCH, PUSHED = "refs/heads/main", "refs/memory/pushed"  # the second one is what this component pushed last
LEFT_LOCK_SECONDS = 60  # of a git that was killed
STAYS_HERE = ("here.txt", "**/*.part", "teams/*/local/chats/**",  # the last answers: they change with every turn
              *(f"teams/*/local/{name}" for name in ("*.lock", "last-sync", "imported.json", "not-pushed.txt")))
FILES = ("100644", "100755")  # the other modes are links and repositories
PLACEHOLDER = r"(<[^>\n]{0,200}>|\[[^]\n]{0,200}\]|\$\{[^}\n]{0,200}\}|\$\([^)\n]{0,200}\)|\$(?-i:[A-Z][A-Z0-9_]*)|\.\.\.)(?=$|[\s\"'`*,;|.)<@\\])"
VALUE = rf"(?![\"'`*\\]|{PLACEHOLDER})"  # a placeholder counts only when nothing comes after it
NAMED = (r"((?<=[a-z0-9]_)pass(?![a-z])|(?<!(?<!\\)[a-z])pass(?=[\"'`]*\s*=)|passw(or)?ds?|passphrase|pwd|secret|token|credentials?|\u05e1\u05d9\u05e1\u05de\u05d4"  # the last one is Hebrew
         r"|(api|access|account|private|secret|encryption|signing)[ _-]?key)([_-][\w-]{1,20})?( for [\w .-]{1,20}| \([^)\n]{1,30}\))?")
# The start of a key may stand right after a written \n, as in a log. When in doubt a file stays here: a wrong hit costs one line, and what was pushed cannot be taken back
SECRETS = {kind: re.compile(pattern, re.IGNORECASE) for kind, pattern in {  # a file name is in lower case, and has - for _
    "a key of GitHub": r"(?<!(?<!\\)[a-z0-9])(gh[pousr][_-][a-z0-9]{20,}|github[_-]pat[_-]\w{20,})",
    "a key of Anthropic or OpenAI": r"(?<!(?<!\\)[a-z0-9])sk-[\w-]{20,}",
    "a key of AWS": r"(?<!(?<!\\)[a-z0-9])a[ks]ia[0-9a-z]{16}(?![a-z0-9])",
    "a key of Google": r"(?<!(?<!\\)[a-z0-9])(aiza[\w-]{30,}|ya29\.[\w-]{20,}|gocspx-[\w-]{20,})",
    "a key of Slack": r"(?<!(?<!\\)[a-z0-9])(xox[a-z]-[\w-]{10,}|xapp-[\w-]{10,})|hooks\.slack\.com/services/\w+/\w+/\w+",
    "a key of an AI service": r"(?<!(?<!\\)[a-z0-9])((gsk|hf|pcsk|r8|lsv2_pt|lsv2_sk)_\w{20,}|(tvly|xai|pplx)-[\w-]{20,}|pa-[\w-]{40,})",
    "a key of a developer service": r"(?<!(?<!\\)[a-z0-9])(glpat-[\w-]{16,}|(npm|dckr_pat|dop_v1)_[\w-]{20,}|pypi-[\w-]{30,}|atatt3[\w=-]{20,}|dapi[0-9a-f]{32})",
    "a key of a cloud or web service": r"(?<!(?<!\\)[a-z0-9])(([rs]k_(live|test)|whsec)_\w{16,}|sg\.[\w-]{16,}\.[\w-]{16,}|[0-9]{8,10}:aa[\w-]{30,}|[\w~.-]{3}8q~[\w~.-]{30,}|sig=[\w%+/-]{20,})",
    "a private key": r"-----begin [a-z ]*private key|putty-user-key-file",
    "a token": r"(?<!(?<!\\)[a-z0-9])(eyj[\w-]{10,400}\.eyj[\w-]{10,4000}\.[\w-]{10,}|bearer\s+(?=[a-z+/._~-]*[0-9])[\w.~+/-]{16,}|authorization[\"'`*]*\s*[:=]\s*[\"'`*]*basic\s+[\w+/=]{8,})",
    "a password in an address": rf"(?<!(?<!\\)[a-z0-9])[a-z][a-z0-9+.-]{{1,15}}://[^\s/:@]{{0,100}}:{VALUE}[^\s/@]{{3,200}}@",
    "a password in a command": rf"(?<![\w-])(--(password|token|secret|api-key)[ =]+[\"']?{VALUE}\S{{4,}}|(-u|--user)[ =]?[\"']?[^\s:\"']{{1,100}}:(?![0-9]+\b){VALUE}\S{{4,}}"
                               rf"|(sshpass|mysql|mariadb)\w*\s([^\n]{{0,200}}\s)?-p\s?[\"']?{VALUE}\S{{4,}}|login\s+\S+\s+password\s+{VALUE}\S{{4,}})",
    "a password": rf"{NAMED}([\"'`*_ \t\\]*(=>|->|[:=|]{{1,2}})[\"'`*_ \t\\]*{VALUE}\S{{4,}}|[\"',\s-]{{1,60}}value[\"']?\s*[:=]\s*[\"']?{VALUE}\S{{4,}}|[^>\n]{{0,40}}>{VALUE}[^\s<]{{4,200}}</)",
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
        result = subprocess.run(command, cwd=folder, env={**environment, "GIT_TERMINAL_PROMPT": "0", "GIT_NO_REPLACE_OBJECTS": "1"}, input=text, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=240)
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
        raise ShareError(f"{repository['url']} is not private, so others can read what is in it")
    return repository


def addresses_inside(project: Path, memory: Path) -> set:
    """Where the repositories in the project folder go. An empty one looks as if it was made for the memory."""
    named, found = set(), set()
    for place, folders, files in os.walk(project):
        if ".git" in (*folders, *files) and Path(place) != memory:
            named.update(re.findall(r"^remote\..*url (.+)$", answer(Path(place), "config", "--get-regexp", r"^remote\..*url$"), flags=re.MULTILINE))
        folders[:] = [name for name in folders if name not in (".git", ".venv", "node_modules")]
    for address in named:
        try:
            found.add(issues.repository_of(project, address)["url"])
        except issues.GitHubError:  # not on GitHub, or this account may not write there
            continue
    return found


def connect(folder: Path, address: str) -> str:
    """Only an empty repository, or the one that already holds this folder, so that the records of two projects never meet."""
    url, project = private_repository(folder, address)["url"], folder.parent
    before = {name: answer(folder, "config", name) for name in ("memory.project", "memory.address")}
    if before["memory.project"]:
        if before["memory.address"] not in ("", url):  # empty: somebody stopped it
            raise ShareError(f"it goes to {before['memory.address']} already")
        other = Path(before["memory.project"])
        if other != project and (other / folder.name / ".git").exists():
            raise ShareError(f"{url} belongs to the project in {other.as_posix()}, and this folder is a copy of it. Delete {(folder / '.git').as_posix()}, and name another repository")
    if url in addresses_inside(project, folder):
        raise ShareError(f"{url} is the repository of the project itself, or of one inside its folder")
    theirs = run_git(folder, "ls-remote", url).decode("utf-8").partition("\t")[0]
    if theirs and not answer(folder, "cat-file", "-t", theirs):
        raise ShareError(f"{url} is not empty, and what it holds does not come from this folder")
    run_git(folder, "init", "-q", "--template=", folder.as_posix())
    for name, value in {"memory.address": url, "memory.project": project.as_posix()}.items():
        git(folder, "config", name, value)
    git(folder, "symbolic-ref", "HEAD", BRANCH)
    return url


def send(folder: Path, team: str) -> list:
    """Pushes what changed. Returns a line for each thing that is not on GitHub now, the most important one first."""
    lines = []
    try:
        project, address = (git(folder, "config", name).decode().strip() for name in ("memory.project", "memory.address"))
        if os.path.normcase(project) != os.path.normcase(folder.parent.as_posix()):
            raise ShareError(f"the project was in {project} when it was connected. When it was moved, connect it again with the same address: share <address>. "
                             f"When this is a copy, delete {(folder / '.git').as_posix()}, because each project has a repository of its own")
        for lock in (folder / ".git").rglob("*.lock"):
            if time.time() - lock.stat().st_mtime > LEFT_LOCK_SECONDS:
                lock.unlink()
        theirs = run_git(folder, "ls-remote", address, BRANCH).decode("utf-8").partition("\t")[0]
        if theirs and not answer(folder, "cat-file", "-t", theirs):
            raise ShareError(f"{address} holds something that does not come from this folder")
        is_ours = theirs and theirs == answer(folder, "rev-parse", "-q", "--verify", PUSHED)  # otherwise all of it is searched again
        lines, tree = collect(folder, theirs if is_ours else git(folder, "mktree").decode().strip())
        url = private_repository(folder, address)["url"]  # asked in every turn, and right before the push
        if tree != answer(folder, "rev-parse", "-q", "--verify", f"{theirs}^{{tree}}"):
            theirs = git(folder, "commit-tree", tree, *(["-p", theirs] if theirs else []), "-m", f"Memory of the team {team}").decode().strip()
            git(folder, "push", "-q", "--no-verify", "--no-follow-tags", url, f"{theirs}:{BRANCH}")  # the hook of the harness keeps everybody else away from main
        for name in (PUSHED, BRANCH):
            git(folder, "update-ref", name, theirs)
    except Exception as error:  # whatever it is, a chat has to hear that nothing went up
        lines.insert(0, f"Nothing was pushed to the private repository: {error}. All of it is saved here, and the next turn tries again")
    return lines


def fail(error: OSError) -> None:
    raise error


def collect(folder: Path, base: str) -> tuple:
    """Takes everything that changed into the index, and out again what stays here. Returns a line for each file left out, and the tree to push."""
    for _ in os.walk(folder, onerror=fail):  # git passes over a folder that it cannot read
        pass
    git(folder, "read-tree", base)  # what somebody added by hand does not count
    git(folder, "add", "-A", "-f", "--", ".", *(f":(exclude,glob){name}" for name in STAYS_HERE))
    parts = git(folder, "diff-index", "--cached", "--raw", "-z", "--no-renames", "--no-abbrev", base).split(b"\0")
    changed = [(*entry.decode().lstrip(":").split(), path) for entry, path in zip(parts[::2], parts[1::2])]
    contents = read_blobs(folder, [blob for _, mode, _, blob, _, _ in changed if mode in FILES])
    lines, back = [], b""
    for old_mode, mode, old_blob, blob, _, path in changed:
        name = os.fsdecode(path)
        text = f"{name}\n{contents.get(blob, b'').replace(bytes(1), b'').decode('utf-8', 'replace')}"  # without the zeros of UTF-16
        problem = "" if mode == "000000" else secret_in(text) if mode in FILES else "is a link or a repository of its own"
        if problem:
            lines.append(f"Not pushed: {without_value(name, text)} {problem}")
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


def secret_in(text: str) -> str:
    kind = next((kind for kind, pattern in SECRETS.items() if pattern.search(text)), "")
    return f"holds what looks like {kind}. Take it out of the file and of its name, and change it where it is used" if kind else ""


def without_value(name: str, text: str) -> str:
    """The name of a record holds its title, and the title can hold the key. Date and id come first, and they are enough to find it."""
    found = " ".join(hit[0] for pattern in SECRETS.values() for hit in pattern.finditer(text)).lower()
    words, (*folders, file) = set(re.findall(r"[\w-]{4,}", found)), name.split("/")
    record = re.match(r"\d{8}T\d{6}Z-\w{4}(?=-)", file)
    return "/".join("\u2026" if any(word in part.lower() for word in words) else part for part in (*folders, record[0] if record else file))
