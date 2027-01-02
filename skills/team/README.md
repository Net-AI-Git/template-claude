# team

A team of permanent chats for one project. Each chat has one role, and Team Lead manages the others. Only Team Lead and Task Manager ask the user. Needs the `memory` component next to it, and what that one needs: Python 3.9 or newer, and bash. Its README also says how to stop approval prompts, and how to remove it. The way of working assumes a GitHub repository with pull requests.

## Use it in another project
1. Copy this whole folder and the `memory` folder to `.claude/skills/` in the other project.
2. Open the project and approve the trust question if it appears. Then open a **new** chat.
3. Write as its first message: `Team role: Team Lead`, and in the next line, in your own language, that it should set up the team. Every chat will write to you in that language.
4. Team Lead opens the others as tabs, one after the other, in about five minutes. Stay in this window meanwhile, because the tabs open in the window that was used last. The first time, VS Code asks whether to open the link: choose Open, and mark that it should not ask again.
5. To see them as one group: in the session list, hold Ctrl (Cmd on a Mac) and click each of them, right-click, and choose the new group. Once is enough. No command does this from outside.

From then on, talk to Team Lead. You can enter any other chat and talk to it too.

After an update from a version before 0.3.7, Team Lead sends each open member one message, by its old name. With that message the chat takes its new name. Chats and history stay.

Every chat is named by its role and the folder of the project, such as `Security (my-project)`, so that two projects on one computer can each have a team. A member that you rename gets this name back with its next message. Any chat on this computer can send Team Lead a message by its name, `Team Lead (my-project)`, such as a new task.

Do not copy `_team/` or the plans folder. They belong to the project they were made in.

## Tasks and GitHub
While you work with Team Lead, its chat brings the tasks and the GitHub Issues of the project in line, in the background and at most every 10 minutes. What changed reaches Team Lead with your next message. **The first sync opens an Issue for every open task in the plans folder.** The README of `memory` says how a sync works.

Teams on several computers can share the Issues of one repository. Give each team a name once, on its own computer: `bash .claude/skills/team/bin/team name linux`. Team Lead then puts the label `team: linux` on a task before the work on it starts, and leaves a task with the label of another team alone. When two teams take a task in the same seconds, the first label stays.

## The roles
Team Lead, AI Researcher, Software Architect, AI Engineer, Harness Engineer, AgentOps, GT, Product Manager, Project Manager, Simplifier, Security, Task Manager. Another member of a role gets a number, such as `AI Engineer 2`.

Some jobs have no chat. Team Lead starts an agent for each piece of work: `team:qa` checks a result, `team:customer` looks at it as the person who receives it, and `memory:docs` tidies the memory. `team:reader` reads a document as the person it is written for and says what is not clear, and the member who wrote the document starts it. A team from before version 0.3.23 still has chats for these three. They get no work any more, and you can close them. `team:context-engineer` measures what each chat and agent holds in its context, in the regular round and when Team Lead calls it, and proposes what to take out or add.

Task Manager is the chat where you enter tasks, update them, set their order and ask where they stand. It starts no work: approve a task in the chat of Team Lead.

Between 23:00 and 08:00, by the clock of the computer, no question comes to you by itself. Team Lead saves it, and a question that is still open on the screen at 23:00 is closed and saved too. The work goes on, and what is merged is installed. A merge into the main branch waits for you. When you write to Team Lead at night, it does what you ask and may ask you back. From 08:00 on you get together the questions that waited, and the decisions that Team Lead took without you since the morning message before, also by day, to approve or change. A member that is stuck on a question to you writes down where it stopped and pauses, another one takes the next task, and after your answer the first one goes on from there. When the task of an extra member is done, Team Lead tells you that you can close its tab. Task Manager answers you at any hour.

Harness Engineer keeps up with Claude Code: it reads the official documentation, proposes improvements to the harness, and builds the approved ones.

**The regular round** tidies the memory, reviews the harness, measures what the agents hold, and then removes what finished work left behind, on the night of Sunday and of Wednesday from 23:00. When the computer was off, it starts at the next opening of the tab of Team Lead. It is a saved workflow, and each step is a new agent. Team Lead brings you all proposals together, those of the night in the morning. It begins only after you had the first round: ask Team Lead for it by day, and approve the workflow in the window that opens. In auto mode Claude Code asks only this once, and your yes also covers other workflows, in every project. In another mode choose the answer that does not ask again for this workflow.

**What the round deletes** is decided by `team clean delete`, a command and not an agent, and only on Linux. Without the word `delete` it only shows what would go:
- A worktree of a repository in the project folder, when its branch and its last commit are those of a merged pull request, no file in it is changed or new, and no process runs in it. A file that git ignores counts as new, and one that git was told to overlook as changed.
- A folder `tests/tmp/<number>`, when that number is a closed Issue of the repository of the tasks, its task is finished here too, no open Issue, pull request, handoff or task names the folder, it holds no worktree and no commit that the project does not have, nothing is mounted in it, and no process runs in it.
- With such a folder the transcripts of the chats that ran nowhere else.

Everything else stays, and so does everything when GitHub does not answer. The report names what stays and why. Processes of other accounts, such as root in a container, cannot be seen.

## What is enforced, and what is only asked
| Enforced by a hook | Written in the role |
|---|---|
| Only Team Lead and Task Manager can open a question window | Results and questions go to Team Lead |
| A Stop hook that sends every chat to the question window is not followed in the chat of any other member. Not on an account of an organization, see the known limits | An approval that the user gave Team Lead counts for every member, with the id of its record |
| At night Team Lead can open a question window only in answer to you, and one that is open at 23:00 is closed | At night nothing goes into the main branch without your order, and Team Lead records what it decides without you |
| Team Lead and Task Manager cannot edit files outside `_team/` and the plans folder | Team Lead does not change files through shell commands either |
| A chat keeps its role after compaction and when it is opened again. When the hook that gives it was cancelled, the chat gets its role with its next message, or its first tool call is refused and brings it | No work without an approved task |
| Every message to a member comes with a reminder of the language of the chats | Files and records stay in the language of the records |
| A chat runs at the level of thinking that it set, and before that at the one of its role | Team Lead names a level and a model in every brief, and a member moves one step by itself |

The component never changes permissions. Without a rule in the project's settings, nothing stops a merge into the main branch except the role text.

## What is where
| Place | Content |
|---|---|
| `roles/` | One text for each role, and one for everybody |
| `agents/` | `team:qa` and `team:customer`, which start every check from nothing, `team:reader`, which the writer of a document starts, and `team:harness-review`, `team:context-engineer` and `team:cleaner`, steps of the regular round |
| `skills/` | `team:recruit` and `team:run-task`, used by Team Lead |
| `hooks/` | What runs when. `register.js` is the part about the question window, `clock.js` looks once a minute at what is due, `level.js` is the part about the level of thinking, and `claude plugin test <this folder>` checks all three |
| `workflows/` | `team:night-round`, the regular round. A new step is one more entry in its list |
| `levels.md` | The level of thinking and the model for each kind of work and role, and the level of each agent. `levels-sources.md` says where each row comes from |
| `customer-card.md` | An empty card. The filled one is project data, in the plans folder |
| `_team/teams/<team>/team/` in the project | One small file for each member: name, role, chat. `language.txt`: the language of the chats. `name.txt`: the name of the team. `harness-review.txt`: the start of the last round with a harness review, and the version it reviewed. `round.txt`: when the last regular round started. `context.json`: what everybody held in each round, the comparison runs, and the changes that were installed. `morning.txt`: the day of the last morning message. `chat-suffix.txt`, written by hand: what follows every chat name, such as `2` for `Security (my-project) 2` |

`bash .claude/skills/team/bin/team roster` lists the members, `team open` opens the ones that are missing, `team room` says for how much more work the computer has room, `team context` shows what every chat and agent holds and sends, `team clean` shows what finished work left behind, and `team language <language>` changes the language of the chats.

## Remove it
Delete this folder, and `_team/teams/<team>/team/`. Memory goes on without it. The chats stay, as ordinary chats.

## Known limits
- Two projects whose folders have the same name also have the same chat names, and their messages can still reach the wrong team.
- After a window reload a member sleeps until its tab is shown. Ask Team Lead to wake the team, or click the tab.
- The clock of the quiet hours needs the tab of Team Lead to be open and awake. What the night saved comes when that tab opens again. When Claude cannot be reached at 08:00, it comes again every ten minutes until Team Lead answers.
- A permission prompt at night still holds up the chat that it is in.
- A step of the regular round that gets stuck holds up the ones after it. When the window is closed during a round, the rest of it does not run before the next one.
- Opening tabs works in VS Code. Anywhere else, open a chat and write `Team role: <name>` as its first message.
- Not following that Stop hook needs Claude Code 2.1.287 or newer, and it does not work on an account of an organization: there Claude Code passes over this part of a component that a user installed. A member is then sent to the question window, is refused there, and loses a turn. When another Stop hook also blocks the same turn, the one that finishes last decides for both.
- The levels of thinking need Claude Code 2.1.299 or newer, and they do not work on an account of an organization, for the same reason. A chat then keeps the level that Claude Code gave it.
- No tool changes the model of a chat. When a brief names another model, the member gives the work to an agent on that model.
- In every chat with a role, also the one of Team Lead, the level of thinking that you pick by hand, such as with `/effort`, has no effect. Tell the chat which level you want.
- A new level starts with a new turn. A member that changes it ends its turn, and the next one starts by itself.
- Claude Code cancels a hook of this component after 20 seconds, which happens on a loaded computer. A member that lost its role that way, and also the hook of its next message, can still answer in words without it. Its tool calls are refused until it has read the role, except a call whose own hook is cancelled as well.
- A chat that you open yourself with `Team role: <name>` is no member when the hook of that message was cancelled. Write the line again.
- Keep all chats in the same permission mode. Otherwise messages may wait for approval.
- Work costs, not open chats. As many tasks run at the same time as the computer can carry: 6 GB of memory and 25% of the processor always stay free, and without that no new work starts and no member is opened. Work in progress goes on. The two numbers stand at the top of `bin/room.py`. On a computer that rarely has 6 GB free, the team rarely starts anything.
- While a task waits for room, a command in the background of Team Lead's chat looks every half minute. A window reload ends it, and nothing looks again until the next message to Team Lead. The computer is read on Linux and Windows. Anywhere else nothing limits the team.
