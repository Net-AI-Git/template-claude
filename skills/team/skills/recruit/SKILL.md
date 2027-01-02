---
name: recruit
description: Opens the chats of the team. Creates the members that are missing, adds another member of a role, and wakes members that are asleep. Use when the team is set up for the first time, when a member does not appear in ListAgents, or when an approved task waits and every member of its role is busy.
---

# recruit

## Purpose
Every member is a permanent chat of its own, in its own tab. One command creates the chat, gives it its role and name, opens the tab, and waits until the chat is up. Only Team Lead uses it.

## Procedure
### Step 1: who is missing
Compare the members with ListAgents. `<command> roster` lists them as they are now. `<command>` is the one after `Command:` at the start of the chat.
- Compare the whole name, with the project. The same role with another project behind it is a member of another team, and does not count.
- On the list, and not in ListAgents or there only as `Remote Control`: asleep. It keeps its role and its history. Only an `interactive` row is a chat that is up on this computer.
- Not on the list: not created yet. QA, Memory and Docs, and Customer are agents that you start, and no chats. When a chat of theirs is still open, the user can close it.
- Another member of a role that exists: open one when an approved task waits and every member of that role is busy or gets no work any more, at any hour and without asking the user. The name gets the next number, such as `AI Engineer 2`.

### Step 2: open
Tell the user to stay in this window until you are done, and run it at once, without waiting for an answer. Run it as one plain command, in the background: a whole team takes about five minutes, one tab after the other.

```bash
<command> open                             # creates every role that is not in the team yet
<command> open "Security" "AI Engineer 2"  # creates these, or wakes the ones that exist
```

It prints a line for each member that is up, and stops at the first tab that gives no sign. Find out why with ListAgents and the gotchas below, then run `open` with the names it says are still to open. Leave out a name that ListAgents already shows.

### Step 3: tell the user
Say which members are up. After a first setup, or when a member was added, explain how to put the chats in one group. Only the user can do that, and it stays that way from then on:
1. In the list of sessions, click the first member. Hold Ctrl (Cmd on a Mac) and click each of the others.
2. Right-click one of them, and choose the new group. In some versions it is under "Move to Group".
3. Give it a name.

## Gotchas
- "No room for another member at work": the computer is short of memory or processor, and `open` stopped before the members it names. Do not ask the user. Run `<command> room --wait` in the background, and `open` with those names when it ends with room. When it says that its limit is over, say in one line which members wait and since when, open nobody, and run it again.
- "its chat has no role text": Claude Code cancelled a hook, mostly because the computer is loaded. The member is in the team, and gets its role with its next message, before it works. Tell the user which one it is. There is no need to open it again.
- The first time, VS Code asks the user whether the extension may open a link. Until they answer, no tab opens. Say so before you run it: choose Open, and mark that it should not ask again.
- The tabs open in the VS Code window that was used last. On Windows, when more than one is open, the window of this project comes to the front by itself before each tab. When it does not, no tab opens: `open` says which window the user should go to, and goes on by itself when they are there. Nothing tells you, so look at the output of `open` after about a minute. After 10 minutes it ends and names the members that are still to open.
- On a Mac and on Linux no window is brought to the front. When the one used last belongs to another project, an empty chat opens there with "Couldn't open that session here". The members exist all the same: ask the user to go to the window of this project, and run `open` again with their names.
- A tab starts its chat only while it is shown. That is why the tabs open one by one, and why another tab in front stops them.
- Without VS Code, or when the command fails: the user opens a chat and writes `Team role: <name>` as its first message. That line alone makes it a member.
- `/clear` may make a chat a stranger again. The same first line brings it back.
- The same name in another chat takes the place of the earlier one.
- `<command> language <language>` changes the language that every chat of the team writes in. `open` does not work before it is set.
- A new member starts in the permission mode of the settings. When it differs from yours, messages may wait for approval: ask the user to set the same mode in that tab.
