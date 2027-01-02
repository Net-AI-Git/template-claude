# memory

Keeps what happened in a project, for every chat: decisions, changes, handoffs, and Claude's built-in memory. Everything is in one folder at the project root, `_team/`.

## Use it in another project
1. Copy this whole folder to `.claude/skills/memory/` in the other project.
2. Open the project and approve the trust question if it appears.
3. Open a **new** chat. In a folder that was approved a moment ago, the first chat may start without the memory.

Nothing else is needed. The first chat creates `_team/`, and copies existing built-in memory into it without touching the originals. Claude's own notes go to the new folder from the second chat on. Python 3.9 or newer must be installed.

**Approval prompts:** in auto mode, records are written without a question. In other modes Claude Code asks before each one. To stop that, add this line to `permissions.allow` in `.claude/settings.local.json`: `"Bash(bash \"*/memory/bin/mem\" *)"`. The component never changes permissions by itself.

Do not copy `_team/`, `plans/` or `.claude/settings.local.json`: they belong to the project they were made in. Do not also install this component as a plugin at user level, or everything runs twice.

**Clean up what this replaces.** Two places for decisions drift apart:
- A skill named `init-memory` in the project's `.claude/skills/`: delete it.
- An instruction in the project's CLAUDE.md to write decisions somewhere else: change it to say that decisions are recorded with the `memory:record` skill.

## Update from a version before 0.5.0
The folder was named `_memory/` before. After the update everything goes on there, until you run this once in the project folder. Chats may stay open:

`bash .claude/skills/memory/bin/mem move`

1. **Before it,** make a backup of `_memory/` outside the project. The team needs a name (`team name <name>`), because its folder gets that name for good. Without a name nothing is moved, and the command says how to give one.
2. **It copies and compares every file.** Then the new folder counts, and what was written in the meantime is taken over. The old folder goes as it was to `tests/tmp/55/`. The path of the built-in memory in `.claude/settings.local.json` is changed too.
3. **It broke off, or a file was open in another program:** run the same command again, and it goes on where it stopped. When both folders hold a different version of a file, the one in the folder that counts stays. The command names the other one, which is kept in `tests/tmp/55/`.
4. **A chat from before the move** still knows the old path of its built-in memory. The `team` component refuses it there and names the new one. Without that component the chat goes on writing to `_memory/`, and the start of the next chat says that the command has to run again.

**Way back:** `bash .claude/skills/memory/bin/mem move --back`, and then the version from before. What was written since the move comes along. When `_team/` is damaged, take the backup instead: put it in the project folder as `_memory/`, move `_team/` out of the project, and install the version from before.

## Remove it
1. In `.claude/settings.local.json`, delete `autoMemoryDirectory`. Delete `plansDirectory` only when its value is `./plans` and nobody chose that on purpose.
2. Check that the file is still valid JSON: no comma after the last entry. When nothing is left in it, delete the file.
3. Delete this folder. `_team/` and `plans/` stay.

## What is where
| Place | Content | Written by |
|---|---|---|
| `_team/decisions`, `changes`, `handoffs` | One file per record, never edited. `team:` in the header is the team that wrote it, and only that team replaces or closes it | Chats, with the `memory:record` skill |
| `_team/teams/<team>/auto` | Claude's built-in memory | Claude |
| `_team/teams/<team>/local` | Last state of each chat, compaction summaries, reports of subagents | Automatic |
| `_team/here.txt` | The team of this computer, which is the name of its folder in `teams/`. A project that starts without a name gets the operating system: `linux`, `windows` or `mac`. It stays, also when the team gets another name later | Created once |
| `_team/format.json` | Structure version, and the language of the records, in one word | Created once; the language may be changed. Also the repository of the tasks, when it was named |
| `plans/<name>/<name>.md` | The document of one task: state, place in the queue, Issue. Everything else about the task sits beside it | Chats, the user, and the sync with GitHub |

`_team/` is kept out of the repository of the project. It can have a private one of its own.

## Keep it in a private repository
So that nothing is lost with the computer, and so that every computer that works on the project knows what the others recorded. Create an empty private repository for this project, named `<project>-team-memory`, where `<project>` is the name of the project folder. The command takes no other name for an empty repository, so that the memory never goes to that of another project. Then once in the project folder:

`bash .claude/skills/memory/bin/mem share https://github.com/owner/<project>-team-memory`

Spaces and other characters that GitHub does not take become one `-`, and a `-` at the start or the end is dropped: the folder `my shop` needs `my-shop-team-memory`, and `shop (1)` needs `shop-1-team-memory`. When the folder name has a letter outside A to Z, such as a Hebrew one, or nothing is left of it, choose the part before `-team-memory` yourself.

From then on, the end of every turn takes what the others pushed and pushes what changed here, in the background. The start of a new chat takes too, so that it knows what was recorded on another computer a moment ago. `share` without an address does it at once and says what is not there. It needs the `git` and `gh` programs, with `gh` logged in to an account that may write there.

- **The records of this team and its whole folder go up,** except the last answer of each chat and the files that control a run, such as a lock. Everybody who can read the repository can read the summaries of the chats.
- **Only a private repository.** GitHub is asked each time, before anything is taken and again right before a push. When the repository became public, nothing more goes in either direction, and one line says so.
- **Passwords and keys:** every changed file and its name are searched before the push. One with a hit stays here, and the rest goes up. The search knows the usual forms, such as `password: ...`, `DB_PASS=...`, a row of a table, and the keys that a service begins in a fixed way. When in doubt, a file stays here. It does not find a password in a sentence, a password below the heading of a table, one on the line after its name when it has no digit, a random string without a name beside it, one after the bare word `pass:` or after a dash, one in a less usual command, or anything inside a compressed file or base64. A file name is searched only for keys, not for passwords.
- **One repository for one project.** One that holds something else is refused, and so is the repository of the project itself. A copy of the project does not push until it has a repository of its own. After a project was moved, run the command again.
- **Records from before 0.6.5** do not say which team wrote them. `share` adds the line `team:` to each, once. Run it once after the update. Nothing else in them changes. One that the repository has already, under the same name, gets the team that it has there.
- **What is not there** is said once to the chat whose turn ended, and at the start of every chat until it is settled. Without a network the work goes on, and the next turn with a network brings all of it.

### A second computer
Each computer is a team with a name of its own, and its folder is `_team/teams/<name>/`. Only a name of a-z, 0-9, `-` and `_` works between computers. Two names that differ only in `-`, `_` or upper and lower case count as the same one, and the second is refused.

1. Install the same version of this component on every computer, and make a copy of each `_team/` outside the project.
2. On the computer that is connected already, run `bash .claude/skills/memory/bin/mem share` once. It writes the team into the records from before 0.6.5, and the others take no record without it.
3. On every computer, `_team/format.json` has to name the same repository of the tasks. When it does not, name it: `bash .claude/skills/memory/bin/mem repository https://github.com/owner/name`. This is how the component knows that it is the same project, so the project folder may have another name there. The name of the private repository has to end with `-team-memory`.
4. On the new computer: `bash .claude/skills/memory/bin/mem share <the same address>`.

- **Every file has one team that writes it.** A computer pushes its own records and its own folder, and nothing else. What you change in the folder of another team is lost with the next change that comes from there.
- **What is taken:** the records of the others, and the `.md` files in their folders. A record is taken only when it has the form that this component gives it. Anything else stays on GitHub, and one line says so. One file that cannot be taken keeps nothing else away.
- **A record that is here is never changed by another computer, and none is deleted on GitHub.** One that you delete here stays there and on the other computers.
- **The language of the records is shared:** `record_language`, one word. When two computers change it, the value on GitHub stays. A change that comes from another computer is said in one line.
- **The repository of the tasks is never changed from another computer,** because the tasks are published there. When another one named a new one, one line says so and brings the command. Only a computer that has named none takes the one from there, and says so.
- **A new chat waits less than 5 seconds for it,** also a chat after `/clear`. When it takes longer, or there is no network, the chat starts with what is here. What comes after that is there for the next chat, and what it has to know is said at the end of its next turn. A chat that is resumed or was compacted does not ask: the end of its turns does.
- **What runs in the background stops after 30 seconds,** with everything that it started. One line says so, and the next turn tries again. `share` by hand has no such limit: run it when a folder is very large.
- When two computers push at the same moment, the slower one tries again, and when that is not enough, its next turn does it.

**Get it back** when the folder of a team is lost: clone the repository into the project folder as `_team`. When the team had a name of its own, write it into `_team/here.txt`. Then run the command above.
**Stop it:** `git -C _team config --unset memory.address`. The files stay here, and what is on GitHub stays there. The command above starts it again.

## What it does by itself
At the start of a chat and after compaction it shows open handoffs, the latest decisions, and the open tasks in their order with the one that comes next. It never blocks a chat, and it says so when something failed.

## Tasks and GitHub
Every task has a folder in `plans/` with its document, `plans/<name>/<name>.md`, and an Issue with the same title, text and state in the repository that `origin` of the project folder points to. A state is a label on the Issue, such as `approved`. The first task creates the labels.

- Another document of the task, such as `design.md`, goes into the same folder and is no task. A document is a task only while it has the name of its folder, so rename both or neither.
- After an update from a version before 0.4.0, run `bash .claude/skills/memory/bin/mem folders` once, when no chat writes in a task. It moves each document from `plans/<name>.md` into its folder. Old records still name the old path.
- When the tasks are in another repository, or the project folder is no git repository, name it once on each computer: `bash .claude/skills/memory/bin/mem repository https://github.com/owner/name`. The name is kept in `_team/format.json`. Another computer that has named one keeps its own, because the tasks are published there. One that has named none takes this one, and says so.
- When Issues move to another repository, their documents get the new address and number at the next sync. Create the labels of the states and of the places (`order: 1` up to the last one in use) there **before** the move: GitHub drops a label that the new repository does not have. An Issue without a state comes in as `idea`, and one without a place goes to the end. A finished task keeps its closed Issue in the old repository.
- `new task` and `state` bring their own task in line. `next` and `bash .claude/skills/memory/bin/mem sync` do it for all tasks, take in Issues that you opened, and name tasks whose pull request (`pr:` in the document) was merged and that are still open.
- What changed on one side goes to the other. What changed on both is written on neither, and is reported at every sync until it is settled.
- The label `order: 2` is the place of an open task, on every computer that works with the same Issues. Only `next` writes it, for all open tasks. Every sync takes the places from GitHub, also one that someone changed there by hand. Only the order of the numbers counts: gaps stay until the next `next`, and an Issue without a place comes after those that have one.
- Without GitHub, `next` changes the order only in the documents, and says that the next sync takes back the one on GitHub. Two tasks with the same place are named at every sync until `next` settles them.
- It needs the `gh` program, logged in with an account that may write to the repository. Without it, or without a network, the tasks stay in `plans/` and one line says so.
- A name such as `@someone` in a task notifies nobody: in the Issue, an invisible character stands after the `@`.
- **A task is as public as the repository.** Owner, branch and comments are not copied.

## Known limits
- A git worktree of a project that does not track `.claude/` has no copy of this component. Records written there with the full command still reach the main folder.
- A nested project with its own `.claude/` needs its own copy of this component to connect its built-in memory. When the outer project is a git repository, the records of both go there. Otherwise the next line holds.
- A folder or a repository that lies inside a folder with a `_team/` counts as part of that outer project, unless the repository has a `_team/` or its own copy of this component in `.claude/skills/memory`. The folder of a task in `tests/tmp/` never counts as part of it: a trial there gets a memory only when it has a `_team/` of its own. `.claude` never gets one. Worktrees of a bare repository get a memory folder each.
- That an old note was not copied, because the new folder has other content under the same name, is said once. The old note stays in the old folder.
- Nothing can write a careful record right before an automatic compaction. That is why records are written at once.
