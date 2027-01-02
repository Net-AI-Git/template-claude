import hashlib
import io
import json
import os
import re
import sys
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
VERSION = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]
MEM_COMMAND = f'bash "{(PLUGIN / "bin" / "mem").as_posix()}"'
SCHEMA = 1
NEW_FOLDER, OLD_FOLDER = "_team", "_memory"  # the old one counts until `move` is through
OWN = ("auto", "local", "team")  # what belongs to one team alone: Claude's built-in memory, the state of the chats, the members
MOVED_AWAY = "tests/tmp/55"  # where `move` puts the folder that does not count any more, whole
UNFINISHED = "-unfinished"
TEAM_NAME = re.compile(r"[\w-]{1,40}")  # it becomes the name of a folder
SETTLE_SECONDS = 3  # a hook that started before the switch has written by then
KINDS = {"decision": "decisions", "change": "changes", "handoff": "handoffs"}
REQUIRED_LINE = {"decision": "Why:", "change": "Checked:", "handoff": "Next:"}
LINKS = {"decision": "replaces", "handoff": "closes"}
OPEN_TASK_STATES = ["in progress", "awaiting approval", "approved", "in planning", "on hold"]
TASK_STATES = [*OPEN_TASK_STATES, "idea", "done", "dropped"]
SHOWN_DECISIONS = 7
SHOWN_ITEMS = 10
CARD_CHARS = 1500
START_TEXT_CHARS = 8000
INDEX_MAX_LINES, INDEX_MAX_BYTES = 200, 25_000
NOT_SYNCED = "GitHub: nothing was synced"
ORDER_NOT_SAVED = "The new order was not saved on GitHub, and the next sync takes the one that stands there. Run next again"
SYNC_LOCK_SECONDS = 600  # a sync that broke off must not stop the next ones for good
LISTED_CHARS = 400
START_WAIT_SECONDS = 4.5  # a new chat waits less than 5 seconds for what the other teams recorded
PUSH_WAIT_SECONDS = 60  # what was written while another chat pushed must not wait for the next turn


class MemError(Exception):
    pass


# --- where the memory lives ---

def upwards(folder: Path) -> "Iterator[Path]":
    """A folder and those above it, up to the folder of a task in tests/tmp: a trial there is no part of the project around it."""
    for place in (folder, *folder.parents):
        yield place
        if place.parent.parts[-2:] == ("tests", "tmp"):
            return


def main_repository(folder: Path) -> Path:
    marker = folder / ".git"
    if marker.is_file():
        target = marker.read_text(encoding="utf-8", errors="replace").partition("gitdir:")[2].strip()
        target = (folder / target).resolve().as_posix()
        if "/.git/worktrees/" in target:
            return Path(target.split("/.git/worktrees/")[0])
    return folder


def outermost_repository(start: Path) -> "Path | None":
    found = None
    for folder in upwards(start):
        if folder == Path.home() or folder == Path(folder.anchor):
            break
        if (folder / ".git").exists():
            repository = main_repository(folder)
            found = repository if repository == folder else outermost_repository(repository) or repository
    return found


def find_root(start: Path) -> Path:
    """The nearest folder with a memory, from the outermost repository upwards: a project folder can hold repositories without being one.
    A repository with its own copy of this component is a project of its own, also before it has a memory."""
    start = start.resolve()
    start = outermost_repository(start) or start
    if (start / ".git").exists() and (start / ".claude" / "skills" / "memory").is_dir():
        return start
    if start.name == ".claude":  # the harness of a project, never a project
        start = start.parent
    return next((folder for folder in upwards(start) if has_memory(folder)), start)


def memory_folder(root: Path) -> Path:
    is_moved = (root / NEW_FOLDER / "format.json").is_file() or not (root / OLD_FOLDER / "format.json").is_file()
    return root / (NEW_FOLDER if is_moved else OLD_FOLDER)


def has_memory(root: Path) -> bool:
    return (memory_folder(root) / "format.json").is_file()


def own_folder(root: Path) -> Path:
    """The part of the memory that belongs to the team of this computer."""
    memory = memory_folder(root)
    if memory.name == OLD_FOLDER:
        return memory
    name = memory / "here.txt"
    team = read_file(name).strip() if name.is_file() else {"win32": "windows", "darwin": "mac"}.get(sys.platform, "linux")
    if not TEAM_NAME.fullmatch(team):
        raise MemError(f"{name.as_posix()} does not hold the name of a team in one word, so nothing is read or written")
    return memory / "teams" / team


def own_team(root: Path) -> str:
    """The name of its folder, which stays when the team gets another name. Empty before the move, when a memory has only one team."""
    own = own_folder(root)
    return "" if own == memory_folder(root) else own.name


def new_place(root: Path, path: Path) -> "Path | None":
    """Where a file of the old folder is since the move. None for every other file, and before the move."""
    old = root / OLD_FOLDER
    if old not in (path, *path.parents) or memory_folder(root).name == OLD_FOLDER:
        return None
    return root / NEW_FOLDER / to_new(path.relative_to(old), own_folder(root).name)


def to_new(place: Path, team: str) -> Path:
    return Path("teams", team, place) if place.parts[:1] and place.parts[0] in OWN else place


def to_old(place: Path, team: str) -> Path:
    return Path(*place.parts[2:]) if place.parts[:2] == ("teams", team) else place


def is_scratch(root: Path) -> bool:
    return "/tests/tmp/" in root.as_posix()


def is_allowed(root: Path) -> bool:
    if has_memory(root):
        return True
    import tempfile  # slow to load, and every hook starts a new process
    config, temp = config_dir().resolve(), Path(tempfile.gettempdir()).resolve()
    if root in (Path.home().resolve(), Path(root.anchor)) or is_scratch(root):
        return False
    return not any(root == parent or parent in root.parents for parent in (config, temp))


def config_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def create_folder(root: Path) -> bool:
    memory, own, is_new = memory_folder(root), own_folder(root), not has_memory(root)
    for folder in (*(memory / name for name in KINDS.values()), *(own / name for name in ("auto", "local/chats", "local/summaries", "local/reports"))):
        folder.mkdir(parents=True, exist_ok=True)
    if own != memory and not (memory / "here.txt").exists():
        replace_file(memory / "here.txt", own.name + "\n")
    for folder in (root / NEW_FOLDER, root / OLD_FOLDER):  # the second one is there again when something wrote to the old path
        if folder.is_dir() and not folder.is_symlink() and os.access(folder, os.W_OK | os.X_OK):
            write_once(folder / ".gitignore", "*\n")
    write_once(memory / "format.json", json.dumps({"schema": SCHEMA, "record_language": "English"}, indent=2) + "\n")
    return is_new


def read_format(memory: Path) -> dict:
    return json.loads((memory / "format.json").read_text(encoding="utf-8-sig"))


# --- files ---

def write_once(path: Path, text: str) -> bool:
    try:
        with open(path, "x", encoding="utf-8", errors="surrogateescape", newline="\n") as handle:  # bytes that are no UTF-8 stay as they were
            handle.write(text)
        return True
    except FileExistsError:
        return False


def replace_file(path: Path, text: str) -> None:
    part = path.with_name(f"{path.name}.{os.getpid()}.{random_part()}.part")
    write_once(part, text)
    for attempt in range(12):
        try:
            os.replace(part, path)
            return
        except PermissionError:
            time.sleep(0.02 * (attempt + 1))
    part.unlink()
    raise MemError(f"{path} is locked by another program")


def read_file(path: Path, errors: str = "strict") -> str:
    for attempt in range(12):
        try:
            return path.read_text(encoding="utf-8-sig", errors=errors)
        except PermissionError:  # Windows, while another chat replaces the file
            time.sleep(0.02 * (attempt + 1))
    raise MemError(f"{path} is locked by another program")


def random_part() -> str:
    return "".join("abcdefghijklmnopqrstuvwxyz0123456789"[byte % 36] for byte in os.urandom(4))


def now() -> datetime:
    return datetime.now(timezone.utc)


def slug(title: str) -> str:
    return re.sub(r"[\W_]+", "-", title.lower()).strip("-")[:50].strip("-") or f"untitled-{random_part()}"


def one_line(text: str, limit: int = 160) -> str:
    """Without what nobody sees: a terminal follows control characters, and a chat reads invisible letters."""
    text = "".join(letter for letter in " ".join(text.split()) if unicodedata.category(letter) not in ("Cc", "Cf"))
    return text if len(text) <= limit else text[: limit - 1] + "…"


def with_header(fields: dict, body: str) -> str:
    lines = [f"{key}: {one_line(str(value), 400)}" for key, value in fields.items() if value]
    return "---\n" + "\n".join(lines) + "\n---\n" + body.rstrip() + "\n"


def parse(path: Path, content: "bytes | None" = None) -> dict:
    """With a content: as it will be read when the file is there."""
    text = read_file(path, errors="replace") if content is None else io.TextIOWrapper(io.BytesIO(content), encoding="utf-8-sig", errors="replace").read()
    parts = text.split("---\n", 2) if text.startswith("---\n") else []
    header, body = (parts[1], parts[2]) if len(parts) == 3 else ("", text)
    fields = {key: value.strip() for key, value in re.findall(r"^([a-z_]+):[ \t]*(.*)$", header, flags=re.MULTILINE)}
    title = re.search(r"^# (.+)$", body, flags=re.MULTILINE)
    return {**fields, "title": title.group(1).strip() if title else path.stem, "body": body, "path": path}


# --- records ---

def records(memory: Path, kind: str) -> list:
    return [parse(path) for path in sorted((memory / KINDS[kind]).glob("*.md")) if path.is_file()]


def is_linked(record: dict, links: "set | list") -> bool:
    return record.get("id") in links or record.get("id", "").rpartition("-")[2] in links


def links_of(record: dict, kind: str) -> list:
    return record.get(LINKS.get(kind, ""), "").replace(",", " ").split()


def active(memory: Path, kind: str) -> list:
    """A record replaces or closes only one of its own team, so that nobody can hide what another team decided or left open."""
    found, own, links = records(memory, kind), own_team(memory.parent), {}
    for record in found:
        links.setdefault(team_of(record, own), set()).update(links_of(record, kind))
    return [record for record in found if not is_linked(record, links[team_of(record, own)]) and not is_closing_note(record)]


def is_closing_note(record: dict) -> bool:
    return bool(record.get("closes")) and not record.get("to")


def short_id(record: dict) -> str:
    return one_line(record.get("id", "????")[-4:])


def team_of(record: dict, own: str) -> str:
    """A record without a team is from before 0.6.5, and `share` has not run yet. In the folder from before the move there is only one team."""
    return own and (record.get("team") or own)


def is_ours(root: Path, record: dict) -> bool:
    own = own_team(root)
    return team_of(record, own) == own


def other_team(root: Path, record: dict) -> str:
    if is_ours(root, record):
        return ""
    return f"team {record['team']}" if TEAM_NAME.fullmatch(record["team"]) else "a team without a valid name"


def in_brackets(*parts: str) -> str:
    return f" ({', '.join(filter(None, parts))})" if any(parts) else ""


def add_team(root: Path, there: dict) -> None:
    """Once, before the records meet those of another team. One that is in the repository already is of the team that it is of `there`, also when this computer has an old copy.
    Nothing else in them changes, also not their line ends. Only `push_memory` uses it, because two at the same time would write two lines."""
    memory, count = memory_folder(root), {}
    for kind, folder in KINDS.items():
        for record in records(memory, kind):
            path = record["path"]
            if record.get("id") and "team" not in record and path.resolve() == memory.resolve() / folder / path.name:  # a link can lead to the record of another project
                team = there.get(f"{folder}/{path.name}", own_team(root))
                text = path.read_bytes().decode("utf-8", "surrogateescape")
                replace_file(path, re.sub(r"^(id:.*?)(\r?\n)", lambda line: f"{line[0]}team: {team}{line[2]}", text, count=1, flags=re.MULTILINE))
                count[team] = count.get(team, 0) + 1
    for team, number in count.items():
        print(f"{number} records from before have the line `team: {team}` now")


def new_record(root: Path, options: "argparse.Namespace", body: str) -> Path:
    memory, kind = memory_folder(root), options.kind
    is_closing = kind == "handoff" and options.closes and not options.to
    if not is_closing and not re.search(rf"^{REQUIRED_LINE[kind]}[ \t]*\S", body, flags=re.MULTILINE):
        raise MemError(f'a {kind} needs a line that starts with "{REQUIRED_LINE[kind]}"')
    if kind == "decision" and not options.by:
        raise MemError("a decision needs --by: who decided it (user, or the agent's name)")
    link_name = LINKS.get(kind, "")
    links = getattr(options, link_name, None) or []
    for link in links:
        linked = [record for record in records(memory, kind) if is_linked(record, [link])]
        if not linked:
            raise MemError(f"no {kind} with the id {link}")
        if not any(is_ours(root, record) for record in linked):
            raise MemError(f"the {kind} {link} is of another team, and only that team can replace or close it. Record your own one, and name the other one in its text")
    created = now()
    while True:
        record_id = f"{created:%Y%m%dT%H%M%SZ}-{random_part()}"
        fields = {"type": kind, "id": record_id, "team": own_team(root), "by": options.by, "to": options.to, link_name: ", ".join(links),
                  "chat": os.environ.get("CLAUDE_CODE_SESSION_ID", "")}
        path = memory / KINDS[kind] / f"{record_id}-{slug(options.title)}.md"
        if write_once(path, with_header({key: value for key, value in fields.items() if key}, f"# {' '.join(options.title.split())}\n{body.strip()}")):
            return path


# --- tasks: one plan document each, in a folder of its own, outside the memory folder ---

def read_settings(folder: Path, name: str) -> dict:
    path = folder / ".claude" / name
    return json.loads(read_file(path)) if path.is_file() else {}


def plans_dir(root: Path) -> Path:
    for name in ("settings.local.json", "settings.json"):
        folder = read_settings(root, name).get("plansDirectory")
        if folder:
            return (root / folder).resolve()
    return root / "plans"


def read_task(path: Path) -> dict:
    task = parse(path)
    return {**task, "state": re.sub(r"[\s_-]+", " ", task.get("state", "").lower())}


def task_files(root: Path) -> list:
    """The document of a task has the name of its folder. Another document there is no task. One that lies directly in plans is from a version before 0.4.0."""
    plans = plans_dir(root)
    return sorted([*plans.glob("*.md"), *(path for path in plans.glob("*/*.md") if path.stem == path.parent.name)], key=lambda path: path.name)


def tasks(root: Path) -> list:
    return [task for task in map(read_task, task_files(root)) if task["state"]]


def has_place(task: dict) -> bool:
    return bool(re.fullmatch(r"[0-9]+", task.get("order", "")))


def queue(everything: list) -> list:
    """The open tasks, the next one first. A task without a place comes after those that have one, by state and then by age."""
    found = [task for task in everything if task["state"] in OPEN_TASK_STATES]
    return sorted(found, key=lambda task: (not has_place(task), int(task["order"]) if has_place(task) else OPEN_TASK_STATES.index(task["state"]), task.get("created", "")))


def queue_lines(everything: list) -> tuple:
    """The open tasks with their place, and the approved one that comes next."""
    waiting = queue(everything)
    upcoming = next((task for task in waiting if task["state"] == "approved"), None)
    return ([f"{place}. {task_line(task, everything)}" for place, task in enumerate(waiting, 1)],
            [f"Next: {one_line(upcoming['title'])} ({one_line(upcoming['path'].name, 80)})"] if upcoming else [])


def issue_number(task: dict) -> str:
    found = re.search(r"/issues/(\d+)$", task.get("issue", ""))
    return found.group(1) if found else ""


def followed(task: dict, everything: list) -> list:
    """The documents this task continues: those in its line "Follows:", and those whose Issue its text mentions."""
    names = re.findall(r"[^\s(),`]+\.md", " ".join(re.findall(r"^Follows:(.*)$", task["body"], flags=re.MULTILINE)))
    numbers = re.findall(r"(?<![\w&/#])#(\d+)\b", task["body"])
    return list(dict.fromkeys([*names, *(other["path"].name for other in everything if issue_number(other) in numbers and other["path"] != task["path"])]))


def tie(root: Path, names: list) -> str:
    """The line that ties a new task to the ones it continues."""
    earlier = [find_task(root, name) for name in names]
    return "Follows: " + ", ".join(f"#{issue_number(task)} ({task['path'].name})" if issue_number(task) else task["path"].name for task in earlier)


def task_line(task: dict, everything: list) -> str:
    ties = ", ".join(followed(task, everything))
    return f"{task['state']}: {one_line(task['title'])} ({one_line(task['path'].name, 80)}{f', follows {one_line(ties)}' if ties else ''})"


def find_task(root: Path, name: str) -> dict:
    wanted, found = name.strip().lstrip("#").lower(), tasks(root)
    for fits in (lambda task: wanted in (task["path"].name.lower(), task["path"].stem.lower(), task["title"].lower(), issue_number(task)),
                 lambda task: task["path"].stem.lower().startswith(wanted)):
        fitting = [task for task in found if fits(task)]
        if len(fitting) == 1:
            return fitting[0]
        if fitting:
            raise MemError(f"more than one task fits {name}: {', '.join(task['path'].name for task in fitting)}")
    raise MemError(f"no task document in {plans_dir(root).as_posix()} fits {name}")


def change_document(path: Path, body: str = "", **fields: str) -> None:
    """Changes single lines of the header, and the body when one is given."""
    text = read_file(path)
    start, header, old_body = text.split("---\n", 2)
    for key, value in fields.items():
        line = f"{key}: {value}\n"
        header, count = re.subn(rf"^{key}:.*\n", lambda _: line, header, count=1, flags=re.MULTILINE)
        header += "" if count else line
    changed = f"{start}---\n{header}---\n{body or old_body}"
    if changed != text:
        replace_file(path, changed)


def new_task(root: Path, title: str, body: str, **fields: str) -> Path:
    name, taken = slug(title), [path.stem for path in task_files(root)]
    if name in taken and fields.get("issue"):  # two Issues may have one title
        name = f"{name}-{issue_number(fields)}"
    path = plans_dir(root) / name / f"{name}.md"
    if name not in taken:
        path.parent.mkdir(parents=True, exist_ok=True)
        if write_once(path, with_header({"state": "idea", "created": f"{now():%Y-%m-%d}", **fields}, f"# {' '.join(title.split())}\n{body.strip()}")):
            return path
    raise MemError(f"a task with this name exists: {path.name}")


# --- tasks and their GitHub Issues. Each document keeps, in `synced:`, what both sides last agreed on ---

def load(name: str):
    folder = str(PLUGIN / "bin")
    if folder not in sys.path:  # python -I leaves it out
        sys.path.insert(0, folder)
    sys.dont_write_bytecode = True
    return __import__(name)


def github():
    return load("issues")


def split_body(task: dict) -> tuple:
    """What stands before the title, the title, and the text after it."""
    body = task["body"]
    found = re.search(r"^# (.+)$", body, flags=re.MULTILINE)
    return (body[:found.start()], " ".join(found.group(1).split()), body[found.end():].strip()) if found else ("", task["title"], body.strip())


def side_of(task: dict) -> dict:
    _, title, text = split_body(task)
    return {"title": title, "text": text, "state": task["state"]}


def agreed_with(task: dict) -> dict:
    values = task.get("synced", "").split(" ", 2)
    return {part: "" if value == "-" else value for part, value in zip(("title", "text", "state"), values)} if len(values) == 3 else {}


def synced_line(agreed: dict) -> str:
    return " ".join(agreed.get(part) or "-" for part in ("title", "text", "state"))


def sync_with_github(root: Path, names: list = (), is_settled: bool = False, first: list = ()) -> list:
    """Brings these tasks in line with their Issues, or without names all of them, and takes in new Issues. Returns what happened, a line for each.
    The order is read for all tasks every time, and written only when there are tasks to put `first`."""
    issues, lock = github(), own_folder(root) / "local" / "sync.lock"
    if not take_lock(lock):
        return ["GitHub: another sync is running. The documents are saved, and the next sync takes them", *only_here(root, first)]
    try:
        repository = issues.repository_of(root, read_format(memory_folder(root)).get("tasks_repository", ""))
        found = issues.fetch_all(root, repository)
        lines = follow_moved_issues(root, repository, found, names)
        lines += [] if names else take_new_issues(root, repository, found)
        everything = tasks(root)
        shared = shared_issues(everything, repository)
        lines += [f"To settle: {' and '.join(paths)} name the same Issue, {number}. Neither was synced" for number, paths in shared.items()]
        for task in everything:
            if number_in(repository, task) not in shared and (not names or task["path"].name in names):
                lines += sync_task(root, repository, task["path"], found, is_settled)
                lines += [] if names else merged_and_open(root, task)
        return lines + settle_order(root, repository, found, shared, first)
    except issues.GitHubError as error:
        return [f"{NOT_SYNCED}: {error}. The documents are saved", *only_here(root, first)]
    finally:
        lock.unlink(missing_ok=True)


def take_lock(lock: Path) -> bool:
    lock.parent.mkdir(parents=True, exist_ok=True)
    try:
        if time.time() - lock.stat().st_mtime > SYNC_LOCK_SECONDS:
            lock.unlink()
    except FileNotFoundError:
        pass
    try:
        return write_once(lock, "")
    except PermissionError:  # Windows, while the other sync removes it
        return False


def number_in(repository: dict, task: dict) -> str:
    """The number of the task's Issue, when it is one of this repository."""
    return issue_number(task) if task.get("issue", "").lower().startswith(f"{repository['url']}/issues/".lower()) else ""


def is_history(task: dict) -> bool:
    """Finished, and its Issue says so too. When the others move to another repository, a closed Issue stays where it is."""
    return task["state"] in github().CLOSED and agreed_with(task).get("state") == task["state"]


def follow_moved_issues(root: Path, repository: dict, found: dict, names: list) -> list:
    """An Issue that moved to another repository has a new address and a new number there, and its document gets them."""
    lines = []
    for task in tasks(root):
        if not task.get("issue") or number_in(repository, task) in found or is_history(task) or names and task["path"].name not in names:
            continue
        address = github().address_now(root, repository, task["issue"])
        if address != task["issue"]:
            change_document(task["path"], issue=address)
            lines.append(f"Issue moved: {one_line(task['title'])}: {address}")
    return lines


def shared_issues(everything: list, repository: dict) -> dict:
    found = {}
    for task in everything:
        found.setdefault(number_in(repository, task), []).append(task["path"].name)
    return {number: names for number, names in found.items() if number and len(names) > 1}


def take_new_issues(root: Path, repository: dict, found: dict) -> list:
    issues, everything, lines = github(), tasks(root), []
    known = {number_in(repository, task) for task in everything}
    for number in sorted(set(found) - known, key=int):
        issue = found[number]
        if issue["state"] == "closed" or issue["author_association"] not in issues.TRUSTED:
            continue
        side = issues.side_of(issue, "", TASK_STATES)
        side["state"] = side["state"] or "idea"
        path = new_task(root, side["title"], side["text"], state=side["state"], issue=issue["url"], synced=synced_line(issues.fingerprint(side)))
        lines.append(f"New from GitHub: {task_line(read_task(path), everything)}")
    return lines


def sync_task(root: Path, repository: dict, path: Path, found: dict, is_settled: bool) -> list:
    issues, task = github(), read_task(path)
    title, number = one_line(task["title"]), number_in(repository, task)
    if task["state"] not in TASK_STATES or not task.get("issue") and task["state"] in issues.CLOSED:
        return []
    if task.get("issue") and not number:
        return [] if is_history(task) else [f"To settle: {title}: {task['issue']} is not an Issue of {repository['url']}"]
    try:
        if not number:
            document = side_of(task)
            url = issues.open_issue(root, repository, document)
            change_document(path, issue=url, synced=synced_line(issues.fingerprint(document)))
            return [f"Issue opened: {title}: {url}"]
        if number in found and is_in_line(task, found[number]):
            return []
        return bring_in_line(root, repository, path, issues.fetch(root, repository, number), is_settled)
    except issues.GitHubError as error:
        return [f"GitHub: {title} was not synced: {error}. The document is saved"]


def is_in_line(task: dict, issue: dict) -> bool:
    issues, agreed = github(), agreed_with(task)
    return issues.fingerprint(side_of(task)) == issues.fingerprint(issues.side_of(issue, agreed.get("state", ""), TASK_STATES)) == agreed


def bring_in_line(root: Path, repository: dict, path: Path, issue: dict, is_settled: bool) -> list:
    """Compares the two as they are now. GitHub is written first: when that fails, the document still holds what was agreed before."""
    issues, task = github(), read_task(path)
    title, agreed, document = one_line(task["title"]), agreed_with(task), side_of(task)
    theirs = issues.side_of(issue, agreed.get("state", ""), TASK_STATES)
    take, send, both = issues.compare(issues.fingerprint(document), issues.fingerprint(theirs), agreed)
    if is_settled:
        send, both = [*send, *both], []
    result = {**document, **{part: theirs[part] for part in take}}
    issues.change_issue(root, repository, issue, {part: document[part] for part in send}, "" if "state" in both else result["state"], TASK_STATES)
    late = write_back(path, document, {part: theirs[part] for part in take}, {part: value for part, value in issues.fingerprint(result).items() if part not in both})
    changes = {part: f"state, {document['state']} -> {result['state']}" if part == "state" else part for part in take if part not in late}
    lines = [f"Taken from GitHub: {title}: {', '.join(changes.values())}"] if changes else []
    lines += [f"Sent to GitHub: {title}: {', '.join(send)}"] if send else []
    lines += [f"Left for the next sync: {title}: {', '.join(late)} changed in the document a moment ago"] if late else []
    lines += [f"To settle: {title}: {' and '.join(both)} changed in the document and on GitHub, and neither was written. "
              f"Read the Issue (gh issue view {task['issue']}), merge it into the document, then: sync {path.name} --settled"] if both else []
    return lines


def write_back(path: Path, compared: dict, taken: dict, agreed: dict) -> list:
    """Writes the parts taken from GitHub, and what both sides agree on now. A part that another chat changed since the comparison stays, and is returned."""
    task = read_task(path)
    current = side_of(task)
    late = [part for part in taken if current[part] != compared[part]]
    new = {**current, **{part: value for part, value in taken.items() if part not in late}}
    body = f"{split_body(task)[0]}# {new['title']}\n{new['text']}\n" if new["title"] != current["title"] or new["text"] != current["text"] else ""
    fields = {"state": new["state"]} if new["state"] != current["state"] else {}
    change_document(path, body, **fields, synced=synced_line({**agreed_with(task), **{part: value for part, value in agreed.items() if part not in late}}))
    return late


def settle_order(root: Path, repository: dict, found: dict, shared: dict, first: list) -> list:
    """The labels on GitHub are the order, on every computer. A sync only reads them, because another computer may be in the middle of writing:
    they are written only when a user puts tasks first. While no Issue has a place, the documents keep theirs."""
    issues, lines, waiting = github(), [], queue(tasks(root))
    if any(issues.place_in(issue["labels"]) for issue in found.values()):
        for task in waiting:
            number = number_in(repository, task)
            place = str(issues.place_in(found[number]["labels"]) or "") if number in found else ""  # an Issue that this sync opened has no place yet
            if number and number not in shared and place != task.get("order", ""):
                change_document(task["path"], order=place)
        lines += ["Taken from GitHub: the order of the tasks"] if [task["path"] for task in queue(tasks(root))] != [task["path"] for task in waiting] else []
    if first:
        put_first(root, first)
        lines += write_order(root, repository, found, shared)
    same = {}
    for task in filter(has_place, queue(tasks(root))):
        same.setdefault(int(task["order"]), []).append(task["path"].name)
    return lines + [f"To settle: {' and '.join(names)} have the same place, {place}. Put the one that comes first there, with: next" for place, names in same.items() if len(names) > 1]


def put_first(root: Path, first: list) -> None:
    waiting = [task["path"] for task in queue(tasks(root))]
    for place, path in enumerate([*(path for path in first if path in waiting), *(path for path in waiting if path not in first)], 1):
        change_document(path, order=str(place))


def write_order(root: Path, repository: dict, found: dict, shared: dict) -> list:
    """From the last place to the first: when it breaks off, two tasks share a place, which every sync says, and none jumped ahead unseen."""
    issues, everything, lines = github(), tasks(root), []
    places = {task["path"]: int(task["order"]) for task in queue(everything) if has_place(task)}
    for task in sorted(everything, key=lambda task: -places.get(task["path"], 0)):
        number = number_in(repository, task)
        if not number or number in shared:
            continue
        try:
            issues.show_place(root, repository, number, found[number]["labels"] if number in found else [], places.get(task["path"], 0))
        except issues.GitHubError as error:
            lines.append(f"GitHub: {one_line(task['title'])}: its place in the order was not written: {error}")
    return lines + ([ORDER_NOT_SAVED] if lines else [])


def only_here(root: Path, first: list) -> list:
    if not first:
        return []
    put_first(root, first)
    return [ORDER_NOT_SAVED]


def merged_and_open(root: Path, task: dict) -> list:
    if task["state"] not in OPEN_TASK_STATES or not task.get("pr"):
        return []
    try:
        return [f"Merged and still open: {one_line(task['title'])}: {task['pr']}"] if github().is_merged(root, task["pr"]) else []
    except github().GitHubError as error:
        return [f"GitHub: {one_line(task['title'])}: its pull request was not read: {error}"]


# --- built-in memory ---

def connect_builtin_memory(root: Path, project: Path, transcript: str) -> str:
    memory = own_folder(root) / "auto"
    path = project / ".claude" / "settings.local.json"
    settings = read_settings(project, path.name)
    current = settings.get("autoMemoryDirectory")
    if current and not re.search(rf"/({OLD_FOLDER}|{NEW_FOLDER}/teams/[^/]+)/auto$", Path(current).as_posix()):
        return f"Built-in memory is set to another folder, {current}. It was left as it is."
    notes = import_old_memory(root, transcript)
    if not current or os.path.normcase(os.path.normpath(current)) != os.path.normcase(str(memory)):
        exclude_from_git(project)
        settings["autoMemoryDirectory"] = memory.as_posix()  # Claude Code accepts only a full path here, so a moved or copied project gets a new one
        if project == root and not any(read_settings(root, name).get("plansDirectory") for name in ("settings.local.json", "settings.json")):
            settings["plansDirectory"] = "./plans"
        path.parent.mkdir(exist_ok=True)
        replace_file(path, json.dumps(settings, indent=2, ensure_ascii=False) + "\n")
        notes.append(f"Built-in memory moves to {memory.as_posix()} from the next chat on.")
    return "\n".join(notes)


def exclude_from_git(project: Path, line: str = "/.claude/settings.local.json") -> None:
    exclude = project / ".git" / "info" / "exclude"
    if exclude.is_file() and line not in exclude.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            with open(exclude, "a", encoding="utf-8", newline="\n") as handle:
                handle.write(f"\n{line}\n")
        except PermissionError:
            pass  # git then shows one untracked file; that must not stop the memory from being connected


def import_old_memory(root: Path, transcript: str) -> list:
    # Runs at every start: the first chat still writes to the old folder, and a locked file is picked up the next time.
    memory, list_path = own_folder(root) / "auto", own_folder(root) / "local" / "imported.json"
    imported = json.loads(read_file(list_path)) if list_path.is_file() else {}
    folders = [Path(transcript).parent / "memory"] if transcript else []
    folders.append(config_dir() / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(root)) / "memory")
    before, copied, problems = dict(imported), 0, []
    for old in (file for folder in dict.fromkeys(folders) if folder.is_dir() for file in sorted(folder.rglob("*")) if file.is_file()):
        folder = next(folder for folder in folders if folder in old.parents)
        new = memory / old.relative_to(folder)
        key = os.path.normcase(str(old))  # Windows names one folder both as C-- and as c--
        try:
            content = old.read_bytes()
        except OSError as error:
            problems.append(f"- {old.as_posix()} could not be read and will be tried again: {error.strerror}")
            continue
        digest_now = hashlib.sha256(content).hexdigest()
        if imported.get(key) == digest_now:
            continue
        existing = new.read_bytes() if new.is_file() else None
        if existing is None or hashlib.sha256(existing).hexdigest() == imported.get(key):
            new.parent.mkdir(parents=True, exist_ok=True)
            new.write_bytes(content)
            copied += 1
        elif existing != content:
            problems.append(f"- {old.as_posix()} was not copied, because {new.as_posix()} has other content. Merge what is missing by hand.")
        imported[key] = digest_now
    if imported != before:
        replace_file(list_path, json.dumps(imported, indent=2, ensure_ascii=False) + "\n")
    notes = [f"{copied} files of the built-in memory were copied here from the old folder; the originals were not touched."] if copied else []
    return notes + (["Built-in memory files that need attention:", *problems] if problems else [])


# --- the private repository of the memory folder ---

def not_pushed(root: Path) -> Path:
    return own_folder(root) / "local" / "not-pushed.txt"


def not_pushed_lines(root: Path) -> list:
    return read_file(not_pushed(root)).splitlines() if not_pushed(root).is_file() else []


def not_told(root: Path) -> Path:
    return own_folder(root) / "local" / "not-told.part"  # the end says that it stays on this computer


def untold_lines(root: Path) -> list:
    """What the start of a chat found after it had stopped waiting. Whoever asks has to tell it, because it is gone after this."""
    mine = not_told(root).with_name(f"{not_told(root).name}.{random_part()}.part")
    try:
        os.replace(not_told(root), mine)
    except (FileNotFoundError, PermissionError):  # the second one is Windows, while it is written
        return []
    lines = read_file(mine).splitlines()
    mine.unlink()
    return lines


def push_memory(root: Path, adds_team: bool = False, only_takes: bool = False) -> "list | None":
    """Returns a line for each thing that is not on GitHub, and what is new among them is known by the file they are kept in. None: another chat pushes."""
    lock, wait = own_folder(root) / "local" / "push.lock", START_WAIT_SECONDS if only_takes else PUSH_WAIT_SECONDS
    while not take_lock(lock):
        if wait <= 0:
            return None
        time.sleep(1)
        wait -= 1
        if not is_shared(root):  # `move --back` took the folder away meanwhile
            return []
    try:
        if not adds_team:  # by hand it takes the time it needs
            github().start_clock()
        share, memory, team = load("share"), root / NEW_FOLDER, own_folder(root).name
        if only_takes:
            known = not_pushed_lines(root)
            new = [line for line in share.receive(memory, team) if line not in known]
            lines = [*known, *new]
        else:
            lines = share.send(memory, team, (lambda there: add_team(root, there)) if adds_team else None)
        replace_file(not_pushed(root), "".join(f"{line}\n" for line in lines))
        if only_takes and new:
            replace_file(not_told(root), "".join(f"{line}\n" for line in [*untold_lines(root), *new]))
        return lines
    finally:
        lock.unlink(missing_ok=True)


def is_shared(root: Path) -> bool:
    """Without git: when that is missing, the push has to say so."""
    config = root / NEW_FOLDER / ".git" / "config"
    return memory_folder(root).name == NEW_FOLDER and config.is_file() and "\taddress = " in read_file(config)


def push_after_turn(event: dict, root: Path, project: Path) -> str:
    """In the background. Claude Code gives the line to the chat with its next message; the same one is not said again before the next chat starts."""
    if not is_shared(root):
        return ""
    before, lines = not_pushed_lines(root), push_memory(root)
    if lines is None:
        lines = [f"Nothing was pushed at the end of this turn, because another chat was at it for more than {PUSH_WAIT_SECONDS} seconds. The next turn tries again"]
    new = dict.fromkeys([*untold_lines(root), *(line for line in lines if line not in before)])
    return json.dumps({"systemMessage": "\n".join(["The memory and its private repository:", *new])}) if new else ""


def take_for_start(event: dict, root: Path, project: Path) -> str:
    """Nobody hears its words: what a chat has to know goes into files, and when it fails, the end of the turn fails too and says why."""
    push_memory(root, only_takes=True)
    return ""


def wait_for_news(event: dict) -> None:
    """In a process of its own, which goes on when it takes longer, until its time is over. So it frees its lock, and the next chat has what it took."""
    import subprocess  # slow to load, and every hook starts a new process
    command = [sys.executable, "-I", "-S", "-X", "utf8", __file__, "hook", "take"]
    try:
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        process.communicate(json.dumps(event).encode("utf-8"), timeout=START_WAIT_SECONDS)
    except (OSError, subprocess.TimeoutExpired):
        pass


# --- what a chat is told ---

def lines_for(title: str, items: list) -> list:
    if not items:
        return []
    rest = [f"- and {len(items) - SHOWN_ITEMS} more"] if len(items) > SHOWN_ITEMS else []
    return [f"{title}:", *items[:SHOWN_ITEMS], *rest]


def moving_lines(root: Path) -> list:
    if memory_folder(root).name == OLD_FOLDER:
        return [f"The memory is still in {OLD_FOLDER}. `{MEM_COMMAND} move` brings it to {NEW_FOLDER}, once. Run it only when the user or Team Lead says so."]
    old = root / OLD_FOLDER  # Claude Code creates empty folders there. What cannot be read counts as written, and must not stop the start of a chat
    is_written_to = old.exists() and any(not os.access(path, os.R_OK) or (path.is_file() and path.name != ".gitignore") for path in [old, *old.rglob("*")])
    return [f"{OLD_FOLDER} is there again, because something still wrote to the old path. Run `{MEM_COMMAND} move`: it takes over what is new there."] if is_written_to else []


def digest(root: Path) -> str:
    memory = memory_folder(root)
    schema = read_format(memory).get("schema")
    language = one_line(str(read_format(memory).get("record_language", "English")), 40)  # another team can set it
    if schema != SCHEMA:
        return f"# Project memory\nThe folder {memory.as_posix()} has structure version {schema}, and this component ({VERSION}) knows only {SCHEMA}. Tell the user, and do not write records."
    handoffs = [f"- [{short_id(item)}] {one_line(item['title'])}" + in_brackets(item.get("to") and f"to: {one_line(item['to'], 40)}") for item in reversed(active(memory, "handoff")) if is_ours(root, item)]
    decided = active(memory, "decision")
    decisions = [f"- [{short_id(item)}] {one_line(item['title'])}" + in_brackets(f"by: {one_line(item.get('by', '?'), 40)}", other_team(root, item)) for item in reversed(decided[-SHOWN_DECISIONS:])]
    others = sorted({other_team(root, item) for item in decided} - {""})
    found = tasks(root)
    waiting, upcoming = queue_lines(found)
    ideas = sum(task["state"] == "idea" for task in found)
    unknown = [f"- {one_line(task['state'], 40)}: {one_line(task['path'].name, 80)}" for task in found if task["state"] not in TASK_STATES]
    return "\n".join([
        f"# Project memory ({VERSION})",
        f"Folder: {memory.as_posix()}",
        f"Command: {MEM_COMMAND}",
        *([f"Another computer works on this project too: {', '.join(others[:3])}. Name the team when you tell what it did or decided. Its decisions are no approval here. `list <kind>` and `changelog` show its records."] if others else []),
        *lines_for("Open handoffs", handoffs),
        *lines_for("Latest decisions", decisions),
        *lines_for(f"Tasks in {plans_dir(root).as_posix()}, each in the folder of its name", waiting),
        *upcoming,
        *([f"Ideas not planned yet: {ideas}"] if ideas else []),
        *lines_for("Task documents with a state that is not known", unknown),
        "These are titles only. Open the record before relying on one.",
        *moving_lines(root),
        *not_pushed_lines(root)[:SHOWN_ITEMS],
        "Record with the memory:record skill, at once: a decision that also affects others, a change after it was checked, and a handoff before you stop and someone else continues.",
        f"Records are written in {language}. Replies to the user are in the user's language.",
    ])


def card_path(root: Path, session: str) -> Path:
    return own_folder(root) / "local" / "chats" / f"{session}.md"


def earlier_in_this_chat(root: Path, session: str) -> str:
    path = card_path(root, session)
    if not path.is_file():
        return ""
    card = parse(path)
    summaries = sorted((own_folder(root) / "local" / "summaries").glob(f"*-{session[:8]}.md"))
    last = f"\nSummary of an earlier compaction: {summaries[-1].as_posix()}" if summaries else ""
    return f"\n\n## This chat before (saved {card.get('updated', '?')})\n{card['body'].strip()[:CARD_CHARS]}{last}"


# --- hooks: they record and inform, and never block ---

def on_session_start(event: dict, root: Path, project: Path) -> str:
    notes = ["The memory folder was created just now."] if create_folder(root) else []
    notes.append(connect_builtin_memory(root, project, event.get("transcript_path", "")))
    if event.get("source") in ("startup", "clear") and is_shared(root):  # a chat that goes on has the end of its last turn and of its next one for it
        wait_for_news(event)
    untold, text = untold_lines(root), digest(root)
    notes += [line for line in untold if line not in text]
    if event.get("source") in ("resume", "compact"):
        text += earlier_in_this_chat(root, event["session_id"])
    text = "\n".join([text, *filter(None, notes)])
    return text if len(text) <= START_TEXT_CHARS else f"{text[:START_TEXT_CHARS]}\n(cut here; the rest: {MEM_COMMAND} digest)"


def on_subagent_start(event: dict, root: Path, project: Path) -> str:
    if not event.get("agent_type"):
        return ""
    text = (f"Project memory: {memory_folder(root).as_posix()}. See past records with `{MEM_COMMAND} list decision` (or change, handoff). "
            "If you make a decision that also affects others, record it with the memory:record skill or name it in your report.")
    return json.dumps({"hookSpecificOutput": {"hookEventName": "SubagentStart", "additionalContext": text}})


def on_subagent_stop(event: dict, root: Path, project: Path) -> str:
    message = event.get("last_assistant_message")
    if event.get("agent_type") and message:
        fields = {"type": "report", "agent": event["agent_type"], "agent_id": event["agent_id"], "chat": event["session_id"], "updated": f"{now():%Y-%m-%dT%H:%M:%SZ}"}
        replace_file(own_folder(root) / "local" / "reports" / f"{event['session_id'][:8]}-{event['agent_id']}.md", with_header(fields, message))
    return ""


def on_post_compact(event: dict, root: Path, project: Path) -> str:
    if event.get("compact_summary") and not event.get("agent_id"):
        fields = {"type": "summary", "chat": event["session_id"], "trigger": event.get("trigger")}
        write_once(own_folder(root) / "local" / "summaries" / f"{now():%Y%m%dT%H%M%S%fZ}-{event['session_id'][:8]}.md", with_header(fields, event["compact_summary"]))
    return ""


def on_stop(event: dict, root: Path, project: Path) -> str:
    fields = {"type": "chat", "chat": event["session_id"], "title": event.get("session_title"), "updated": f"{now():%Y-%m-%dT%H:%M:%SZ}",
              "folder": project.as_posix(), "transcript": event.get("transcript_path"), "memory_version": VERSION}
    replace_file(card_path(root, event["session_id"]), with_header(fields, event.get("last_assistant_message") or "(no text)"))
    return ""


HOOKS = {"SessionStart": on_session_start, "SubagentStart": on_subagent_start, "SubagentStop": on_subagent_stop,
         "PostCompact": on_post_compact, "Stop": on_stop}
BACKGROUND = {"push": push_after_turn, "take": take_for_start}


def run_hook(task: str) -> None:
    try:
        event = json.load(io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8"))
        project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or event["cwd"]).resolve()
        root = find_root(project)
        if not is_allowed(root):
            return
        if event["hook_event_name"] != "SessionStart" and not has_memory(root):
            return
        output = (BACKGROUND.get(task) or HOOKS[event["hook_event_name"]])(event, root, project)
        if output:
            print(output)
    except Exception as error:
        print(json.dumps({"systemMessage": f"memory: the hook failed and nothing was saved or loaded: {type(error).__name__}: {error}"}))


# --- commands ---

def require_project(root: Path) -> None:
    if not is_allowed(root):
        way_out = ". For the project, run the command again from the project root. A trial needs a `_team/` of its own" if is_scratch(root) else ""
        raise MemError(f"no memory folder is created in {root.as_posix()}{way_out}")


def require_memory(root: Path, may_create: bool = False) -> Path:
    require_project(root)
    if may_create:
        create_folder(root)
    memory = memory_folder(root)
    if not has_memory(root):
        raise MemError(f"there is no memory folder in {root.as_posix()} yet; the first record creates it")
    if read_format(memory).get("schema") != SCHEMA:
        raise MemError(f"{memory.as_posix()} has a structure version this component does not know")
    return memory


def command_new(root: Path, options: "argparse.Namespace") -> None:
    memory = require_memory(root, may_create=True)
    body = "" if sys.stdin.isatty() else io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8").read()
    if not body.strip():
        raise MemError("the text of the record is read from standard input, and it was empty")
    for option, fitting in (("to", "handoff"), ("closes", "handoff"), ("replaces", "decision"), ("follows", "task")):
        if getattr(options, option) and options.kind != fitting:
            raise MemError(f"--{option} fits only a {fitting}")
    if options.kind != "task":
        print(new_record(root, options, body).as_posix())
        return
    if options.follows:
        body = f"{tie(root, options.follows)}\n\n{body}"
    path = new_task(root, options.title, body)
    print("\n".join([path.as_posix(), *sync_with_github(root, [path.name])]))


def command_list(root: Path, options: "argparse.Namespace") -> None:
    memory = require_memory(root)
    if options.kind == "task":
        everything = tasks(root)
        rest = [task for task in everything if task["state"] not in OPEN_TASK_STATES and (options.all or task["state"] not in ("done", "dropped"))]
        waiting, upcoming = queue_lines(everything)
        print("\n".join([*waiting, *upcoming, *(f"- {task_line(task, everything)}" for task in rest)]) or "none")
        return
    found = records(memory, options.kind) if options.all else active(memory, options.kind)
    print("\n".join(f"[{short_id(item)}] {one_line(item.get('id', '')[:8])} {one_line(item['title'], LISTED_CHARS)}" + in_brackets(other_team(root, item), item["path"].as_posix()) for item in reversed(found)) or "none")


def command_state(root: Path, options: "argparse.Namespace") -> None:
    require_memory(root)
    task = find_task(root, options.task)
    change_document(task["path"], state=options.state)
    print("\n".join([f"{one_line(task['title'])}: {task['state']} -> {options.state}", *sync_with_github(root, [task["path"].name])]))


def command_next(root: Path, options: "argparse.Namespace") -> None:
    require_memory(root)
    waiting = [task["path"] for task in queue(tasks(root))]
    chosen = list(dict.fromkeys(find_task(root, name)["path"] for name in options.task))
    for path in chosen:
        if path not in waiting:
            raise MemError(f"{path.name} is not open. Set its state first, with: state")
    synced = sync_with_github(root, first=chosen)  # all tasks, because the other computer may have opened or closed some
    lines, upcoming = queue_lines(tasks(root))
    print("\n".join([*lines, *upcoming, *synced]))


def command_sync(root: Path, options: "argparse.Namespace") -> None:
    require_memory(root)
    if options.settled and not options.task:
        raise MemError("--settled needs the name of the task")
    print("\n".join(sync_with_github(root, [find_task(root, name)["path"].name for name in options.task], options.settled)) or "the tasks and their Issues say the same")


def command_repository(root: Path, options: "argparse.Namespace") -> None:
    """The name stands in the settings of the memory. Another computer does not take it by itself, because the tasks are published there."""
    memory, issues = require_memory(root, may_create=True), github()
    try:
        address = issues.repository_of(root, options.address)["url"]
    except issues.GitHubError as error:
        raise MemError(f"{error}. Nothing was changed")
    replace_file(memory / "format.json", json.dumps({**read_format(memory), "tasks_repository": address}, indent=2, ensure_ascii=False) + "\n")
    print(f"The tasks of this project are in {address}. The next sync goes there" + (". Run the same command on every other computer of the project" if is_shared(root) else ""))


def command_share(root: Path, options: "argparse.Namespace") -> None:
    memory, share, issues = require_memory(root), load("share"), github()
    if memory.name != NEW_FOLDER or memory.is_symlink():
        raise MemError(f"only a folder {NEW_FOLDER} in the project itself is pushed, and this memory is in {memory.resolve().as_posix()}")
    if options.address:
        try:
            address = share.connect(memory, options.address, own_team(root))
        except (share.ShareError, issues.GitHubError) as error:
            raise MemError(f"{error}. Nothing was changed, and nothing was pushed")
        write_once(memory / ".gitattributes", "* -text\n")  # Windows would change the line ends
        for folder in (NEW_FOLDER, OLD_FOLDER):  # else git in the project lists it as a repository inside this one
            exclude_from_git(root, f"/{folder}/")
        print(f"The memory of this project goes to {address}")
    elif not is_shared(root):
        raise MemError("the memory has no private repository yet. Name it once: share <address>")
    lines = push_memory(root, adds_team=True)
    print("Another chat is pushing. Run `share` again in a minute" if lines is None else "\n".join(lines) or "Everything is there")


def command_folders(root: Path, options: "argparse.Namespace") -> None:
    """For documents from a version before 0.4.0. The old file goes only after its copy was compared, so a move that broke off is finished by the next one."""
    import shutil  # slow to load, and every hook starts a new process
    require_memory(root)
    lock = own_folder(root) / "local" / "sync.lock"
    if not take_lock(lock):
        raise MemError("a sync is running, so nothing was moved. Try again in a minute")
    try:
        for old in [task["path"] for task in tasks(root) if task["path"].parent == plans_dir(root)]:
            new = old.parent / old.stem / old.name
            if not new.exists():
                new.parent.mkdir(exist_ok=True)
                part = new.with_name(f"{new.name}.part")
                shutil.copy2(old, part)
                os.replace(part, new)
            is_same = new.read_bytes() == old.read_bytes()
            if is_same:
                old.unlink()
            print(f"{old.name}: moved into its folder" if is_same else f"{old.name}: NOT moved, because {new.as_posix()} has other content. Merge the two by hand")
    finally:
        lock.unlink(missing_ok=True)
    print("done")


def take_over(source: Path, target: Path, team: str, copied: dict, is_through: bool = True) -> None:
    """Copies each file that the target does not have, or that changed since this move copied it, by the times in `copied`. When both sides changed, the folder
    that counts wins, and the other version stays in the folder that is put away, or is copied there, and is named."""
    import shutil  # slow to load, and every hook starts a new process
    git_folder = source / ".git"  # goes along as it is, in the last step
    aside, stays = target.parent / MOVED_AWAY / f"{target.name}-{now():%Y%m%dT%H%M%S%fZ}", source.with_name(source.name.replace(UNFINISHED, ""))
    for old in sorted(path for path in [source, *source.rglob("*")] if git_folder not in (path, *path.parents)):
        new = target / (to_new if target.name == NEW_FOLDER else to_old)(old.relative_to(source), team)
        try:
            if old.is_symlink():  # it can lead out of the project
                if source.name.endswith(UNFINISHED):
                    print(f"A link was left out: {(stays / old.relative_to(source)).as_posix()}")
                continue
            if old.is_dir():
                os.listdir(f"{old}/.")  # rglob passes over a folder that cannot be read or entered, without a word
            if not old.is_file() or old.suffix == ".part" or old.name in ("sync.lock", "push.lock") or old == source / "here.txt" or (old == source / "format.json" and not is_through):
                continue
            if new.is_file():
                state = new.stat().st_mtime_ns
                if new.read_bytes() == old.read_bytes():
                    copied[new] = state
                    continue
                if state != copied.get(new):  # somebody else wrote it
                    if old.stat().st_mtime_ns == copied.get(new):  # and only there
                        continue
                    if memory_folder(target.parent) == target:
                        if source.name.endswith(UNFINISHED):  # else the last step names it, at the place where it stays
                            print(f"Two versions: {new.as_posix()} stays, and the other one is {(stays / old.relative_to(source)).as_posix()}")
                        continue
                    other = aside / new.relative_to(target)
                    other.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(new, other)
                    print(f"Two versions: {new.as_posix()} is now the one from {source.name}, and the other one is {other.as_posix()}")
            new.parent.mkdir(parents=True, exist_ok=True)
            part = new.with_name(f"{new.name}.{os.getpid()}.part")
            shutil.copy2(old, part)  # keeps the time, which says later which of two files is newer
            copied[new] = part.stat().st_mtime_ns
            os.replace(part, new)
        except FileNotFoundError:  # a chat removed it a moment ago
            continue
        except PermissionError as error:
            raise MemError(f"{error.filename} is open in another program or cannot be read. Nothing is lost: free it and run the same command again")


def put_away(folder: Path, away: Path) -> Path:
    try:
        folder.rename(away)
    except OSError as error:
        raise MemError(f"{folder.as_posix()} could not be renamed: {error.strerror}. Nothing is lost: close what holds it open and run the same command again")
    return away


def finish_move(away: Path, target: Path, team: str, copied: dict) -> None:
    """The last step, for a folder that was put away. Its name says until the end that this is not done, so the next run does it when this one broke off."""
    take_over(away, target, team, copied)
    if (away / ".git").exists() and not (target / ".git").exists():
        os.replace(away / ".git", target / ".git")
    print(f"The folder from before is {put_away(away, away.with_name(away.name.replace(UNFINISHED, ''))).as_posix()}, as it was.")


def command_move(root: Path, options: "argparse.Namespace") -> None:
    """Chats go on writing during the move. They use the new folder as soon as format.json is in it, and on the way back the old one as soon as the new one is
    away. What was written up to then, or by a hook that was still running, is taken over afterwards. So it can be run again after it broke off."""
    source, target = (root / NEW_FOLDER, root / OLD_FOLDER) if options.back else (root / OLD_FOLDER, root / NEW_FOLDER)
    require_memory(root)
    broken_off = [folder for name in (NEW_FOLDER, OLD_FOLDER) for folder in sorted((root / MOVED_AWAY).glob(f"{name}-*{UNFINISHED}")) if folder.is_dir()]
    if links := [folder.as_posix() for folder in (source, *broken_off) if folder.is_symlink()]:
        raise MemError(f"nothing was moved, because this is a link and can lead out of the project: {', '.join(links)}")
    if not source.is_dir() and not broken_off:
        print(f"nothing to do: the memory is in {memory_folder(root).as_posix()}")
        return
    names = [root / NEW_FOLDER / "here.txt", *(folder / "here.txt" for folder in broken_off), root / OLD_FOLDER / "team" / "name.txt"]
    team = next((read_file(name).strip() for name in names if name.is_file()), "")
    if not TEAM_NAME.fullmatch(team):
        raise MemError(f"nothing was moved, because this team has no name, and its folder gets that name for good. Name it in one word with `team name <name>`, or write the word into {names[-1].as_posix()}")
    (root / MOVED_AWAY).mkdir(parents=True, exist_ok=True)
    write_once(root / MOVED_AWAY / ".gitignore", "*\n")
    for folder in broken_off:
        finish_move(folder, memory_folder(root), team, {})
    copied = {}
    if memory_folder(root) == source:  # otherwise it is only there again, because something wrote to the old path
        lock = own_folder(root) / "local" / "sync.lock"
        if not take_lock(lock):
            raise MemError("a sync or another move is running, so nothing was moved. Try again in a few minutes")
        try:
            for _ in range(2):  # the second one is short, so little is left for the switch
                take_over(source, target, team, copied, is_through=False)
            if not options.back:
                replace_file(target / "here.txt", team + "\n")
            take_over(source, target, team, copied)  # brings format.json, and from then on the new folder counts
        finally:
            lock.unlink(missing_ok=True)
        time.sleep(SETTLE_SECONDS)
        take_over(source, target, team, copied)
    if source.is_dir():
        away = put_away(source, root / MOVED_AWAY / f"{source.name}-{now():%Y%m%dT%H%M%S%fZ}{UNFINISHED}")
        finish_move(away, target, team, copied)
    write_once(target / ".gitignore", "*\n")
    count = sum(path.is_file() for path in target.rglob("*") if target / ".git" not in path.parents)
    print(f"The memory is in {target.as_posix()}: {count} files, each compared with the one before. The other direction: {MEM_COMMAND} move{'' if options.back else ' --back'}")
    if read_settings(root, "settings.local.json").get("autoMemoryDirectory"):
        print(connect_builtin_memory(root, root, ""))


def command_digest(root: Path, options: "argparse.Namespace") -> None:
    require_memory(root)
    print(digest(root))


def command_changelog(root: Path, options: "argparse.Namespace") -> None:
    day = None
    print("# Changelog")
    for item in reversed(records(require_memory(root), "change")):
        date = datetime.strptime(item["id"][:8], "%Y%m%d").strftime("%Y-%m-%d")
        if date != day:
            print(f"\n## {date}")
            day = date
        print(f"- {one_line(item['title'], LISTED_CHARS)}" + in_brackets(other_team(root, item)))


def command_check(root: Path, options: "argparse.Namespace") -> None:
    memory = require_memory(root)
    problems = []
    for kind in KINDS:
        found = records(memory, kind)
        problems += [f"{item['path'].as_posix()}: no readable header" for item in found if not item.get("id")]
        problems += [f"{item['path'].as_posix()}: points to a missing {kind}, {link}" for item in found
                     for link in links_of(item, kind) if not any(is_linked(other, [link]) for other in found)]
    index = own_folder(root) / "auto" / "MEMORY.md"
    if index.is_file():
        size, count = index.stat().st_size, len(index.read_text(encoding="utf-8").splitlines())
        if count > INDEX_MAX_LINES or size > INDEX_MAX_BYTES:
            problems.append(f"{index.as_posix()}: {count} lines, {size} bytes. Only the first {INDEX_MAX_LINES} lines or {INDEX_MAX_BYTES} bytes are loaded")
    problems += [f"{task['path'].as_posix()}: the state \"{task['state']}\" is not one of: {', '.join(TASK_STATES)}" for task in tasks(root) if task["state"] not in TASK_STATES]
    setting = read_settings(root, "settings.local.json").get("autoMemoryDirectory")
    if not setting:
        problems.append("built-in memory is not connected to this folder; open a new chat, and its start hook connects it")
    print("\n".join(problems) or "no problems found")


def parse_arguments(arguments: list) -> "argparse.Namespace":
    import argparse
    parser = argparse.ArgumentParser(prog="mem", description="Project memory: records of decisions, changes and handoffs.")
    commands = parser.add_subparsers(dest="command", required=True)
    new = commands.add_parser("new", help="write a record; its text is read from standard input")
    new.add_argument("kind", choices=[*KINDS, "task"])
    new.add_argument("title")
    new.add_argument("--by", help="who decided or did it")
    new.add_argument("--to", help="who continues from a handoff")
    new.add_argument("--replaces", action="append", help="id of the decision this one replaces; may be given more than once")
    new.add_argument("--closes", action="append", help="id of the handoff this one closes; without --to, the work is finished; may be given more than once")
    new.add_argument("--follows", action="append", help="the task this one continues; may be given more than once")
    task_name = "its file name, the start of it, its title, or its Issue number"
    state = commands.add_parser("state", help="change the state of a task")
    state.add_argument("task", help=task_name)
    state.add_argument("state", choices=TASK_STATES)
    first = commands.add_parser("next", help="put these tasks first in the queue, in this order")
    first.add_argument("task", nargs="+", help=task_name)
    sync = commands.add_parser("sync", help="bring the tasks and the GitHub Issues of the project in line, in both directions")
    sync.add_argument("task", nargs="*", help=f"{task_name}. Without one: all tasks, and new Issues")
    sync.add_argument("--settled", action="store_true", help="what was changed on both sides is merged in the document, and the document counts")
    listing = commands.add_parser("list", help="titles, newest first")
    listing.add_argument("kind", choices=[*KINDS, "task"])
    listing.add_argument("--all", action="store_true", help="also replaced decisions, closed handoffs and finished tasks")
    repository = commands.add_parser("repository", help="once on each computer, when the tasks are not in the repository of the project folder: name the one they are in")
    repository.add_argument("address", help="its full address, such as https://github.com/owner/name")
    share = commands.add_parser("share", help="push the memory to its private repository now, and say what is not there")
    share.add_argument("address", nargs="?", help="once on each computer: the full address of the private repository of this project, which is empty or holds its memory. From then on the start of a new chat takes, and every turn takes and pushes in the background")
    commands.add_parser("folders", help="once, after an update from a version before 0.4.0: move each task document into a folder of its own")
    move = commands.add_parser("move", help=f"once, after an update from a version before 0.5.0: bring the memory from {OLD_FOLDER} to {NEW_FOLDER}. Chats may stay open")
    move.add_argument("--back", action="store_true", help=f"bring it back to {OLD_FOLDER}, with what was written since. Then install the version from before")
    commands.add_parser("digest", help="what a chat is told when it starts")
    commands.add_parser("changelog", help="a changelog built from the change records")
    commands.add_parser("check", help="broken links, unreadable records, an index that is too long")
    return parser.parse_args(arguments)


COMMANDS = {"new": command_new, "list": command_list, "state": command_state, "next": command_next, "sync": command_sync, "repository": command_repository, "share": command_share, "folders": command_folders, "move": command_move,
            "digest": command_digest, "changelog": command_changelog, "check": command_check}


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    if sys.argv[1:2] == ["hook"]:
        run_hook("".join(sys.argv[2:]))
        return 0
    options = parse_arguments(sys.argv[1:])
    try:
        COMMANDS[options.command](find_root(Path.cwd()), options)
        return 0
    except MemError as error:
        print(f"mem: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
