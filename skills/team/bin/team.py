"""Team component: who each chat is in the team, and what its role may do. Standard library only; runs with python -I -S.

A chat joins with a first line "Team role: <role>". From then on it is known by its session id."""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
VERSION = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]
TEAM_COMMAND = f'bash "{(PLUGIN / "bin" / "team").as_posix()}"'
MEMORY_PLUGIN = PLUGIN.parent / "memory"
MEMORY_SCHEMA = 1
sys.dont_write_bytecode = True  # nothing is left behind in the other component's folder
sys.path.insert(0, str(MEMORY_PLUGIN / "bin"))
try:
    import mem  # noqa: E402
except ImportError:
    print(json.dumps({"systemMessage": f"team: the memory component is missing. It belongs in {MEMORY_PLUGIN.as_posix()}."}))
    sys.exit(0)

LEAD = "Team Lead"
ROLES = [LEAD, "AI Researcher", "Software Architect", "AI Engineer", "AgentOps", "Product Manager", "Project Manager", "QA", "Customer", "Memory and Docs"]
QUESTION_REFUSED = (f"Only {LEAD} asks the user. Send the question to the chat named {LEAD} with SendMessage, go on with what does not depend on "
                    "the answer, and end your turn with one status line that holds no question.")
EDIT_REFUSED = "{lead} manages and does not carry out the work, so this change goes to a worker. {lead} writes files only under {places}."
FIRST_MESSAGE = "Team role: {name}\nSay in one line who you are, and wait for work from Team Lead."
# A new chat must not take these over. CLAUDE_CODE_ENTRYPOINT is passed on: VS Code opens only chats that carry its own mark.
OF_THIS_CHAT = ("CLAUDECODE", "CLAUDE_PID", "CLAUDE_PROJECT_DIR", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_CHILD_SESSION",
                "CLAUDE_CODE_MESSAGING_SOCKET", "CLAUDE_CODE_MESSAGING_TOKEN")
ANSWER_REMINDER = "This came from another chat, not from the user. When the work it asks for is done, send the result to its sender with SendMessage."


# --- members: one file each, written only by that member's own hook ---

def team_folder(root: Path) -> Path:
    return root / mem.FOLDER / "team"


def members(root: Path) -> list:
    return [mem.parse(path) for path in sorted(team_folder(root).glob("*.md"))]


def member_name(root: Path, session: str) -> str:
    return next((member["name"] for member in members(root) if member.get("chat") == session), "")


def split_name(name: str) -> tuple:
    """'ai engineer 2' -> ('AI Engineer', 'AI Engineer 2')"""
    base, number = re.fullmatch(r"(.*?)\s*(\d*)", " ".join(name.split())).groups()
    role = next((role for role in ROLES if role.lower() == base.lower()), "")
    return role, f"{role} {number}".strip()


def save_member(root: Path, name: str, session: str) -> None:
    team_folder(root).mkdir(parents=True, exist_ok=True)
    fields = {"name": name, "role": split_name(name)[0], "chat": session, "joined": f"{mem.now():%Y-%m-%dT%H:%M:%SZ}"}
    mem.replace_file(team_folder(root) / f"{mem.slug(name)}.md", mem.with_header(fields, f"# {name}"))


def join(root: Path, session: str, asked: str) -> str:
    role, name = split_name(asked)
    if not role:
        return f"There is no role named {mem.one_line(asked, 60)}, so this chat did not join the team. The roles: {', '.join(ROLES)}. Another member of a role gets a number, such as AI Engineer 2."
    earlier = member_name(root, session)
    if earlier and earlier != name:
        return f"This chat is already {earlier} and stays so. Another role needs its own chat."
    path = team_folder(root) / f"{mem.slug(name)}.md"
    replaced = mem.parse(path).get("chat") if path.is_file() else ""
    save_member(root, name, session)
    note = f"\n\nThis chat takes the place of chat {replaced}, which was {name} before." if replaced and replaced != session else ""
    return role_text(root, name) + note


def role_text(root: Path, name: str) -> str:
    role = split_name(name)[0]
    parts = ["common", "lead" if role == LEAD else "member", mem.slug(role)]
    text = "\n\n".join((PLUGIN / "roles" / f"{part}.md").read_text(encoding="utf-8").strip() for part in parts)
    text = f"# You are {name} in this project's team ({VERSION})\n\n{text}"
    return f"{text}\n\n{roster(root)}\n\nCommand: {TEAM_COMMAND}" if role == LEAD else text


def roster(root: Path) -> str:
    found = members(root)
    missing = [role for role in ROLES if role not in [member.get("role") for member in found]]
    lines = [f"- {member['name']} (chat {member.get('chat', '?')}, joined {member.get('joined', '?')[:10]})" for member in found]
    return "\n".join(["## Members", *lines, *([f"Not in the team yet: {', '.join(missing)}. The team:recruit skill opens them."] if missing else [])])


# --- opening chats for members ---

def create_chat(claude: str, root: Path, name: str) -> tuple:
    session = str(uuid.uuid4())
    environment = {key: value for key, value in os.environ.items() if key not in OF_THIS_CHAT}
    result = subprocess.run([claude, "-p", FIRST_MESSAGE.format(name=name), "--session-id", session, "--name", name], cwd=root, env=environment,
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return name, session, "" if result.returncode == 0 else mem.one_line(result.stdout.decode("utf-8", "replace"), 300)


def show_chat(session: str) -> None:
    link = f"vscode://anthropic.claude-code/open?session={session}"
    if os.name == "nt":
        os.startfile(link)
    else:
        subprocess.run(["open" if sys.platform == "darwin" else "xdg-open", link], check=True)
    time.sleep(1.5)  # links that come at once can be dropped


def command_open(root: Path, asked: list) -> int:
    chats = {member["name"]: member["chat"] for member in members(root)}
    names = [split_name(name)[1] if split_name(name)[0] else "" for name in asked] or [role for role in ROLES if role not in chats]
    if "" in names or LEAD in names:
        raise mem.MemError(f"nothing was opened. A name is one of {', '.join(ROLES[1:])}, with a number for another member of the same role")
    claude = os.environ.get("CLAUDE_CODE_EXECPATH") or shutil.which("claude")
    if not claude:
        raise mem.MemError("the Claude Code program was not found, so nothing was opened")
    mem.create_folder(root / mem.FOLDER)
    failed = 0
    with ThreadPoolExecutor(3) as pool:
        created = pool.map(lambda name: create_chat(claude, root, name), [name for name in names if name not in chats])
        for name, session, problem in created:
            if problem:
                failed += 1
                print(f"{name}: not created: {problem}")
                continue
            save_member(root, name, session)  # the chat's own hook does this too, but only where the folder is trusted
            show_chat(session)
            print(f"{name}: created and opened")
    for name in names:
        if name in chats:
            show_chat(chats[name])
            print(f"{name}: opened again")
    return 1 if failed else 0


# --- hooks ---

def answer(event_name: str, text: str, title: str = "") -> str:
    output = {"hookEventName": event_name, "additionalContext": text}
    return json.dumps({"hookSpecificOutput": {**output, "sessionTitle": title} if title else output})


def refuse(reason: str) -> str:
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": reason}})


def on_session_start(event: dict, root: Path) -> str:
    name = member_name(root, event["session_id"])
    return answer("SessionStart", role_text(root, name), name if event.get("source") in ("startup", "resume") else "") if name else ""


def on_prompt(event: dict, root: Path) -> str:
    prompt = event.get("prompt", "").lstrip()
    if prompt.startswith("<cross-session-message"):
        return answer("UserPromptSubmit", ANSWER_REMINDER) if member_name(root, event["session_id"]) else ""
    asked = re.match(r"Team role:[ \t]*(\S.*)", prompt, flags=re.IGNORECASE)
    if not asked:
        return ""
    mem.create_folder(root / mem.FOLDER)
    text = join(root, event["session_id"], asked.group(1))
    return answer("UserPromptSubmit", text, member_name(root, event["session_id"]))


def on_tool(event: dict, root: Path) -> str:
    name = member_name(root, event["session_id"])
    if not name:
        return ""
    is_lead = split_name(name)[0] == LEAD
    if event["tool_name"] == "AskUserQuestion":
        return "" if is_lead else refuse(QUESTION_REFUSED)
    if not is_lead:
        return ""
    target = Path(event["cwd"], event["tool_input"].get("file_path") or event["tool_input"].get("notebook_path") or "").resolve()
    places = [root / mem.FOLDER, mem.plans_dir(root)]
    if any(place in target.parents for place in places):
        return ""
    return refuse(EDIT_REFUSED.format(lead=LEAD, places=" and ".join(place.as_posix() for place in places)))


HOOKS = {"SessionStart": on_session_start, "UserPromptSubmit": on_prompt, "PreToolUse": on_tool}


def run_hook() -> None:
    try:
        event = json.load(io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8"))
        root = mem.find_root(Path(os.environ.get("CLAUDE_PROJECT_DIR") or event["cwd"]))
        if not mem.is_allowed(root):
            return
        if mem.SCHEMA != MEMORY_SCHEMA:
            raise mem.MemError(f"this version fits memory structure {MEMORY_SCHEMA}, and the memory component has {mem.SCHEMA}")
        output = HOOKS[event["hook_event_name"]](event, root)
        if output:
            print(output)
    except Exception as error:
        print(json.dumps({"systemMessage": f"team: the hook failed, so no role was loaded or checked: {type(error).__name__}: {error}"}))


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    if sys.argv[1:] == ["hook"]:
        run_hook()
        return 0
    if sys.argv[1:] == ["roster"]:
        print(roster(mem.find_root(Path.cwd())))
        return 0
    if sys.argv[1:2] == ["open"]:
        try:
            return command_open(mem.find_root(Path.cwd()), sys.argv[2:])
        except mem.MemError as error:
            print(f"team: {error}", file=sys.stderr)
            return 1
    print('usage: team roster | team open [member ...]', file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
