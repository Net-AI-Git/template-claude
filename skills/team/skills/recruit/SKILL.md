---
name: recruit
description: Opens the chats of the team. Creates the members that are missing, adds another member of a role, and wakes members that are asleep. Use when the team is set up for the first time, when a member does not appear in ListAgents, or when an approved task waits and every member of its role is busy.
---

# recruit

## Purpose
Every member is a permanent chat of its own, in its own tab. One command creates the chat, gives it its role and name, and opens the tab. Only Team Lead uses it.

## Procedure
### Step 1: who is missing
Compare the member list from the start of the chat with ListAgents.
- On the list, not in ListAgents: asleep. It keeps its role and its history.
- Not on the list: not created yet.
- Another member of a role that exists: ask the user first, and name the task that waits and the members that are busy. The name gets the next number, such as `AI Engineer 2`.

### Step 2: open
`<command>` is the one after `Command:` at the start of the chat. Run it as one plain command. It takes about a minute for nine members.

```bash
<command> open                             # creates every role that is not in the team yet
<command> open "QA" "AI Engineer 2"        # creates these, or wakes the ones that exist
```

### Step 3: check
Call ListAgents. Tell the user which members are up, and name the ones that are not.

## Gotchas
- The first time, VS Code asks the user whether the extension may open a link. Until they answer, no tab opens. Say so before you run it: choose Open, and mark that it should not ask again.
- The tabs open in the VS Code window that was used last. When it belongs to another project, an empty chat opens there with "Couldn't open that session here". The members exist all the same: ask the user to go to this project's window, and run `open` again with their names.
- A tab starts its chat when it is shown, so ListAgents may need half a minute.
- Without VS Code, or when the command fails: the user opens a chat and writes `Team role: <name>` as its first message. That line alone makes it a member.
- `/clear` may make a chat a stranger again. The same first line brings it back.
- The same name in another chat takes the place of the earlier one.
- All members run in the same permission mode as Team Lead. Otherwise messages may wait for approval.
