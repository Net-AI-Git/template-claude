"""What git may do without the user: commit and push on a branch in a worktree. Everything else asks, and a push by force is denied.

PreToolUse on Bash and PowerShell, for git commands and `gh pr merge`. A permission rule sees only the text of a command: not the folder it runs in,
not the role of the chat, and not what the user said about this pull request. What cannot be told asks.
Registered with onFailure "block": when this script breaks, these commands do not run."""

import json
import os
import re
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

MAIN, SHARED, LEAD = "main", ("main", "develop"), "Team Lead"
LOOKUP_SECONDS = 15
WITH_VALUE = ("-b", "--body", "-F", "--body-file", "-t", "--subject", "-A", "--author-email", "--match-head-commit")
FORCE = re.compile(r"--force.*|--mirror|-[a-zA-Z]*f[a-zA-Z]*|\+.*")
WORD = re.compile(r"""[;|&\n(){}]|(?:"(?:[\\`].|[^"\\`])*"|'[^']*'|[^\s;|&(){}"'])+""", flags=re.DOTALL)
# texts that may hold anything: here-documents of Bash, here-strings of PowerShell, comments
HERE_DOCUMENT = re.compile(r"<<-?\s*(['\"]?)(\w+)\1([^\n]*)\n.*?^[ \t]*\2[ \t]*$", flags=re.DOTALL | re.MULTILINE)
HERE_STRING = re.compile(r"@(['\"])\r?\n.*?\n\1@", flags=re.DOTALL)
COMMENT = re.compile(r"^\s*#.*$", flags=re.MULTILINE)


def steps(text: str) -> list:
    """The single commands in a command line, each as its words up to a redirection."""
    text = re.sub(r"[\\`]\r?\n", " ", text)
    text = COMMENT.sub("", HERE_STRING.sub("''", HERE_DOCUMENT.sub(r"\3", text)))
    found, nested = [[]], []
    for word in WORD.findall(text):
        if word in ";|&\n(){}":
            found.append([])
        else:
            found[-1].append(re.sub("[\"']", "", word))
            nested += [step for inner in re.findall(r"\$\((.*)\)", word, flags=re.DOTALL) for step in steps(inner)]
    ends = [next((place for place, word in enumerate(step) if re.match(r"\d*[<>]", word)), len(step)) for step in found]
    return nested + [step[:end] for step, end in zip(found, ends) if step[:end]]


def go_to(folder: str, path: str) -> str:
    drive = re.match(r"/([a-zA-Z])(/|$)", path) if os.name == "nt" else None  # Git Bash writes C:/ as /c/
    return os.path.normpath(os.path.join(folder, os.path.expanduser(f"{drive[1]}:/{path[3:]}" if drive else path)))


def ask_program(folder: str, *command: str) -> list:
    """The lines that git or gh answers, or none when it cannot tell."""
    try:
        answer = subprocess.run(command, cwd=folder, capture_output=True, text=True, encoding="utf-8", timeout=LOOKUP_SECONDS)
    except (OSError, subprocess.TimeoutExpired):
        return []
    return answer.stdout.splitlines() if answer.returncode == 0 else []


@lru_cache(maxsize=None)
def team(chat: str) -> tuple:
    """The role of this chat, and the pull requests that the user does not go over. Without the team component: no role, and every one asks."""
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "skills" / "memory" / "bin"))
    try:
        import mem
        root = mem.find_root(Path(os.environ["CLAUDE_PROJECT_DIR"]))
        role = next((member.get("role", "") for member in map(mem.parse, (root / mem.FOLDER / "team").glob("*.md")) if member.get("chat") == chat), "")
        return role, {task["pr"] for task in mem.tasks(root) if task.get("pr") and task.get("user_review") == "no"}
    except Exception:
        return "", set()


def judge_git(words: list, folder: str, left: set, chat: str) -> tuple:
    """`left` holds the folders where an earlier step of the same command went to a shared branch, or back to an unknown one."""
    while words and words[0].startswith("-"):
        if words[0] == "-C" and len(words) > 1:
            folder = go_to(folder, words[1])
        words = words[2 if words[0] in ("-C", "-c") else 1:]
    action, arguments = words[0] if words else "", words[1:]
    if action in ("checkout", "switch") and {*SHARED, "-"} & set(arguments):
        left.add(folder)
    if action not in ("commit", "push"):
        return ()
    if action == "push" and any(FORCE.fullmatch(word) for word in arguments):
        return "deny", "A push by force is forbidden in this project, for everyone. Push without it, on top of what is on the server."
    place = ask_program(folder, "git", "rev-parse", "--path-format=absolute", "--git-dir", "--git-common-dir", "--symbolic-full-name", "HEAD")
    own, common, branch = place if len(place) == 3 and folder not in left else ("", "", "")
    branch = branch.replace("refs/heads/", "")
    is_free = own != common and branch not in (*SHARED, "HEAD")
    if action == "push":
        names = [word for word in arguments if not word.startswith("-")][1:]
        if {"--delete", "-d", "--prune"} & set(arguments) or any(name.startswith(":") for name in names):
            return "ask", "This push deletes a branch on the server."
        targets = {name.rpartition(":")[2].replace("refs/heads/", "") for name in names} or {"HEAD"}
        targets = {branch if target in ("HEAD", "@") else target for target in targets}
        if targets & set(SHARED):
            return ("ask", "This push goes straight into a shared branch.") if team(chat)[0] in ("", LEAD) else (
                "deny", f"Only {LEAD} brings anything into {' or '.join(SHARED)}. Push your own branch, and send {LEAD} the link of its pull request.")
        is_free = is_free and "" not in targets and not {"--all", "--branches"} & set(arguments) and not re.search(r"[$*]", " ".join(arguments))
    return () if is_free else ("ask", f"This {action} is outside a worktree branch, or it cannot be told where it goes.")


def judge_merge(words: list, folder: str, chat: str) -> tuple:
    role, given_up = team(chat)
    if role not in ("", LEAD):
        return "deny", f"Only {LEAD} merges a pull request. Send it the link."
    words = [word for before, word in zip(["", *words], words) if before not in WITH_VALUE and word not in WITH_VALUE]
    which = [word for before, word in zip(["", *words], words) if not word.startswith("-") and before not in ("-R", "--repo")][:1]
    where = [word for before, word in zip(["", *words], words) if before in ("-R", "--repo") or word.startswith(("-R", "--repo"))]
    base, address = ask_program(folder, "gh", "pr", "view", *which, *where, "--json", "baseRefName,url", "--jq", ".baseRefName, .url") or ("", "")
    if role == LEAD and base not in ("", MAIN) and address in given_up:
        return ()
    return "ask", f"This merges {address or 'a pull request that could not be read'} into {base or 'an unknown branch'}."


def decide(event: dict) -> tuple:
    folder, left, found = event["cwd"], set(), []
    for words in steps(event["tool_input"].get("command", "")):
        if words[0] in ("cd", "pushd", "Set-Location"):
            folder = go_to(folder, words[-1])
        elif "git" in words:
            found.append(judge_git(words[words.index("git") + 1:], folder, left, event["session_id"]))
        elif "gh" in words and words[words.index("gh") + 1:][:2] == ["pr", "merge"]:
            found.append(judge_merge(words[words.index("gh") + 3:], folder, event["session_id"]))
    return max(filter(None, found), default=())  # "deny" wins over "ask"


def main() -> None:
    verdict = decide(json.load(sys.stdin.buffer))
    if verdict:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": verdict[0], "permissionDecisionReason": verdict[1]}}))


if __name__ == "__main__":
    main()
