"""Removes what finished work left on this computer: worktrees, the folders of tasks in tests/tmp, and the trial chats that ran in them. Standard library only.

A deletion is final. So whatever does not meet every single point stays, and the report says why."""
import contextlib
import json
import os
import re
import shutil
import stat
from pathlib import Path

import mem

CHAT_FOLDERS = "/tmp/claude-"  # where Claude Code keeps the temporary folders of the chats. Only the member who made one knows whether it is finished
NOT_SEEN = "Processes of other accounts, such as root in a container, cannot be seen."
issues = mem.github()


def command(root: Path, words: list) -> int:
    if words not in ([], ["delete"]):
        raise mem.MemError("usage: team clean | team clean delete. Without a word it only shows what would go")
    if not Path("/proc/self/cwd").exists():
        raise mem.MemError("nothing was deleted: only on Linux can it be seen whether a process still runs in a folder")
    os.environ["GIT_ALLOW_PROTOCOL"] = ""  # hardening
    scratch = root / "tests" / "tmp"
    if scratch.resolve() != scratch:
        raise mem.MemError(f"nothing was deleted: {scratch} leads to another place")
    repositories = [folder for folder in (root, *sorted(root.iterdir()))
                    if (folder / ".git").is_dir() and not folder.is_symlink() and folder != mem.memory_folder(root)]
    try:
        online = read_github(root, repositories)
        known = {commit for folder in repositories for commit in git(folder, "rev-list", "--all").split()}
        before = count(repositories, scratch)
    except Exception as error:
        raise mem.MemError(printable(f"nothing was deleted, because GitHub or git did not answer in full: {mem.one_line(str(error))}"))
    gone, in_part, stays, room = [], [], [], 0

    def let_go(name: str, why: str, paths: list, *action) -> None:
        nonlocal room
        size = sum(map(size_of, paths))
        problem = reason(*action) if words else ""
        made = size - sum(map(size_of, paths)) if words else size
        room += made
        (in_part if problem else gone).append(f"- {name}, at least {megabytes(made)}: {problem or why}")

    try:
        for repository in repositories:
            for worktree in worktrees(repository):
                path = Path(worktree["worktree"])
                if why := reason(why_worktree_stays, repository, worktree, online["pulls"]):
                    stays.append(f"- worktree {path}: {why}")
                else:  # never by force, so git looks once more by itself
                    let_go(f"worktree {path}", f"{pulls_of(worktree, online['pulls'])[0]['url']} is merged", [path], git, repository, "worktree", "remove", str(path))
        for folder in sorted(path for path in scratch.glob("*") if path.is_dir()):
            if why := reason(why_folder_stays, root, folder, online, known):
                stays.append(f"- {folder}: {why}")
                continue
            chats, others = trial_chats(folder)
            stays += [f"- {path}: the chat also worked outside {folder}, or its transcript cannot be read" for path in others]
            let_go(str(folder), f"its Issue is closed. With it {len(chats)} transcripts of trial chats", [folder, *(path for chat in chats for path in with_its_agents(chat))], delete, folder, chats)
    except Exception as error:  # what was deleted until now has to be told
        stays.append(f"- everything that is not named here: the cleaning broke off: {type(error).__name__}")
    try:
        after = count(repositories, scratch)
    except Exception:
        after = dict.fromkeys(before, "not known")
    lines = [f"{'Deleted' if words else 'Would be deleted'}, at least {megabytes(room)}:", *(gone or ["- nothing"]), "", *(["Only in part, or not at all, because of an error:", *in_part, ""] if in_part else []),
             "Stays:", *(stays or ["- nothing"]), "", "Before and after:", *(f"- {what}: {before[what]}, then {after[what]}" for what in before), "", NOT_SEEN]
    print("\n".join(map(printable, lines)))
    return 0


def printable(line: str) -> str:
    """One line, whatever a name in it holds."""
    return re.sub(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]", "?", line).encode("utf-8", "replace").decode("utf-8")


def reason(check, *arguments) -> str:
    """Why it stays. What cannot be looked at stays too, whatever the error is, and the report still comes."""
    try:
        return check(*arguments)
    except Exception as error:  # the text of one from the system names a file
        return f"it could not be checked, or not be deleted in full: {error.strerror if isinstance(error, OSError) else error}"


def git(folder: Path, *arguments: str) -> str:
    return issues.run(folder, "git", *arguments)


# --- what GitHub says, read in full before anything is deleted ---

def read_github(root: Path, repositories: list) -> dict:
    tasks = issues.repository_of(root, mem.read_format(mem.memory_folder(root)).get("tasks_repository", ""))
    states, pulls, texts = {}, {}, []
    found = [tasks, *map(issues.repository_of, repositories)]
    if others := [repository["full"] for repository in found if repository["host"].lower() != tasks["host"].lower()]:
        raise issues.GitHubError(f"{others[0]} is on another host than the tasks")
    for repository in {repository["name"]: repository for repository in found}.values():
        entries = ask(root, repository, "issues?state=all&", r'{url: .html_url, state, text: "\(.title)\n\(.body)"}')
        states.update({entry["url"].lower(): entry["state"] for entry in entries})  # pull requests are among them, at /pull/
        comments = [comment for part in ("issues", "pulls") for comment in ask(root, repository, f"{part}/comments?", "{url: .html_url, text: .body}")]
        texts += [(entry["url"], entry["text"]) for entry in (*entries, *comments) if states.get(entry["url"].partition("#")[0].lower()) == "open"]
        for pull in ask(root, repository, "pulls?state=all&", '{url: .html_url, last: .head.sha, branch: .head.ref, state: (if .merged_at then "merged" else .state end)}'):
            pulls.setdefault(pull["last"], []).append(pull)
    return {"tasks": tasks["url"], "states": states, "pulls": pulls, "texts": texts}


def ask(root: Path, repository: dict, path: str, fields: str) -> list:
    lines = issues.gh(root, "api", "--hostname", repository["host"], "--paginate", f"repos/{repository['name']}/{path}per_page=100", "--jq", f".[] | {fields}")
    return [json.loads(line) for line in lines.split("\n") if line]


# --- what may go ---

def worktrees(repository: Path) -> list:
    """Without the first one, which is the repository itself."""
    blocks = git(repository, "worktree", "list", "--porcelain", "-z").split("\0\0")[1:]
    return [dict(line.partition(" ")[::2] for line in block.split("\0") if line) for block in blocks if block.strip("\0")]


def pulls_of(worktree: dict, pulls: dict) -> list:
    """With the same last commit and the same branch. A new worktree has the last commit of whatever it was made from."""
    return [pull for pull in pulls.get(worktree.get("HEAD"), []) if worktree.get("branch") == f"refs/heads/{pull['branch']}"]


def why_worktree_stays(repository: Path, worktree: dict, pulls: dict) -> str:
    path = Path(worktree["worktree"])
    if any(place.as_posix().startswith(CHAT_FOLDERS) for place in (path, path.resolve())):
        return "it lies in the temporary folder of a chat, where nothing is deleted"
    if "locked" in worktree or not path.is_dir():
        return "it is locked" if "locked" in worktree else "its folder is not there"
    own = pulls_of(worktree, pulls)
    if not own:
        return "its branch and its last commit are not those of a pull request"
    if waiting := [pull["url"] for pull in own if pull["state"] != "merged"]:
        return f"its pull request {waiting[0]} is not merged"
    if mem.main_repository(path) != repository or Path(git(path, "rev-parse", "--path-format=absolute", "--git-common-dir")) != repository / ".git":
        return "its .git leads to another repository"
    if changed := git(path, "status", "--porcelain", "--untracked-files=all", "--ignored"):
        return f"it holds changed or new files, those that git ignores included: {mem.one_line(changed)}"
    if re.search(r"(?m)^[a-zS] ", git(path, "ls-files", "-v")):
        return "it holds files whose changes git was told to overlook"
    return process_in(path)


def why_folder_stays(root: Path, folder: Path, online: dict, known: set) -> str:
    number, address = folder.name, f"{online['tasks']}/issues/{folder.name}"
    state = online["states"].get(address.lower())
    if folder.is_symlink() or folder == root / mem.MOVED_AWAY:
        return "it is a link" if folder.is_symlink() else "it holds backups of the memory"
    if not state:
        return f"{address} is no Issue, so nothing says to which task it belongs"
    if others := [task["issue"] for task in mem.tasks(root) if mem.issue_number(task) == number and task["issue"].lower() != address.lower()]:
        return f"another task has the same number: {others[0]}"
    if state != "closed":
        return "its Issue is open"
    if any(task["state"] not in issues.CLOSED for task in mem.tasks(root) if task.get("issue", "").lower() == address.lower()):
        return "its task is not finished"
    if names_it := [where for where, text in (*online["texts"], *open_work(root)) if re.search(rf"tmp[\\/]+{number}(?!\d)", text)]:
        return f"open work names it: {names_it[0]}"
    mounts = [re.sub(r"\\([0-7]{3})", lambda code: chr(int(code[1], 8)), line.split()[4]) for line in mem.read_file(Path("/proc/self/mountinfo"), errors="replace").splitlines()]
    if any(folder in (Path(mount), *Path(mount).parents) for mount in mounts):
        return "something is mounted in it"
    return repository_in(folder, known) or process_in(folder)


def open_work(root: Path) -> list:
    """The open handoffs, and every file in the folder of a task that is not finished."""
    handoffs = [(record["path"].name, record["title"] + record["body"]) for record in mem.active(mem.memory_folder(root), "handoff")]
    plans = [task["path"] for task in mem.tasks(root) if task["state"] not in issues.CLOSED]
    documents = [path for plan in plans for path in ([plan] if plan.parent == mem.plans_dir(root) else filter(Path.is_file, plan.parent.rglob("*")))]
    return [*handoffs, *((path.name, mem.read_file(path, errors="replace")) for path in documents)]


def repository_in(folder: Path, known: set) -> str:
    for place, folders, files in os.walk(folder, onerror=stop):
        if ".git" in files or "HEAD" in files and {"objects", "refs", "worktrees"} <= {*folders}:
            return "it holds a worktree, or the repository of one"
        if "HEAD" in files and {"objects", "refs"} <= {*folders}:
            try:
                commits = git(folder, f"--git-dir={place}", "rev-list", "--all", "--reflog")
            except issues.GitHubError:
                return "it holds a repository that git cannot read"
            if {*commits.split()} - known:
                return "it holds commits that no repository of the project has"
    return ""


def stop(error: OSError) -> None:
    raise error


def process_in(folder: Path) -> str:
    """A chat that is open there is a process too. Linux shows only the processes of this account."""
    named = re.compile(rf"({re.escape(str(folder))}|{re.escape(str(folder.resolve()))})(?![\w-])")
    for process in Path("/proc").glob("[0-9]*"):
        seen = []
        with contextlib.suppress(OSError):  # it ended, or belongs to another account
            place = os.readlink(process / "cwd")
            words = (process / "cmdline").read_bytes().decode("utf-8", "replace").split("\0")
            seen += [place, *words, *(form(os.path.join(place, word)) for word in words for form in (os.path.normpath, os.path.realpath))]
            for file in (process / "fd").iterdir():
                with contextlib.suppress(OSError):  # it was closed in the meantime
                    seen.append(os.readlink(file))
        if any(map(named.search, seen)):
            return f"process {process.name} runs in it or uses it"
    return ""


# --- chats of trials ---

def chat_folders(folder: Path) -> list:
    """Claude Code names them by the folder that the chat was started in, with a - for every other character. So another folder can have the same name."""
    name, projects = re.sub(r"[^A-Za-z0-9]", "-", str(folder)), mem.config_dir() / "projects"
    return sorted(path for path in projects.glob(f"{name}*") if path.name == name or path.name.startswith(f"{name}-"))


def trial_chats(folder: Path) -> tuple:
    """The transcripts of the chats that ran nowhere but in this folder, and those that may be of another one."""
    own, others = [], []
    for transcript in (path for place in chat_folders(folder) for path in sorted(place.glob("*.jsonl"))):
        try:
            rows = [json.loads(row) for row in transcript.read_text(encoding="utf-8").split("\n") if row]
            places = {Path(row["cwd"]) for row in rows if row.get("cwd")}
        except Exception:
            places = set()
        (own if places and all(folder in (place, *place.parents) for place in places) else others).append(transcript)
    return own, others


def with_its_agents(transcript: Path) -> list:
    return [path for path in (transcript, transcript.with_suffix("")) if path.exists()]


def delete(folder: Path, chats: list) -> str:
    shutil.rmtree(folder)
    for path in (path for chat in chats for path in with_its_agents(chat)):
        with contextlib.suppress(OSError):
            shutil.rmtree(path) if path.is_dir() else path.unlink()
    for place in {path.parent for path in chats}:
        with contextlib.suppress(OSError):  # it holds something else
            place.rmdir()
    left = len([chat for chat in chats if with_its_agents(chat)])
    return f"the folder is gone, and {left} of its transcripts could not be deleted" if left else ""


# --- the numbers ---

def size_of(path: Path) -> int:
    """The room that is free once it is gone. A file with a second name somewhere, such as in a clone, is left out. Others work meanwhile, and one may be gone again."""
    size = 0
    for name in (path, *(os.path.join(place, name) for place, folders, files in os.walk(path) for name in (*folders, *files))):
        with contextlib.suppress(OSError):
            info = os.lstat(name)
            size += info.st_blocks * 512 if info.st_nlink == 1 or stat.S_ISDIR(info.st_mode) else 0
    return size


def megabytes(size: int) -> str:
    return f"{size / 1024 ** 2:.1f} MB"


def count(repositories: list, scratch: Path) -> dict:
    found = {"worktrees": [Path(worktree["worktree"]) for repository in repositories for worktree in worktrees(repository)],
             "folders in tests/tmp": [path for path in scratch.glob("*") if path.is_dir() and not path.is_symlink()],
             "transcripts of trial chats": [path for place in chat_folders(scratch) for path in place.glob("*.jsonl")]}
    return {what: f"{len(paths)} with {megabytes(sum(size_of(path) for path in paths if path.exists()))}" for what, paths in found.items()}
