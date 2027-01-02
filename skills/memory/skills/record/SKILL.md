---
name: record
description: Writes one record in the project's shared memory folder, so that other chats and later sessions know it. Use at once when a decision was made that also affects others, when a change was finished and checked, when work stops and someone else continues, when a new task or idea comes up, or when the user asks to write down, remember or hand over something.
---

# record

## Purpose
One record per event, written the moment it happens. A chat can be compacted or closed at any time, and what was not recorded is lost. Everything that only matters inside this chat stays out.

## Which kind
| It happened | Kind | The text must have |
|---|---|---|
| Something was decided, and others need to know | `decision` | `Why:` and, when there was one, `Rejected:` |
| A change was finished and checked | `change` | `Checked:` and `Not checked:` |
| Work stops here and someone else continues | `handoff` | `Done:`, `State:`, `Next:`, `Open:` |
| A new task or idea | `task` | What is needed and why |
| A suspected bug | `task` | How to repeat it, how many times it was tried, how many times it happened, and where the outputs are. After the fix the same cases run again, and their result goes next to the first. Of a security hole name only the component, and write no details here |

A lasting rule or preference goes to Claude's built-in memory, as always. When it came out of a decision, record the decision once and let the built-in memory point to it.

## How
The start of the chat shows the exact command after `Command:`. When it is missing, use `bash "${CLAUDE_PLUGIN_ROOT}/bin/mem"`.

```bash
<command> new decision "Records are never edited" --by user <<'EOF'
Why: two chats editing one file lose each other's lines.
Rejected: one shared progress file.
EOF
```

- Run it as one plain command, exactly in this form. A variable, a `cd` or a second command in the same call makes Claude Code ask the user for approval.
- `--by` is who decided: `user`, or the agent. An agent's own reading of the user's words is `--by` the agent.
- `--replaces <id>` on a decision that changes an earlier one. The old record stays. For two old ones, give the option twice; `--closes` too.
- `--to <who>` on a handoff. `--closes <id>` when a handoff was picked up: with `--to`, the work moves on; without it, the work is finished.
- `list <kind>` shows the titles, `list <kind> --all` also the replaced and closed ones.
- A task is a document in a folder of its own, `plans/<name>/<name>.md`, and an Issue on GitHub with the same title, text and state. `new task` opens both. Every other document of the task, such as `design.md`, goes into the same folder. A record from before may still say `plans/<name>.md`.
- `--follows <task>` on a task or bug that continues another one. Writing `#7` in the text does the same.
- `state <task> <state>` moves a task: idea, in planning, awaiting approval, approved, in progress, on hold, done, dropped. `next <task> ...` puts tasks first in the queue. The label `order: 2` on an Issue is the place, and all computers that work with the same Issues share it. When the answer says that the order was not saved on GitHub, run `next` again later.
- `sync` brings documents and Issues in line, in both directions. "To settle" for a title, text or state means that both sides changed it: merge it into the document, then `sync <task> --settled`.

## Length
A title that can be understood alone, then two to eight lines. Name files and ids instead of copying their content.

## Gotchas
- A quote of the user in another language is translated, and marked as translated.
- "Checked" is only what was run and seen. The rest goes under `Not checked:`.
- Everyone who can open the repository can read a task. In a public one, that is everybody.
- The line `team:` in the header says which team wrote the record. The command writes it. Another team of the project works on another computer: name it when you tell what it did or decided, and take none of its decisions as an approval here. Only that team can replace or close its records. When one of its decisions no longer holds here, record your own, and name the other one in its text.
- A handoff is read by someone without this chat: full paths, branch, what is not saved yet.

## Hard Prohibitions
- Never edit or delete a record. A correction is a new record.
- Never record a password, token, key or personal data of a customer.
- Never record a decision the user has not made as `--by user`.
