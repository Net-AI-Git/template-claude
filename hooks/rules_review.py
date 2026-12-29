"""Rule review hooks.

`baseline` (UserPromptSubmit): records, for every git repository under the project, its HEAD and the content of each governed file
that is already uncommitted — so the review sees only what changes during this turn, however it was changed. A turn is open until `review` ends it.
`review` (Stop): every governed file whose content differs from that baseline is diffed against it, and one `rule-reviewer` agent runs per
(changed file, matching rule) pair, in parallel, on the agent's own model. Their findings go back to the main session as questions to
weigh — the main session alone edits. A second round reviews only what the main session changed in response; no third round runs.
Several chats share the project, each on a worktree under `.claude/worktrees/`: a chat's review covers the working copy it stands in and those it wrote to.
`track-read` (PreToolUse on Read): records each rule that a Read put into context — the rule file itself, or every rule matching the file read.
`require-rules` (PreToolUse on Write|Edit): denies a write whose governing rules are not recorded, and names the rule files to Read first —
a path-scoped rule loads together with the Write or Edit that matches it, so the first write would otherwise be composed without it.
`reset-rules` (SessionStart, matcher `compact|clear`): forgets the recorded rules, since compaction and /clear drop them from context.
"""

import difflib
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

PROJECT_DIR = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
RULES_DIR = os.path.join(PROJECT_DIR, ".claude", "rules")
AGENT_FILE = os.path.join(PROJECT_DIR, ".claude", "agents", "rule-reviewer.md")
STATE_DIR = os.path.join(tempfile.gettempdir(), "claude-rules-review")
NEW_FILE_RULES = ["02-service-shape.md"]
CLI_GLOBS = ["~/.vscode/extensions/anthropic.claude-code-*/resources/native-binary/claude*",
             "~/.vscode-server/extensions/anthropic.claude-code-*/resources/native-binary/claude*"]
MAX_PARALLEL_REVIEWERS = 8
REVIEWER_TIMEOUT = 300
MAX_ROUNDS_PER_TURN = 2
GIT_REPO_DEPTH = 3
WORKTREE = re.compile(r"\.claude/worktrees/[^/]+")
SKIPPED_DIRS = {".git", ".venv", "node_modules", "__pycache__"}
QUESTIONS_HEADER = ("Rule reviewers ({model}, one per changed file × matching rule) raised these questions on this turn's change. "
                    "Weigh each against the rule text: fix the code when the rule requires it, or reject the question with a one-line reason. "
                    "Only you edit. Reply with what you fixed and what you rejected.")
FINDINGS_INSTRUCTION = ('Answer with only a JSON array of findings, each {"line": <int>, "section": "<rule section>", '
                        '"quote": "<the line>", "question": "<what the rule requires and whether the line meets it>"}. '
                        "No finding → [].")


def glob_to_regex(pattern: str) -> re.Pattern:
    regex = ""
    index = 0
    while index < len(pattern):
        if pattern.startswith("**/", index):
            regex, index = regex + "(?:.*/)?", index + 3
        elif pattern.startswith("**", index):
            regex, index = regex + ".*", index + 2
        elif pattern[index] == "*":
            regex, index = regex + "[^/]*", index + 1
        else:
            regex, index = regex + re.escape(pattern[index]), index + 1
    return re.compile(regex + "$")


def rule_globs() -> dict[str, list[re.Pattern]]:
    globs = {}
    for rule_path in sorted(glob.glob(os.path.join(RULES_DIR, "*.md"))):
        frontmatter = open(rule_path, encoding="utf-8").read().split("---", 2)
        if len(frontmatter) < 3 or frontmatter[0].strip():
            continue
        patterns = re.findall(r'^\s*-\s*"([^"]+)"', frontmatter[1], flags=re.MULTILINE)
        if patterns:
            globs[os.path.basename(rule_path)] = [glob_to_regex(pattern) for pattern in patterns]
    return globs


def matching_rules(relative_path: str, globs: dict[str, list[re.Pattern]]) -> list[str]:
    return [rule for rule, patterns in globs.items() if any(pattern.match(relative_path) for pattern in patterns)]


def relative_to_project(path: str) -> str | None:
    try:
        relative = os.path.relpath(os.path.abspath(path), PROJECT_DIR).replace("\\", "/")
    except ValueError:  # another drive, or a network path
        return None
    return None if relative.startswith("../") else relative


def read_text(relative_path: str) -> str | None:
    full_path = os.path.join(PROJECT_DIR, relative_path)
    if not os.path.isfile(full_path):
        return None
    with open(full_path, encoding="utf-8", errors="replace") as handle:
        return handle.read()


def session_dir(session_id: str) -> str:
    return os.path.join(STATE_DIR, session_id)


def working_copy(relative_path: str | None) -> str:
    """The worktree that holds a path of the project, or "" for the project folder itself."""
    match = WORKTREE.match(relative_path or "")
    return match[0] if match else ""


def written_copies_file(session_id: str) -> str:
    return os.path.join(session_dir(session_id), "written-copies")


def open_turn_file(session_id: str) -> str:
    return os.path.join(session_dir(session_id), "open-turn")


def own_copies(hook_input: dict) -> set[str]:
    written_file = written_copies_file(hook_input["session_id"])
    written = open(written_file, encoding="utf-8").read().splitlines() if os.path.isfile(written_file) else []
    return {working_copy(relative_to_project(hook_input["cwd"])), *written}


def read_round(session_id: str) -> int:
    round_file = os.path.join(session_dir(session_id), "round")
    return int(open(round_file).read()) if os.path.isfile(round_file) else 0


def write_round(session_id: str, review_round: int) -> None:
    os.makedirs(session_dir(session_id), exist_ok=True)
    with open(os.path.join(session_dir(session_id), "round"), "w") as handle:
        handle.write(str(review_round))


def run_git(repo: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, encoding="utf-8", errors="replace")


def git_repos() -> list[str]:
    repos = []
    for root, dirs, files in os.walk(PROJECT_DIR):
        if ".git" in dirs or ".git" in files:
            repos.append(root)
        depth = 0 if root == PROJECT_DIR else os.path.relpath(root, PROJECT_DIR).count(os.sep) + 1
        dirs[:] = [name for name in dirs if name not in SKIPPED_DIRS and depth < GIT_REPO_DEPTH]
    return repos


def repo_of(relative_path: str, repos: list[str]) -> str:
    full_path = os.path.normpath(os.path.join(PROJECT_DIR, relative_path))
    return max((repo for repo in repos if full_path.startswith(os.path.join(os.path.normpath(repo), ""))), key=len)


def dirty_paths(repo: str) -> list[str]:
    entries = run_git(repo, "status", "--porcelain=v1", "-z", "--untracked-files=all").stdout.split("\0")
    paths, skip_next = [], False
    for entry in entries:
        if skip_next or not entry:
            skip_next = False
            continue
        skip_next = entry[0] in "RC"
        relative_path = relative_to_project(os.path.join(repo, entry[3:]))
        if relative_path and not entry.endswith("/"):
            paths.append(relative_path)
    return paths


def committed_paths(repo: str, since_head: str | None) -> list[str]:
    if not since_head:
        return []
    names = run_git(repo, "diff", "--name-only", since_head, "HEAD").stdout.splitlines()
    return [path for path in (relative_to_project(os.path.join(repo, name)) for name in names) if path]


def head_sha(repo: str) -> str | None:
    result = run_git(repo, "rev-parse", "HEAD")
    return result.stdout.strip() if result.returncode == 0 else None


def starting_sha(repo: str) -> str | None:
    """Where a worktree that was made during the turn started: the oldest entry in the log of its HEAD."""
    entries = run_git(repo, "log", "--walk-reflogs", "--format=%H", "HEAD").stdout.split()
    return entries[-1] if entries else None


def text_at(repo: str, commit: str | None, relative_path: str) -> str | None:
    if not commit:
        return None
    repo_path = os.path.relpath(os.path.join(PROJECT_DIR, relative_path), repo).replace("\\", "/")
    result = run_git(repo, "show", f"{commit}:{repo_path}")
    return result.stdout if result.returncode == 0 else None


def capture_baseline() -> dict:
    globs = rule_globs()
    heads, files = {}, {}
    for repo in git_repos():
        heads[repo] = head_sha(repo)
        files.update({path: read_text(path) for path in dirty_paths(repo) if matching_rules(path, globs)})
    return {"heads": heads, "files": files}


def load_baseline(session_id: str) -> dict | None:
    baseline_file = os.path.join(session_dir(session_id), "baseline.json")
    if not os.path.isfile(baseline_file):
        return None
    with open(baseline_file, encoding="utf-8") as handle:
        return json.load(handle)


def save_baseline(session_id: str, baseline_state: dict) -> None:
    os.makedirs(session_dir(session_id), exist_ok=True)
    with open(os.path.join(session_dir(session_id), "baseline.json"), "w", encoding="utf-8") as handle:
        json.dump(baseline_state, handle)


def baseline(hook_input: dict) -> None:
    session_id = hook_input["session_id"]
    write_round(session_id, 0)
    if os.path.isfile(open_turn_file(session_id)):  # a message in the middle of a turn: what was written before it still has to be reviewed
        return
    save_baseline(session_id, capture_baseline())
    for turn_file in (written_copies_file(session_id), open_turn_file(session_id)):
        open(turn_file, "w").close()


def changed_lines(original: str | None, current: str) -> list[int]:
    current_lines = current.splitlines()
    if original is None:
        return list(range(1, len(current_lines) + 1))
    lines = set()
    for tag, _, _, start, end in difflib.SequenceMatcher(None, original.splitlines(), current_lines).get_opcodes():
        if tag in ("replace", "insert"):
            lines.update(range(start + 1, end + 1))
        elif tag == "delete" and current_lines:
            lines.add(min(start + 1, len(current_lines)))
    return sorted(lines)


def line_ranges(lines: list[int]) -> str:
    ranges, start = [], lines[0]
    for previous, line in zip(lines, lines[1:] + [None]):
        if line != previous + 1:
            ranges.append(str(start) if start == previous else f"{start}-{previous}")
            start = line
    return ", ".join(ranges)


def load_agent() -> tuple[str, dict]:
    _, frontmatter, body = open(AGENT_FILE, encoding="utf-8").read().split("---", 2)
    fields = dict(line.split(": ", 1) for line in frontmatter.strip().splitlines())
    agent = {"description": fields["description"], "prompt": body.strip(), "tools": [tool.strip() for tool in fields["tools"].split(",")],
             "model": fields["model"], "effort": fields["effort"], "maxTurns": int(fields["maxTurns"]), "omitClaudeMd": fields.get("omitClaudeMd") == "true"}
    return fields["name"], agent


def resolve_cli() -> str | None:
    on_path = shutil.which("claude")
    if on_path:
        return on_path
    candidates = [path for pattern in CLI_GLOBS for path in glob.glob(os.path.expanduser(pattern)) if os.path.isfile(path)]
    return max(candidates, key=lambda path: [int(part) for part in re.findall(r"\d+", path)], default=None)


def reviewer_prompt(rule: str, relative_path: str, content: str, lines: list[int]) -> str:
    numbered = "\n".join(f"{number:>5}  {text}" for number, text in enumerate(content.splitlines(), start=1))
    rule_text = open(os.path.join(RULES_DIR, rule), encoding="utf-8").read()
    return (f"Rule file `.claude/rules/{rule}`:\n\n{rule_text}\n\n"
            f"File `{relative_path}` — changed lines: {line_ranges(lines)}\n\n{numbered}\n\n{FINDINGS_INSTRUCTION}")


def parse_findings(result_text: str) -> list[dict] | None:
    start = result_text.find("[")
    if start < 0:
        return None
    try:
        findings, _ = json.JSONDecoder(strict=False).raw_decode(result_text[start:])
    except ValueError:
        return None
    return findings if isinstance(findings, list) else None


def run_reviewer(cli: str, agent_name: str, agent: dict, rule: str, relative_path: str, content: str, lines: list[int]) -> list[dict] | None:
    command = [cli, "-p", "--agents", json.dumps({agent_name: agent}), "--agent", agent_name, "--effort", agent["effort"],  # -p ignores the level inside --agents
               "--setting-sources", "user", "--output-format", "json", "--no-session-persistence", "--permission-mode", "dontAsk",
               "--settings", json.dumps({"disableAllHooks": True})]  # a Stop hook of the user may send the findings back as open questions, until the answer is empty
    try:
        # the prompt holds the whole file, and Windows limits the length of a command; as bytes, since text gets Windows line ends on the way
        completed = subprocess.run(command, input=reviewer_prompt(rule, relative_path, content, lines).encode(), cwd=PROJECT_DIR, capture_output=True,
                                   timeout=REVIEWER_TIMEOUT, env=dict(os.environ, RULES_REVIEW_RUNNING="1"))
        output = json.loads(completed.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    if output.get("is_error"):
        return None
    return parse_findings(output.get("result") or "")


def format_finding(relative_path: str, rule: str, finding: dict) -> str:
    return f'- {relative_path}:{finding.get("line")} — {rule} §{finding.get("section")} — "{finding.get("quote")}" — {finding.get("question")}'


def loaded_rules_dir(hook_input: dict) -> str:
    return os.path.join(session_dir(hook_input["session_id"]), "loaded-rules", hook_input.get("agent_id") or "main")


def track_read(hook_input: dict) -> None:
    file_path = os.path.abspath(hook_input.get("tool_input", {}).get("file_path", ""))
    if os.path.normcase(os.path.dirname(file_path)) == os.path.normcase(os.path.abspath(RULES_DIR)):
        rules = [os.path.basename(file_path)]
    else:
        relative_path = relative_to_project(file_path)
        rules = matching_rules(relative_path, rule_globs()) if relative_path else []
    os.makedirs(loaded_rules_dir(hook_input), exist_ok=True)
    for rule in rules:
        open(os.path.join(loaded_rules_dir(hook_input), rule), "w").close()


def require_rules(hook_input: dict) -> None:
    relative_path = relative_to_project(hook_input.get("tool_input", {}).get("file_path", ""))
    if not relative_path:
        return
    os.makedirs(session_dir(hook_input["session_id"]), exist_ok=True)
    with open(written_copies_file(hook_input["session_id"]), "a", encoding="utf-8") as handle:
        handle.write(working_copy(relative_path) + "\n")
    missing = [rule for rule in matching_rules(relative_path, rule_globs()) if not os.path.isfile(os.path.join(loaded_rules_dir(hook_input), rule))]
    if not missing:
        return
    rule_paths = ", ".join(f"`.claude/rules/{rule}`" for rule in missing)
    reason = f"The rules that govern `{relative_path}` are not in context. Read {rule_paths} with the Read tool, then write the file again following them."
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": reason}}))


def reset_rules(hook_input: dict) -> None:
    shutil.rmtree(loaded_rules_dir(hook_input), ignore_errors=True)


def turn_changes(baseline_state: dict, globs: dict[str, list[re.Pattern]], own: set[str]) -> list[tuple[str, str | None, str]]:
    repos = [repo for repo in baseline_state["heads"] if working_copy(relative_to_project(repo)) in own]
    candidates = {path for path in baseline_state["files"] if working_copy(path) in own}
    for repo in repos:
        candidates.update(dirty_paths(repo))
        candidates.update(committed_paths(repo, baseline_state["heads"][repo]))
    changes = []
    for relative_path in sorted(candidates):
        current = read_text(relative_path)
        if current is None or not matching_rules(relative_path, globs):
            continue
        if relative_path in baseline_state["files"]:
            original = baseline_state["files"][relative_path]
        else:
            repo = repo_of(relative_path, repos)
            original = text_at(repo, baseline_state["heads"][repo], relative_path)
        if current != original:
            changes.append((relative_path, original, current))
    return changes


def end_turn(hook_input: dict) -> None:
    has_questions = review(hook_input)
    if not has_questions and os.path.isfile(open_turn_file(hook_input["session_id"])):
        os.remove(open_turn_file(hook_input["session_id"]))


def review(hook_input: dict) -> bool:
    """Whether the turn goes on, with questions of the reviewers."""
    session_id = hook_input["session_id"]
    baseline_state = load_baseline(session_id)
    if baseline_state is None:
        save_baseline(session_id, capture_baseline())
        return False
    review_round = read_round(session_id) if hook_input.get("stop_hook_active") else 0
    write_round(session_id, review_round)
    if review_round >= MAX_ROUNDS_PER_TURN:
        return False
    for repo in git_repos():
        if repo not in baseline_state["heads"]:
            baseline_state["heads"][repo] = starting_sha(repo)
    globs = rule_globs()
    pairs = []
    for relative_path, original, current in turn_changes(baseline_state, globs, own_copies(hook_input)):
        lines = changed_lines(original, current)
        rules = matching_rules(relative_path, globs) + (NEW_FILE_RULES if original is None else [])
        pairs.extend((rule, relative_path, current, lines) for rule in rules if lines)
        baseline_state["files"][relative_path] = current
    save_baseline(session_id, baseline_state)
    if not pairs:
        return False
    cli = resolve_cli()
    if not cli:
        print(json.dumps({"systemMessage": "Rule review skipped: the claude CLI was not found."}))
        return False
    agent_name, agent = load_agent()
    write_round(session_id, review_round + 1)  # before the reviewers, so that a message that arrives while they run starts the count again
    with ThreadPoolExecutor(max_workers=MAX_PARALLEL_REVIEWERS) as executor:
        results = list(executor.map(lambda pair: run_reviewer(cli, agent_name, agent, *pair), pairs))
    questions = [format_finding(relative_path, rule, finding) for (rule, relative_path, _, _), findings in zip(pairs, results) if findings
                 for finding in findings]
    failed = [f"{relative_path} × {rule}" for (rule, relative_path, _, _), findings in zip(pairs, results) if findings is None]
    failure_note = f"Rule review: {len(failed)} of {len(pairs)} reviewers gave no answer, so nobody checked: {', '.join(failed)}." if failed else ""
    if questions:
        reason = QUESTIONS_HEADER.format(model=agent["model"]) + "\n\n" + "\n".join(questions) + (f"\n\n{failure_note}" if failure_note else "")
        # context and not a block: of several blocks in one turn only the last counts, and the team component may drop it
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "Stop", "additionalContext": reason}}))
    elif failure_note:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "Stop", "additionalContext": failure_note}}))
    return bool(questions or failed)


def main() -> None:
    if os.environ.get("RULES_REVIEW_RUNNING"):
        return
    try:
        hook_input = json.load(sys.stdin)
    except ValueError:
        return
    {"baseline": baseline, "review": end_turn, "track-read": track_read, "require-rules": require_rules, "reset-rules": reset_rules}[sys.argv[1]](hook_input)


main()
