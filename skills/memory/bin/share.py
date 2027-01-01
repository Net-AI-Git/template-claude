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


def is_of_the_project(project: Path, memory: Path, name: str) -> bool:
    """Whether a repository in the project folder goes there. An empty one looks as if it was made for the memory."""
    for place, folders, _ in os.walk(project):
        config = Path(place, ".git", "config")
        if Path(place) != memory and config.is_file() and re.search(rf"[:/]{re.escape(name)}(\.git)?/?$", config.read_text("utf-8", "replace"), re.MULTILINE | re.IGNORECASE):
            return True
        folders[:] = [folder for folder in folders if folder != ".git"]
    return False


def connect(folder: Path, address: str) -> str:
    """Only an empty repository, or the one that already holds this folder, so that the records of two projects never meet."""
    repository, project = private_repository(folder, address), folder.parent
    url = repository["url"]
    before = {name: answer(folder, "config", name) for name in ("memory.project", "memory.address")}
    if before["memory.project"]:
        if before["memory.address"] not in ("", url):  # empty: somebody stopped it
            raise ShareError(f"it goes to {before['memory.address']} already")
        other = Path(before["memory.project"])
        if other != project and (other / folder.name / ".git").exists():
            raise ShareError(f"{url} belongs to the project in {other.as_posix()}, and this folder is a copy of it. Delete {(folder / '.git').as_posix()}, and name another repository")
    foreign = any(letter.isalpha() and not letter.isascii() for letter in project.name)  # such as in Hebrew: what is left of it says nothing, so the user chooses
    own = "" if foreign else re.sub(r"[^A-Za-z0-9._-]+", "-", project.name).strip("-")  # GitHub takes no other characters
    name = f"{own or '<a name in Latin letters that you choose>'}-team-memory"
    if url != before["memory.address"] and not repository["name"].lower().endswith(f"/{name}".lower() if own else "-team-memory"):
        raise ShareError(f"the memory of this project goes only to a repository named {name}, and {url} has another name")
    if is_of_the_project(project, folder, repository["name"]):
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
    found = " ".join(re.split(r"[\s=:|>]+", hit[0], maxsplit=1)[-1] for pattern in SECRETS.values() for hit in pattern.finditer(text)).lower()  # not the word before it, such as `password`
    words, (*folders, file) = set(re.findall(r"[\w-]{4,}", found)), name.split("/")
    record = re.match(r"\d{8}T\d{6}Z-\w{4}(?=-)", file)
    return "/".join("\u2026" if any(word in part.lower() for word in words) else part for part in (*folders, record[0] if record else file))
