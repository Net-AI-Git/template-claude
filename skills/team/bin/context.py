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
LISTINGS = {"skill_listing": ("list of skills", "content"), "agent_listing_delta": ("list of agents", "addedLines"),
            "deferred_tools_delta": ("names of tools not loaded yet", "addedLines"),
            "mcp_instructions_delta": ("instructions of connected servers", "addedBlocks"), "output_style_instructions": ("output style", "style")}
BUILT_IN, OTHER_TOOLS = "tools built in", "tools of servers and mods"
CHAT_BEFORE = "\n## This chat before"  # from here on the digest of the memory component is about the work of this chat, and no source
WORK = "the work of this chat"
SYSTEM = "system prompt"
UNKNOWN = (AttributeError, KeyError, TypeError, ValueError)  # what a row of a form that nobody knows raises here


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
        found[SYSTEM] += sum(map(size, item.get("systemPrompt") or []))
        for tool in item.get("tools") or []:
            found[OTHER_TOOLS if tool["name"].startswith("mcp__") else BUILT_IN] += size(tool.get("schema") or tool)  # the schema is what is sent, and the rest says the same again
    elif kind in LISTINGS:
        name, field = LISTINGS[kind]
        found[name] += size(item[field])
    return +found


def add_request(run: dict, row: dict) -> None:
    usage, opening = row["message"]["usage"], run["openings"][-1]
    new, read, written, output = (int(usage.get(kind) or 0) for kind in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens"))
    hour = int((usage.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0)
    request = {"new": new, "read": read, "hour": hour, "minutes": written - hour, "output": output, "time": time_of(row["timestamp"]), "opening": opening}
    run["requests"][row["message"]["id"]] = request  # one answer is written in several rows, each with the same numbers
    if not opening["prompt"]:
        opening.update(prompt=prompt(request), time=request["time"])


def add_sources(opening: dict, found: Counter) -> None:
    """Claude Code writes the tools of an opening after its first answer. Everything else that comes then belongs to the work."""
    if not opening["prompt"]:
        opening["sources"].update(found)
    elif BUILT_IN in found and BUILT_IN not in opening["sources"]:
        opening["sources"].update({source: count for source, count in found.items() if source in (BUILT_IN, OTHER_TOOLS)})


def add_row(run: dict, row: dict, root: Path) -> None:
    run["version"] = str(row.get("version") or run["version"])
    if row["type"] == "assistant" and row["message"]["model"] != "<synthetic>":
        add_request(run, row)
    elif row.get("subtype") == "compact_boundary":
        run["openings"].append({"sources": Counter(), "prompt": 0})
    elif row["type"] == "user" and not run["requests"]:
        content = row["message"]["content"]
        run["task"] += len(content) if isinstance(content, str) else sum(len(block.get("text", "")) for block in content)  # an image has no characters
    elif row["type"] == "attachment":
        add_sources(run["openings"][-1], sources_of(row["attachment"], root))


def read_run(path: Path, root: Path) -> dict:
    """One chat or one run of an agent. A new opening begins after each compaction, because Claude Code then sends all sources again."""
    run = {"path": path, "unknown": 0, "version": "", "requests": {}, "openings": [{"sources": Counter(), "prompt": 0}], "task": 0}
    with open(path, encoding="utf-8", errors="replace") as transcript:
        for line in transcript:
            try:
                add_row(run, json.loads(line), root)
            except UNKNOWN:
                run["unknown"] += line.endswith("\n")  # without it, this is the last line of a chat that is writing now
    first = run["openings"][0]
    run["per_character"] = first["prompt"] / (sum(first["sources"].values()) + run["task"]) if BUILT_IN in first["sources"] else 0
    return run


def prompt(request: dict) -> int:
    return request["new"] + request["read"] + request["hour"] + request["minutes"]


def weighed(request: dict) -> float:
    return request["new"] + READ * request["read"] + WRITE_1H * request["hour"] + WRITE_5M * request["minutes"] + OUTPUT * request["output"]


def weight_of(source: str, request: dict) -> float:
    """What one token of this source counts in this request: it was read from the cache, or written. Tools and system prompt stand first, so they are read first."""
    fresh = prompt(request) - request["read"]
    if request["read"] >= request["opening"]["prompt"] or not fresh or (request["read"] and source in (BUILT_IN, OTHER_TOOLS, SYSTEM)):
        return READ
    return (request["new"] + WRITE_1H * request["hour"] + WRITE_5M * request["minutes"]) / fresh


def requests_since(runs: list, since: datetime) -> list:
    return [(run, request) for run in runs for request in run["requests"].values() if request["time"] >= since]


def is_complete(run: dict, opening: dict) -> bool:
    return BUILT_IN in opening["sources"] and run["per_character"] > 0


def held(runs: list) -> tuple:
    """The sources of the newest opening that is complete, in characters, and the tokens for each character there."""
    for run in sorted(filter(lambda run: run["requests"], runs), key=lambda run: max(request["time"] for request in run["requests"].values()), reverse=True):
        for opening in reversed(run["openings"]):
            if is_complete(run, opening):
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


def shown(before, since) -> int:
    """The characters that a change took out, as far as every opening since then shows it. Below zero it added some."""
    return min(before) - max(since) if max(since) < min(before) else min(0, max(before) - min(since))


def saved_in_a_week(change: dict, everybody: dict, state: dict, now: datetime) -> tuple:
    """Weighed tokens, and the reason when they were not measured. `everybody` are those whom the change concerns, and only their openings since the install count.
    When it is not clear, the lower number holds."""
    source, installed = change["source"], change["installed"]
    before = next((saved["held"] for saved in reversed(state["rounds"]) if saved["time"] < installed), None)
    if not before:
        return 0, "there is no round before it to compare with"
    before = {who: sources for who, sources in before.items() if who in everybody}
    if not any(source in sources for sources in before.values()) and not any(source in held(runs)[0] for runs in everybody.values()):
        return 0, "nobody holds this source before a first task"
    since = max(time_of(installed), now - WEEK)
    seen = {who: [(run["per_character"] * weight_of(source, request), request["opening"]) for run, request in requests_since(runs, since)
                  if is_complete(run, request["opening"]) and request["opening"]["time"] >= time_of(installed)] for who, runs in everybody.items()}
    all_before = [sources[source] for sources in before.values() if source in sources]
    if not all_before and any(opening["sources"][source] for who in before for _, opening in seen[who]):
        all_before = [0]  # somebody who was there before holds it now, so it is new and not only its holder
    all_since = [opening["sources"][source] for requests in seen.values() for _, opening in requests if opening["sources"][source]]
    without = {id(opening) for who, sources in before.items() if source in sources for _, opening in seen[who]}
    is_gone = not all_since and len(without) > 1  # a single one may only have missed it
    total = 0
    for who, requests in seen.items():
        known = before.get(who, {}).get(source)
        counted = [(weight, opening["sources"][source]) for weight, opening in requests if opening["sources"][source] or (is_gone and known)]
        if counted and all_before:
            taken = shown([known], [size for _, size in counted]) if known else shown(all_before, all_since)
            total += taken * sum(weight for weight, _ in counted)
    return total * (WEEK / max(now - since, timedelta(days=1))), ""


def balance(everybody: dict, runs_noted: list, state: dict, now: datetime) -> list:
    own = [run for run in everybody.get(AGENT, []) if run["requests"]]
    counted = list({run["path"]: run for run in [*own, *runs_noted]}.values())
    started = max((min(request["time"] for request in run["requests"].values()) for run in own), default=now)
    this_round = sum(weighed(request) for _, request in requests_since(counted, started))
    week = sum(weighed(request) for _, request in requests_since(counted, now - WEEK))
    lines = ["## What the Context Engineer used and saved", f"In tokens weighed as new input: read from the cache {READ}, written {WRITE_5M} or {WRITE_1H}, output {OUTPUT}.",
             f"- This run so far, with its comparison runs and the checks of them: {this_round:,.0f}", f"- It used in the last 7 days: {week:,.0f}"]
    total, measured = 0, {}  # whom an earlier change of the same source already counts, with its record
    for change in state["changes"]:
        concerned = [(change["source"], who) for who in change["who"] or everybody if who in everybody]
        left = [key for key in concerned if key not in measured]
        saved, reason = saved_in_a_week(change, {who: everybody[who] for _, who in left or concerned}, state, now)
        if reason:
            result = f"not measured, because {reason}"
        elif not left:
            result = f"counted in the line of [{measured[concerned[0]]}], the first change of this source"
        else:
            measured.update(dict.fromkeys(left, change["record"]))
            total += saved
            result = f"saves {saved:,.0f} in a week"
        lines.append(f"- Installed {change['installed'][:10]}, [{change['record']}] {change['source']}{' for ' if change['who'] else ''}{', '.join(change['who'])}: {result}")
    lines.append(f"- All installed changes together save in a week: {total:,.0f}" if state["changes"] else "- No change is installed yet, so nothing is saved: 0")
    return lines


def notes(runs: list, damaged: list) -> list:
    """The transcripts of which a part was left out. One of them must not take the numbers from everybody."""
    return [*(f"- {path.name}: {rows} rows of an unknown form were left out" for path, rows in sorted({run["path"]: run["unknown"] for run in runs}.items()) if rows),
            *(f"- {path.name}: it does not say which agent this is, so its run was left out" for path in damaged)]
