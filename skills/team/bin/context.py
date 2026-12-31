"""What each role and each side agent holds before its first task, what it sends, and what the Context Engineer used and saved. Standard library only.

It reads the transcripts that Claude Code 2.1.358 writes. The tokens of a request are measured. Those of one source are estimated from its characters."""
import json
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

AGENT = "team:context-engineer"
WRITE_5M, WRITE_1H, READ, OUTPUT = 1.25, 2, 0.05, 5  # against new input: https://platform.claude.com/docs/en/about-claude/pricing for Opus 5.6, 2026-12-31
WEEK = timedelta(days=7)
GREW = 1000  # tokens. Below that, and with the same version of Claude Code, a round has nothing to look at
LAST_ROUND = 4  # then the user hears whether the agent is worth it
ROWS = ('"assistant"', '"user"', '"attachment"', '"compact_boundary"', '"custom-title"')
LISTINGS = {"skill_listing": ("list of skills", "content"), "agent_listing_delta": ("list of agents", "addedLines"),
            "deferred_tools_delta": ("names of tools not loaded yet", "addedLines"),
            "mcp_instructions_delta": ("instructions of connected servers", "addedBlocks"), "output_style_instructions": ("output style", "style")}
BUILT_IN, OTHER_TOOLS = "tools built in", "tools of servers and mods"
CHAT_BEFORE = "\n## This chat before"  # from here on the digest of the memory component is about the work of this chat, and no source
WORK = "the work of this chat"


def size(value) -> int:
    return len(value) if isinstance(value, str) else len(json.dumps(value, ensure_ascii=False))


def time_of(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(timezone.utc)


def hook_source(text: str) -> str:
    role = re.match(r"# You are (.+?)(?: \d+)?(?:, at .+)?, in this project's team", text)
    return f"role text of {role[1]}" if role else "memory digest" if text.startswith("# Project memory") else "text of other hooks"


def sources_of(item: dict, root: Path) -> Counter:
    """The characters of each source in one attachment of an opening."""
    found, kind = Counter(), item["type"]
    if kind == "instructions":
        for file in item["files"]:
            found[file["path"].replace(root.as_posix() + "/", "").replace(Path.home().as_posix(), "~")] += size(file["content"])
    elif kind in ("hook_success", "hook_additional_context"):
        text, _, work = "".join(item["content"]).partition(CHAT_BEFORE)
        found.update({hook_source(text): len(text), WORK: len(work)})
    elif kind == "prompt_snapshot":
        found["system prompt"] += sum(map(size, item.get("systemPrompt") or []))
        for tool in item.get("tools") or []:
            found[OTHER_TOOLS if tool["name"].startswith("mcp__") else BUILT_IN] += size(tool)
    elif kind in LISTINGS:
        name, field = LISTINGS[kind]
        found[name] += size(item.get(field) or "")
    return +found


def add_request(run: dict, row: dict) -> None:
    usage, message = row["message"]["usage"], row["message"]["id"]
    written, hour = usage.get("cache_creation_input_tokens") or 0, (usage.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0
    tokens = {"new": usage.get("input_tokens") or 0, "read": usage.get("cache_read_input_tokens") or 0, "hour": hour, "minutes": written - hour,
              "output": usage.get("output_tokens") or 0}
    request = run["requests"].setdefault(message, {**tokens, "time": time_of(row["timestamp"]), "opening": run["openings"][-1]})
    request.update({kind: max(request[kind], count) for kind, count in tokens.items()})  # one answer is written in several rows
    run["openings"][-1]["prompt"] = run["openings"][-1]["prompt"] or prompt(request)


def add_sources(opening: dict, found: Counter) -> None:
    """Claude Code writes the tools of an opening after its first answer. Everything else that comes then belongs to the work."""
    if not opening["prompt"]:
        opening["sources"].update(found)
    elif BUILT_IN in found and BUILT_IN not in opening["sources"]:
        opening["sources"].update({source: count for source, count in found.items() if source in (BUILT_IN, OTHER_TOOLS)})


def read_run(path: Path, root: Path) -> dict:
    """One chat or one run of an agent. A new opening begins after each compaction, because Claude Code then sends all sources again."""
    run = {"title": "", "version": "", "requests": {}, "openings": [{"sources": Counter(), "prompt": 0}], "task": 0}
    with open(path, encoding="utf-8", errors="replace") as transcript:
        for line in transcript:
            if not any(kind in line for kind in ROWS):
                continue
            try:
                row = json.loads(line)
            except ValueError:  # the last line of a chat that is writing now
                continue
            opening = run["openings"][-1]
            run["version"] = row.get("version") or run["version"]
            if row["type"] == "assistant" and row["message"]["model"] != "<synthetic>":
                add_request(run, row)
            elif row.get("subtype") == "compact_boundary":
                run["openings"].append({"sources": Counter(), "prompt": 0})
            elif row["type"] == "custom-title":
                run["title"] = row.get("customTitle") or ""
            elif row["type"] == "user" and not run["requests"]:
                content = row["message"]["content"]
                run["task"] += len(content) if isinstance(content, str) else sum(len(block.get("text", "")) for block in content)  # an image has no characters
            elif row["type"] == "attachment":
                add_sources(opening, sources_of(row["attachment"], root))
    first = run["openings"][0]
    run["per_character"] = first["prompt"] / (sum(first["sources"].values()) + run["task"]) if BUILT_IN in first["sources"] else 0
    return run


def prompt(request: dict) -> int:
    return request["new"] + request["read"] + request["hour"] + request["minutes"]


def weighed(request: dict) -> float:
    return request["new"] + READ * request["read"] + WRITE_1H * request["hour"] + WRITE_5M * request["minutes"] + OUTPUT * request["output"]


def opening_weight(request: dict) -> float:
    """What one token of the opening counts in this request: it was read from the cache, or written."""
    fresh = prompt(request) - request["read"]
    if request["read"] >= request["opening"]["prompt"] or not fresh:
        return READ
    return (request["new"] + WRITE_1H * request["hour"] + WRITE_5M * request["minutes"]) / fresh


def requests_since(runs: list, since: datetime) -> list:
    return [(run, request) for run in runs for request in run["requests"].values() if request["time"] >= since]


def held(runs: list) -> tuple:
    """The sources of the newest opening that is complete, in characters, and the tokens for each character there."""
    for run in sorted(filter(lambda run: run["requests"], runs), key=lambda run: max(request["time"] for request in run["requests"].values()), reverse=True):
        for opening in reversed(run["openings"]):
            if BUILT_IN in opening["sources"] and run["per_character"]:
                return Counter({source: count for source, count in opening["sources"].items() if source != WORK}), run["per_character"]
    return Counter(), 0


def held_then(saved: dict, who: str, source: str) -> int:
    """Who is new since that round is compared with the largest that anybody held: a text that was there before did not grow."""
    if who in saved["held"]:
        return saved["held"][who].get(source, 0)
    return max((sources.get(source, 0) for sources in saved["held"].values()), default=0)


def growth(everybody: dict, last: dict) -> list:
    found = []
    for who, runs in everybody.items():
        sources, per_character = held(runs)
        for source, characters in sources.items():
            if (more := (characters - held_then(last, who, source)) * per_character) > GREW:
                found.append(f"- {who}: {source} +{more:,.0f}")
    return found


def numbers(everybody: dict, state: dict, since: datetime) -> list:
    version = version_of(everybody)
    lines = [f"Round {len(state['rounds']) + 1}. Claude Code {version}. Requests are counted since {since:%Y-%m-%d %H:%M} UTC."]
    for who, runs in everybody.items():
        sources, per_character = held(runs)
        recent = [prompt(request) for _, request in requests_since(runs, since)]
        sends = f"{sum(recent) / len(recent):,.0f} with each of {len(recent)} requests" if recent else "no request in this time"
        if not sources:
            lines.append(f"\n## {who}\nNo transcript shows what it holds; {sends}")
            continue
        lines += [f"\n## {who}\nHolds {sum(sources.values()) * per_character:,.0f} tokens before its first task; {sends}",
                  "; ".join(f"{source} {count * per_character:,.0f}" for source, count in sources.most_common())]
    if not state["rounds"]:
        return [*lines, "\nThis is the first round: go over everybody."]
    last = state["rounds"][-1]
    grew = growth(everybody, last)
    if version != last["version"]:
        grew.append(f"- Claude Code: {last['version']} in the last round, {version} now")
    return [*lines, "\n## New since the last round", *(grew or [f"Nothing: no source grew by more than {GREW:,} tokens, and the version is the same. Report the numbers and end."])]


def version_of(everybody: dict) -> str:
    return max((run["version"] for runs in everybody.values() for run in runs if run["version"]), default="", key=lambda text: [int(part) for part in re.findall(r"\d+", text)])


def saved_in_a_week(change: dict, everybody: dict, state: dict, now: datetime) -> tuple:
    """Weighed tokens, and the reason when they were not measured. A later change of the same source counts only what it took out itself."""
    source, installed = change["source"], time_of(change["installed"])
    before = next((saved for saved in reversed(state["rounds"]) if time_of(saved["time"]) < installed), None)
    if not before:
        return 0, "there is no round before it to compare with"
    if not any(source in sources for sources in before["held"].values()) and not any(source in held(runs)[0] for runs in everybody.values()):
        return 0, "nobody holds this source before a first task"
    later = min((other["installed"] for other in state["changes"] if other["source"] == source and time_of(other["installed"]) > installed), key=time_of, default=None)
    then = next((saved for saved in reversed(state["rounds"]) if time_of(saved["time"]) < time_of(later)), None) if later else None
    since = max(installed, now - WEEK)
    total = 0
    for who, runs in everybody.items():
        for run, request in requests_since(runs, since):
            holds = held_then(then, who, source) if then and request["time"] >= time_of(later) else request["opening"]["sources"][source]
            total += (held_then(before, who, source) - holds) * run["per_character"] * opening_weight(request)
    return total * (WEEK / max(now - since, timedelta(days=1))), ""


def balance(everybody: dict, runs_noted: list, state: dict, now: datetime) -> list:
    own = [run for run in everybody.get(AGENT, []) if run["requests"]]
    started = max((min(request["time"] for request in run["requests"].values()) for run in own), default=now)
    this_round = sum(weighed(request) for _, request in requests_since([*own, *runs_noted], started))
    count = sum(1 for note in state["runs"] if time_of(note["time"]) >= started)
    week = sum(weighed(request) for _, request in requests_since([*own, *runs_noted], now - WEEK))
    lines = ["## What the Context Engineer used and saved", f"In tokens weighed as new input: read from the cache {READ}, written {WRITE_5M} or {WRITE_1H}, output {OUTPUT}.",
             f"- This run so far, with {count} comparison runs and checks of them: {this_round:,.0f}", f"- It used in the last 7 days: {week:,.0f}"]
    total = 0
    for change in state["changes"]:
        saved, reason = saved_in_a_week(change, everybody, state, now)
        total += saved
        result = f"not measured, because {reason}" if reason else f"saves {max(saved, 0):,.0f} in a week" + (f", and costs {-saved:,.0f}" if saved <= -0.5 else "")
        lines.append(f"- Installed {change['installed'][:10]}, [{change['record']}] {change['source']}: {result}")
    lines.append(f"- All installed changes together save in a week: {total:,.0f}" if state["changes"] else "- No change is installed yet, so nothing is saved: 0")
    if len(state["rounds"]) >= LAST_ROUND:
        lines.append(f"- {len(state['rounds'])} rounds are done: Team Lead shows the user what it uses and what it saves in a week, and the user decides whether it stays.")
    return lines
