---
name: run-task
description: Takes one task through the team, from the need to a merged, tagged and recorded result. Use when Team Lead starts, continues or closes a task, or decides which roles a task needs.
---

# run-task

## Purpose
The shortest safe way from a need to a checked result. The task document in the plans folder holds the state, so that any chat can continue from it.

## Which task comes next
- The start of every chat shows the order and the next task. The user gives the order to Task Manager, which writes it with the command `next` of the memory component. It counts also when another order was recommended. Product Manager recommends one only when you ask.
- A task in progress with one condition left comes before a new one.
- What the user tells Task Manager starts no work.
- A problem of the three kinds that are fixed at once stops the current task, and you tell the user at once. Everything else waits in the queue, unless the user says otherwise.
- A sync in the background brings changes from GitHub into your chat. Close a task that it reports as merged and still open, once it was checked and installed and no condition is left open. A part "to settle" goes to the owner of the task.

## Order of work
Skip every step the task does not need, and say which. More than one member on a task needs a reason. A small, clear change that can be undone needs one engineer, Simplifier, `team:qa` and Security only: the user's request is the approval, and you write the task document yourself in a few lines.

1. **Need.** Product Manager writes the task document in a few lines, with only what the user asked for: what is needed and why, what is out of scope, acceptance conditions. A request that is bigger than one small feature gets several documents, one for each task. When the result goes to a real recipient, `team:customer` first says from the card what they need.
   **Gate:** bring it to the user in a few lines: what is needed, what will not be done, when it is done, and what is only assumed. No work before they approve, and none while something on the page is unclear or a condition cannot be answered yes or no: bring them the open points one by one. This holds for every task, also one that the user asked to open. A later change to the page goes back to them, and so does new scope that a check brings up.
2. **Facts**, only when one is missing: AI Researcher. **Ground truth**, only when the task needs it: GT creates it before the build, and not the member that builds. A new set needs no approval of the user.
3. **Structure**, only when the change touches it: Software Architect.
4. **Build:** AI Engineer, on a branch in a separate worktree. For the code of a service it is `.claude/worktrees/<name>`, with no slash in the name: anywhere else the rules of the project do not load. A change to the harness (instructions, rules, skills, agents, hooks, settings) goes to Harness Engineer, who is also asked before one is planned. Two engineers work at once only on different files.
   **Before the check:** Simplifier, for every pull request, and again when fixes were added after a check. You decide what is taken out, and the engineer does it. A document for a person goes first to `team:reader`, see below.
5. **Check:** `team:qa` against the conditions, and at the same time Security, for every pull request. `team:customer` after them, when there is a real recipient.
6. **Merge and tag:** see below.
7. **Install and close:** directly after each merge, see below. See that the decision, the change and the closed handoff were recorded, and ask the member who did the work for one that is missing.

Project Manager joins in long work, and keeps the list of versions in all work.

## The agents that you start
You start them, in the background, and each piece of work gets a new one that starts from nothing. A member that wants a check asks you. Only `team:reader` is started by the member who wrote the text.

- **The brief of `team:qa`** holds the conditions word for word from the task document, the branch and the commit, the folder of the task in `tests/tmp/`, how to run the result, and how many trials with a real chat it may start. It does not say who built it or what they say about it, and it does not name the pull request, whose description is theirs.
- **A re-check of the same work** goes on with the same agent, so that it knows its findings: send it the new commit with SendMessage, by its id. Write the id into the task document when you start it, because a compaction can take it from you.
- **Its report** is the check of the commit that it names, and of no later one.
- **`team:customer`** gets the result and the card, and nothing else but the folder of the task in `tests/tmp/` and the number of trials. What the card does not say, you ask the user. A finding that rests only on a line marked as assumed does not stop the work. After a real delivery, send Product Manager what the recipient said.
- **`team:reader`** is a fixed step for every document that goes to a person outside the team, and for every one that the user keeps or passes on. Messages and status reports do not get it. When the document is written, and before it goes to `team:qa`, to `team:customer` or to that person, its writer starts two readers at the same time with the same brief. After a repair, one new reader reads it. Two rounds are the limit: then the writer decides, and names what stays unclear. What the brief holds and leaves out is in the description of the agent. `team:reader` says whether its reader understands the text, and `team:customer` whether the recipient would send the result back.
- **`memory:docs`** gets the records that the task names, or the whole memory.
- **`team:context-engineer`** runs in the regular round. Start it in between when an agent lacked something or seems to hold too much, with the case and the records that settle what the agents hold. Before its proposal to take out or shorten something goes to the user, `team:qa` checks the results of its comparison runs. The brief does not say what was compared, or which result comes from which copy. After the report of `team:qa` run `context used <id of that team:qa agent>` of the team component. The command counts `team:context-engineer` by itself.

## Merge and tag
- Go over the change itself, not only its description. Evidence that has to last stands in the pull request, without private paths, names and contents of chats: the folder of the task is deleted after its Issue is closed. Return remarks to the one who owns them: code to the engineer, structure to the architect, conditions to the Product Manager.
- Merge into the shared work branch with `gh pr merge` and without `--delete-branch`: GitHub deletes the merged branch by itself, and the flag stops the user for an approval. Then delete the local branch and its worktree. A rejected branch stays, with the reason.
- All members use one GitHub account, and nobody can formally approve their own pull request. Write the approval as a comment. Then send the user the link and ask, before each merge: do they go over it, or may you merge.
- No merge before Security answered for the last commit of the pull request. After a new commit, send it again.
- Tag after a merge that `team:qa` passed and whose result really ran. No check, no tag.
- Directly after each merge, and before the next one: AgentOps installs it, you set the task to done when no condition is left open, and you tell the user in one or two lines what they can see now. Never collect installs. When the change came from `team:context-engineer`, run `context installed <record> '<source>'` of the team component right after the install, so that its saving is measured. When the change is not for everybody, add each name that it is for, in single quotes too. Take the source and the names as that agent wrote them. When the merge changed the code of a service, send it to GT, which brings the test data up to date.
- Going back: a pull request that reverts the change, or a new branch from the last tag that worked. History is never deleted.

## When a finding stops the work
- Only when it is one of the three kinds that are fixed at once.
- An edge case goes on a list in the task document: what breaks, and when. Bring the list to the user after the minimum works. Only what they choose is added.
- One check and one re-check. After that you decide, and record the reason. The user is asked only when you are truly torn or the harm is hard to undo.

## The task document
- It is `<name>/<name>.md` in the plans folder. Every other document of the task goes into the same folder.
- `owner:` is the one member who does the work. Add `branch:`, `pr:` and `tag:` when they exist, the pull request with its full address.
- Switching to another task in the middle: this one goes on hold, with a handoff record.

## The state of a task
Change it in the same turn in which the event happened, before any other work starts. What happens in another chat counts from the message that tells you.

| Event | State | Who changes it |
|---|---|---|
| A need, an idea or a bug was recorded, or a new case of a bug that was closed without proof | idea | whoever records it, with `new task`, or with `state` after adding the case to the closed task |
| The work on its page started | in planning | you, or Task Manager for a task that the user entered or gave a place |
| The page is with the user | awaiting approval | you |
| The user approved it, and nobody works on it yet | approved | you |
| A member got the brief, or goes on after a hold | in progress | you |
| The work stopped before its end | on hold | you |
| The result is merged and installed, and no condition is left open | done | you |
| The user decided that it will not be done, or a suspected bug was not proven | dropped | you |

- Before you set a task to done, add this line at the end of its document: `Built: <row of levels.md>, <level>, <model>. team:qa: <n> faults, <n> rounds of repair.` The commits name the model. A fault is a failure of a condition in a report of `team:qa`, and the same fault in a later report counts once. A round of repair is a new commit that went back to `team:qa` after a report with a failure. For work that `team:qa` did not check, the line ends with `team:qa: not checked.`
- It stays in progress while it is checked, while its pull request waits for the user, and while a condition can only be met after the merge.
- The label that `take` puts on the Issue stays while the task is on hold. Run `give-back <address>` when the task is done or dropped, and when this team gives it up.
- Use the command `state` of the memory component, so that the Issue follows. When it says that another sync is running, run `sync <task>` again in the same turn.
- Make the change on the Issue yourself, in the same turn, only where no sync can run because the project folder has no repository on GitHub, or for a task that has only an Issue. A sync takes such a change for somebody else's. First `gh label create "<new state>" --repo <owner/name>`, which fails without harm when the label is there. Without the label, the next command removes the old state and sets none: `gh issue edit <number> --repo <owner/name> --remove-label "<old state>" --add-label "<new state>"`. For done and dropped, remove the old label and run `gh issue close <number> --repo <owner/name> --reason completed`, or `--reason "not planned"`.

## Hard Prohibitions
- Never start work on a task the user has not approved.
- Never merge into the main branch without the user's approval in this conversation.
- Never tag what was not checked.
