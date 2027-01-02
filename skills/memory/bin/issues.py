"""The GitHub side of the tasks: reads and changes Issues through the gh program.
Standard library only. Loaded by the commands that need it, never by a hook that a chat waits for."""
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import time
from pathlib import Path

PARTS = ("title", "text", "state")
CLOSED = {"done": "completed", "dropped": "not planned"}
TRUSTED = ("OWNER", "MEMBER", "COLLABORATOR")  # in a public repository anyone can open an Issue
PLACE = re.compile(r"order: [0-9]+", flags=re.IGNORECASE)  # the label with the place of a task
SILENT_AT = "@\u200b"  # with this invisible character after it, GitHub sees no name and notifies nobody
FIELDS = "{number, title, body, state, state_reason, author_association, url: .html_url, labels: [.labels[].name]}"
WORK_SECONDS = 30  # of a process that nobody waits for. Less than a turn waits for the lock, and a memory with 500 records takes about 4
ends = None  # when the work of this process has to be over. None in a command, which somebody waits for and can stop


class GitHubError(Exception):
    pass


class TimeOver(Exception):
    """Is no answer, so nobody may take it for one."""


def start_clock() -> None:
    global ends
    ends = time.monotonic() + WORK_SECONDS


def check_time() -> None:
    if ends and time.monotonic() > ends:
        raise TimeOver(f"it was stopped after {WORK_SECONDS} seconds. When that comes again, run `share`, which takes the time it needs")


def run_program(command: list, seconds: int, text: bytes, **options) -> "subprocess.CompletedProcess":
    """When the time of this process is over, everything ends that the program started. To stop only git leaves its helpers, which hold the connection."""
    options.update(stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if not ends:
        return subprocess.run(command, input=text, timeout=seconds, **options)
    check_time()
    process = subprocess.Popen(command, stdin=subprocess.PIPE, start_new_session=True, **options)
    try:
        said, problem = process.communicate(text, timeout=ends - time.monotonic())
    except subprocess.TimeoutExpired:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            os.killpg(process.pid, signal.SIGKILL)
        process.wait()
        check_time()
        raise
    return subprocess.CompletedProcess(command, process.returncode, said, problem)


def run(root: Path, name: str, *arguments: str, text: str = "") -> str:
    program = shutil.which(name)
    if not program:
        raise GitHubError(f"the {name} program is not installed")
    try:
        result = run_program([program, *arguments], 60, text.encode("utf-8"), cwd=root)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise GitHubError(f"{name} did not answer: {error}")
    if result.returncode:
        raise GitHubError(" ".join(result.stderr.decode("utf-8", "replace").split())[:300])
    return result.stdout.decode("utf-8").strip()


def gh(root: Path, *arguments: str, text: str = "") -> str:
    return run(root, "gh", *arguments, text=text)


def repository_of(root: Path, address: str = "") -> dict:
    """The repository at this address, or without one that of the project.
    Only one this account may write to, so that no task is published in a repository of somebody else."""
    found = re.search(r"([\w.-]+)(?::\d+)?[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?$", address or run(root, "git", "remote", "get-url", "origin"))
    if not found:
        raise GitHubError(f"{address or 'origin'} is not a repository on GitHub")
    host, name = found.groups()
    repository = json.loads(gh(root, "api", "--hostname", host, f"repos/{name}", "--jq", "{name: .full_name, url: .html_url, push: .permissions.push, visibility}"))
    if not repository["push"]:
        raise GitHubError(f"this account may not write to {repository['url']}")
    return {**repository, "host": host, "full": f"{host}/{repository['name']}"}


def read(root: Path, repository: dict, path: str, *options: str, only: str = "") -> dict:
    lines = gh(root, "api", "--hostname", repository["host"], f"repos/{repository['name']}/{path}", *options, "--jq", only + FIELDS)
    return {str(issue["number"]): issue for issue in map(json.loads, filter(None, lines.split("\n")))}


def fetch_all(root: Path, repository: dict) -> dict:
    """All Issues by number. GitHub lists pull requests with them."""
    return read(root, repository, "issues?state=all&per_page=100", "--paginate", only=".[] | select(.pull_request | not) | ")


def fetch(root: Path, repository: dict, number: str) -> dict:
    return read(root, repository, f"issues/{number}")[number]


def address_now(root: Path, repository: dict, address: str) -> str:
    """Where the Issue at this address is today: GitHub answers at the old address with the Issue that moved. One that is gone keeps its address."""
    found = re.fullmatch(r"https?://([\w.-]+)/([\w.-]+/[\w.-]+)/issues/(\d+)", address)
    if not found or found[1].lower() != repository["host"].lower():
        return address
    try:
        return next(iter(read(root, {"host": found[1], "name": found[2]}, f"issues/{found[3]}").values()))["url"]
    except GitHubError as error:
        if not re.search(r"HTTP 4(04|10)", str(error)):
            raise  # without an answer nobody knows where it is, and as a new Issue it would get a second document
        return address


def side_of(issue: dict, agreed: str, states: list) -> dict:
    """What the Issue says. The state is empty when its labels name more than one new state."""
    if issue["state"] == "closed":
        state = "dropped" if issue["state_reason"] in ("not_planned", "duplicate") else "done"
    else:
        named = [label.lower() for label in issue["labels"] if label.lower() in states and label.lower() not in CLOSED]
        new = [label for label in named if label != agreed]
        if new:
            state = new[0] if len(new) == 1 else ""
        else:
            state = agreed if agreed and agreed not in CLOSED else "idea"  # without a label nothing changed, unless the Issue is new or was reopened
    return {"title": " ".join(issue["title"].split()), "text": (issue["body"] or "").replace("\r\n", "\n").replace(SILENT_AT, "@").strip(), "state": state}


def fingerprint(side: dict) -> dict:
    """Title and text as short hashes, and the state as it is."""
    return {**{part: hashlib.sha256(side[part].encode("utf-8")).hexdigest()[:12] for part in ("title", "text")}, "state": side["state"]}


def compare(document: dict, issue: dict, agreed: dict) -> tuple:
    """Which parts to take from GitHub, which to send there, and which were changed on both sides. All three are fingerprints."""
    take, send, both = [], [], []
    for part in PARTS:
        if document[part] == issue[part]:
            continue
        if issue[part] and document[part] == agreed.get(part):
            take.append(part)
        elif issue[part] and issue[part] == agreed.get(part):
            send.append(part)
        else:
            both.append(part)
    return take, send, both


def silent(text: str) -> str:
    """Names without the notification. An address keeps its @, because the character would break the link."""
    return re.sub(r"(?:https?://|www\.)[^\s)|<>]+|(?<![A-Za-z0-9])@(?=\w)", lambda found: SILENT_AT if found[0] == "@" else found[0], text,
                  flags=re.IGNORECASE)


def with_label(root: Path, repository: dict, label: str, *arguments: str, text: str = "") -> str:
    """Creates the label first when the repository does not have it."""
    try:
        return gh(root, *arguments, text=text)
    except GitHubError as error:
        if f"'{label}' not found" not in str(error):
            raise
    description, color = ("Place of a task in the order, 1 comes first", "5319E7") if PLACE.fullmatch(label) else ("State of a task", "C5DEF5")
    gh(root, "label", "create", label, "--repo", repository["full"], "--description", description, "--color", color)
    return gh(root, *arguments, text=text)


def open_issue(root: Path, repository: dict, side: dict) -> str:
    """The address of the new Issue."""
    return with_label(root, repository, side["state"], "issue", "create", "--repo", repository["full"], "--title", side["title"], "--body-file", "-",
                      "--label", side["state"], text=silent(side["text"]))


def change_issue(root: Path, repository: dict, issue: dict, sent: dict, state: str, states: list) -> None:
    """Writes the sent parts. `state` is what both sides say from now on, or empty when it stays unsettled: old labels of other states are removed.
    Labels come before closing and opening, so that a sync that breaks off in the middle is finished by the next one."""
    where, is_closed = (str(issue["number"]), "--repo", repository["full"]), issue["state"] == "closed"
    changes = (["--title", sent["title"]] if "title" in sent else []) + (["--body-file", "-"] if "text" in sent else [])
    if state:
        outdated = [label for label in issue["labels"] if label.lower() in states and label.lower() != state]
        changes += ["--remove-label", ",".join(outdated)] if outdated else []
        changes += ["--add-label", state] if "state" in sent and state not in CLOSED and state not in map(str.lower, issue["labels"]) else []
    if changes:
        with_label(root, repository, state, "issue", "edit", *where, *changes, text=silent(sent.get("text", "")))
    if "state" in sent:
        if is_closed:
            gh(root, "issue", "reopen", *where)
        if state in CLOSED:
            gh(root, "issue", "close", *where, "--reason", CLOSED[state])


def place_in(labels: list) -> int:
    """The place that the labels name, or 0."""
    return next((int(label.split()[1]) for label in labels if PLACE.fullmatch(label)), 0)


def show_place(root: Path, repository: dict, number: str, labels: list, place: int) -> None:
    """Leaves one label with this place on the Issue, or none for 0."""
    wanted = f"order: {place}" if place else ""
    outdated = [label for label in labels if PLACE.fullmatch(label) and label.lower() != wanted]
    changes = ["--remove-label", ",".join(outdated)] if outdated else []
    changes += ["--add-label", wanted] if wanted and wanted not in map(str.lower, labels) else []
    if changes:
        with_label(root, repository, wanted, "issue", "edit", number, "--repo", repository["full"], *changes)


def is_merged(root: Path, pull_request: str) -> bool:
    return json.loads(gh(root, "pr", "view", pull_request, "--json", "state"))["state"] == "MERGED"
