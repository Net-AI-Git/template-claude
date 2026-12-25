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
- `--replaces <id>` on a decision that changes an earlier one. The old record stays.
- `--to <who>` on a handoff. `--closes <id>` when a handoff was picked up: with `--to`, the work moves on; without it, the work is finished.
- `list <kind>` shows the titles, `list <kind> --all` also the replaced and closed ones.
- A task is a plan document in the plans folder. Its `state:` line is edited there: idea, in planning, awaiting approval, approved, in progress, on hold, done, dropped.

## Length
A title that can be understood alone, then two to eight lines. Name files and ids instead of copying their content.

## Gotchas
- A quote of the user in another language is translated, and marked as translated.
- "Checked" is only what was run and seen. The rest goes under `Not checked:`.
- A handoff is read by someone without this chat: full paths, branch, what is not saved yet.

## Hard Prohibitions
- Never edit or delete a record. A correction is a new record.
- Never record a password, token, key or personal data of a customer.
- Never record a decision the user has not made as `--by user`.
