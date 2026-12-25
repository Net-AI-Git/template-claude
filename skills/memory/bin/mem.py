import hashlib
import io
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
VERSION = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]
MEM_COMMAND = f'bash "{(PLUGIN / "bin" / "mem").as_posix()}"'
SCHEMA = 1
FOLDER = "_memory"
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


class MemError(Exception):
    pass


# --- where the memory lives ---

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
    for folder in [start, *start.parents]:
        if folder == Path.home() or folder == Path(folder.anchor):
            break
        if (folder / ".git").exists():
            repository = main_repository(folder)
            found = repository if repository == folder else outermost_repository(repository) or repository
    return found


def find_root(start: Path) -> Path:
    start = start.resolve()
    repository = outermost_repository(start)
    if repository:
        return repository
    for folder in [start, *start.parents]:
        if (folder / FOLDER / "format.json").is_file():
            return folder
    return start


def is_allowed(root: Path) -> bool:
    if (root / FOLDER / "format.json").is_file():
        return True
    import tempfile  # slow to load, and every hook starts a new process
    config, temp = config_dir().resolve(), Path(tempfile.gettempdir()).resolve()
    if root in (Path.home().resolve(), Path(root.anchor)):
        return False
    return not any(root == parent or parent in root.parents for parent in (config, temp))


def config_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def create_folder(memory: Path) -> bool:
    is_new = not (memory / "format.json").exists()
    for name in (*KINDS.values(), "auto", "local/chats", "local/summaries", "local/reports"):
        (memory / name).mkdir(parents=True, exist_ok=True)
    write_once(memory / ".gitignore", "*\n")
    write_once(memory / "format.json", json.dumps({"schema": SCHEMA, "record_language": "English"}, indent=2) + "\n")
    return is_new


def read_format(memory: Path) -> dict:
    return json.loads((memory / "format.json").read_text(encoding="utf-8-sig"))


# --- files ---

def write_once(path: Path, text: str) -> bool:
    try:
        with open(path, "x", encoding="utf-8", newline="\n") as handle:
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
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def with_header(fields: dict, body: str) -> str:
    lines = [f"{key}: {one_line(str(value), 400)}" for key, value in fields.items() if value]
    return "---\n" + "\n".join(lines) + "\n---\n" + body.rstrip() + "\n"


def parse(path: Path) -> dict:
    text = read_file(path, errors="replace")
    parts = text.split("---\n", 2) if text.startswith("---\n") else []
    header, body = (parts[1], parts[2]) if len(parts) == 3 else ("", text)
    fields = {key: value.strip() for key, value in re.findall(r"^([a-z_]+):[ \t]*(.*)$", header, flags=re.MULTILINE)}
    title = re.search(r"^# (.+)$", body, flags=re.MULTILINE)
    return {**fields, "title": title.group(1).strip() if title else path.stem, "body": body, "path": path}


# --- records ---

def records(memory: Path, kind: str) -> list:
    return [parse(path) for path in sorted((memory / KINDS[kind]).glob("*.md"))]


def is_linked(record: dict, links: list) -> bool:
    return any(link == record.get("id") or record.get("id", "").endswith(f"-{link}") for link in links)


def active(memory: Path, kind: str) -> list:
    found = records(memory, kind)
    links = [record[LINKS[kind]] for record in found if record.get(LINKS.get(kind, ""))]
    return [record for record in found if not is_linked(record, links) and not is_closing_note(record)]


def is_closing_note(record: dict) -> bool:
    return bool(record.get("closes")) and not record.get("to")


def short_id(record: dict) -> str:
    return record.get("id", "????").rsplit("-", 1)[-1]


def new_record(memory: Path, options: "argparse.Namespace", body: str) -> Path:
    kind = options.kind
    is_closing = kind == "handoff" and options.closes and not options.to
    if not is_closing and not re.search(rf"^{REQUIRED_LINE[kind]}[ \t]*\S", body, flags=re.MULTILINE):
        raise MemError(f'a {kind} needs a line that starts with "{REQUIRED_LINE[kind]}"')
    if kind == "decision" and not options.by:
        raise MemError("a decision needs --by: who decided it (user, or the agent's name)")
    link_name = LINKS.get(kind, "")
    link = getattr(options, link_name, None) if link_name else None
    if link and not any(is_linked(record, [link]) for record in records(memory, kind)):
        raise MemError(f"no {kind} with the id {link}")
    created = now()
    while True:
        record_id = f"{created:%Y%m%dT%H%M%SZ}-{random_part()}"
        fields = {"type": kind, "id": record_id, "by": options.by, "to": options.to, link_name: link,
                  "chat": os.environ.get("CLAUDE_CODE_SESSION_ID", "")}
        path = memory / KINDS[kind] / f"{record_id}-{slug(options.title)}.md"
        if write_once(path, with_header({key: value for key, value in fields.items() if key}, f"# {' '.join(options.title.split())}\n{body.strip()}")):
            return path


# --- tasks: one plan document each, outside the memory folder ---

def read_settings(folder: Path, name: str) -> dict:
    path = folder / ".claude" / name
    return json.loads(read_file(path)) if path.is_file() else {}


def plans_dir(root: Path) -> Path:
    for name in ("settings.local.json", "settings.json"):
        folder = read_settings(root, name).get("plansDirectory")
        if folder:
            return (root / folder).resolve()
    return root / "plans"


def tasks(root: Path) -> list:
    found = [task for task in (parse(path) for path in sorted(plans_dir(root).glob("*.md"))) if task.get("state")]
    return [{**task, "state": re.sub(r"[\s_-]+", " ", task["state"].lower())} for task in found]


def new_task(root: Path, title: str, body: str) -> Path:
    folder = plans_dir(root)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{slug(title)}.md"
    if not write_once(path, with_header({"state": "idea", "created": f"{now():%Y-%m-%d}"}, f"# {' '.join(title.split())}\n{body.strip()}")):
        raise MemError(f"a task with this name exists: {path.as_posix()}")
    return path


# --- built-in memory ---

def connect_builtin_memory(root: Path, project: Path, transcript: str) -> str:
    memory = root / FOLDER / "auto"
    path = project / ".claude" / "settings.local.json"
    settings = read_settings(project, path.name)
    current = settings.get("autoMemoryDirectory")
    if current and not Path(current).as_posix().endswith(f"/{FOLDER}/auto"):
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


def exclude_from_git(project: Path) -> None:
    exclude = project / ".git" / "info" / "exclude"
    line = "/.claude/settings.local.json"
    if exclude.is_file() and line not in exclude.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            with open(exclude, "a", encoding="utf-8", newline="\n") as handle:
                handle.write(f"\n{line}\n")
        except PermissionError:
            pass  # git then shows one untracked file; that must not stop the memory from being connected


def import_old_memory(root: Path, transcript: str) -> list:
    # Runs at every start: the first chat still writes to the old folder, and a locked file is picked up the next time.
    memory, list_path = root / FOLDER / "auto", root / FOLDER / "local" / "imported.json"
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


# --- what a chat is told ---

def lines_for(title: str, items: list) -> list:
    if not items:
        return []
    rest = [f"- and {len(items) - SHOWN_ITEMS} more"] if len(items) > SHOWN_ITEMS else []
    return [f"{title}:", *items[:SHOWN_ITEMS], *rest]


def digest(root: Path) -> str:
    memory = root / FOLDER
    schema = read_format(memory).get("schema")
    language = read_format(memory).get("record_language", "English")
    if schema != SCHEMA:
        return f"# Project memory\nThe folder {memory.as_posix()} has structure version {schema}, and this component ({VERSION}) knows only {SCHEMA}. Tell the user, and do not write records."
    handoffs = [f"- [{short_id(item)}] {one_line(item['title'])}" + (f" (to: {one_line(item['to'], 40)})" if item.get("to") else "") for item in reversed(active(memory, "handoff"))]
    decisions = [f"- [{short_id(item)}] {one_line(item['title'])} (by: {one_line(item.get('by', '?'), 40)})" for item in reversed(active(memory, "decision")[-SHOWN_DECISIONS:])]
    found = tasks(root)
    open_tasks = [f"- {state}: {one_line(task['title'])} ({one_line(task['path'].name, 80)})" for state in OPEN_TASK_STATES for task in found if task["state"] == state]
    ideas = sum(task["state"] == "idea" for task in found)
    unknown = [f"- {one_line(task['state'], 40)}: {one_line(task['path'].name, 80)}" for task in found if task["state"] not in TASK_STATES]
    return "\n".join([
        f"# Project memory ({VERSION})",
        f"Folder: {memory.as_posix()}",
        f"Command: {MEM_COMMAND}",
        *lines_for("Open handoffs", handoffs),
        *lines_for("Latest decisions", decisions),
        *lines_for(f"Tasks in {plans_dir(root).as_posix()}", open_tasks),
        *([f"Ideas not planned yet: {ideas}"] if ideas else []),
        *lines_for("Task documents with a state that is not known", unknown),
        "These are titles only. Open the record before relying on one.",
        "Record with the memory:record skill, at once: a decision that also affects others, a change after it was checked, and a handoff before you stop and someone else continues.",
        f"Records are written in {language}. Replies to the user are in the user's language.",
    ])


def card_path(memory: Path, session: str) -> Path:
    return memory / "local" / "chats" / f"{session}.md"


def earlier_in_this_chat(memory: Path, session: str) -> str:
    path = card_path(memory, session)
    if not path.is_file():
        return ""
    card = parse(path)
    summaries = sorted((memory / "local" / "summaries").glob(f"*-{session[:8]}.md"))
    last = f"\nSummary of an earlier compaction: {summaries[-1].as_posix()}" if summaries else ""
    return f"\n\n## This chat before (saved {card.get('updated', '?')})\n{card['body'].strip()[:CARD_CHARS]}{last}"


# --- hooks: they record and inform, and never block ---

def on_session_start(event: dict, root: Path, project: Path) -> str:
    memory = root / FOLDER
    notes = ["The memory folder was created just now."] if create_folder(memory) else []
    notes.append(connect_builtin_memory(root, project, event.get("transcript_path", "")))
    text = digest(root)
    if event.get("source") in ("resume", "compact"):
        text += earlier_in_this_chat(memory, event["session_id"])
    text = "\n".join([text, *filter(None, notes)])
    return text if len(text) <= START_TEXT_CHARS else f"{text[:START_TEXT_CHARS]}\n(cut here; the rest: {MEM_COMMAND} digest)"


def on_subagent_start(event: dict, root: Path, project: Path) -> str:
    if not event.get("agent_type"):
        return ""
    text = (f"Project memory: {(root / FOLDER).as_posix()}. See past records with `{MEM_COMMAND} list decision` (or change, handoff). "
            "If you make a decision that also affects others, record it with the memory:record skill or name it in your report.")
    return json.dumps({"hookSpecificOutput": {"hookEventName": "SubagentStart", "additionalContext": text}})


def on_subagent_stop(event: dict, root: Path, project: Path) -> str:
    message = event.get("last_assistant_message")
    if event.get("agent_type") and message:
        fields = {"type": "report", "agent": event["agent_type"], "agent_id": event["agent_id"], "chat": event["session_id"], "updated": f"{now():%Y-%m-%dT%H:%M:%SZ}"}
        replace_file(root / FOLDER / "local" / "reports" / f"{event['session_id'][:8]}-{event['agent_id']}.md", with_header(fields, message))
    return ""


def on_post_compact(event: dict, root: Path, project: Path) -> str:
    if event.get("compact_summary") and not event.get("agent_id"):
        fields = {"type": "summary", "chat": event["session_id"], "trigger": event.get("trigger")}
        write_once(root / FOLDER / "local" / "summaries" / f"{now():%Y%m%dT%H%M%S%fZ}-{event['session_id'][:8]}.md", with_header(fields, event["compact_summary"]))
    return ""


def on_stop(event: dict, root: Path, project: Path) -> str:
    fields = {"type": "chat", "chat": event["session_id"], "title": event.get("session_title"), "updated": f"{now():%Y-%m-%dT%H:%M:%SZ}",
              "folder": project.as_posix(), "transcript": event.get("transcript_path"), "memory_version": VERSION}
    replace_file(card_path(root / FOLDER, event["session_id"]), with_header(fields, event.get("last_assistant_message") or "(no text)"))
    return ""


HOOKS = {"SessionStart": on_session_start, "SubagentStart": on_subagent_start, "SubagentStop": on_subagent_stop,
         "PostCompact": on_post_compact, "Stop": on_stop}


def run_hook() -> None:
    try:
        event = json.load(io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8"))
        project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or event["cwd"]).resolve()
        root = find_root(project)
        if not is_allowed(root):
            return
        if event["hook_event_name"] != "SessionStart" and not (root / FOLDER / "format.json").is_file():
            return
        output = HOOKS[event["hook_event_name"]](event, root, project)
        if output:
            print(output)
    except Exception as error:
        print(json.dumps({"systemMessage": f"memory: the hook failed and nothing was saved or loaded: {type(error).__name__}: {error}"}))


# --- commands ---

def require_memory(root: Path, may_create: bool = False) -> Path:
    if not is_allowed(root):
        raise MemError(f"no memory folder is created in {root.as_posix()}")
    if may_create:
        create_folder(root / FOLDER)
    if not (root / FOLDER / "format.json").is_file():
        raise MemError(f"there is no memory folder in {root.as_posix()} yet; the first record creates it")
    if read_format(root / FOLDER).get("schema") != SCHEMA:
        raise MemError(f"{(root / FOLDER).as_posix()} has a structure version this component does not know")
    return root / FOLDER


def command_new(root: Path, options: "argparse.Namespace") -> None:
    memory = require_memory(root, may_create=True)
    body = "" if sys.stdin.isatty() else io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8").read()
    if not body.strip():
        raise MemError("the text of the record is read from standard input, and it was empty")
    for option, fitting in (("to", "handoff"), ("closes", "handoff"), ("replaces", "decision")):
        if getattr(options, option) and options.kind != fitting:
            raise MemError(f"--{option} fits only a {fitting}")
    path = new_task(root, options.title, body) if options.kind == "task" else new_record(memory, options, body)
    print(path.as_posix())


def command_list(root: Path, options: "argparse.Namespace") -> None:
    memory = require_memory(root)
    if options.kind == "task":
        print("\n".join(f"{task['state']}: {task['title']} ({task['path'].as_posix()})" for task in tasks(root)) or "none")
        return
    found = records(memory, options.kind) if options.all else active(memory, options.kind)
    print("\n".join(f"[{short_id(item)}] {item.get('id', '')[:8]} {item['title']} ({item['path'].as_posix()})" for item in reversed(found)) or "none")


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
        print(f"- {item['title']}")


def command_check(root: Path, options: "argparse.Namespace") -> None:
    memory = require_memory(root)
    problems = []
    for kind in KINDS:
        found = records(memory, kind)
        problems += [f"{item['path'].as_posix()}: no readable header" for item in found if not item.get("id")]
        problems += [f"{item['path'].as_posix()}: points to a missing {kind}, {item[LINKS[kind]]}" for item in found
                     if item.get(LINKS.get(kind, "")) and not any(is_linked(other, [item[LINKS[kind]]]) for other in found)]
    index = memory / "auto" / "MEMORY.md"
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
    new.add_argument("--replaces", help="id of the decision this one replaces")
    new.add_argument("--closes", help="id of the handoff this one closes; without --to, the work is finished")
    listing = commands.add_parser("list", help="titles, newest first")
    listing.add_argument("kind", choices=[*KINDS, "task"])
    listing.add_argument("--all", action="store_true", help="also replaced decisions and closed handoffs")
    commands.add_parser("digest", help="what a chat is told when it starts")
    commands.add_parser("changelog", help="a changelog built from the change records")
    commands.add_parser("check", help="broken links, unreadable records, an index that is too long")
    return parser.parse_args(arguments)


COMMANDS = {"new": command_new, "list": command_list, "digest": command_digest, "changelog": command_changelog, "check": command_check}


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    if sys.argv[1:2] == ["hook"]:
        run_hook()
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
