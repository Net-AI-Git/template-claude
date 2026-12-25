# team

A team of permanent chats for one project. Each chat has one role, and Team Lead manages the others and is the only one who asks the user. Needs the `memory` component next to it.

## Use it in another project
1. Copy this whole folder and the `memory` folder to `.claude/skills/` in the other project.
2. Open the project and approve the trust question if it appears. Then open a **new** chat.
3. Write as its first message: `Team role: Team Lead`, and in the next line: `Set up the team.`
4. Team Lead opens the other nine as tabs. Stay in this window meanwhile, because the tabs open in the window that was used last. The first time, VS Code asks whether to open the link: choose Open, and mark that it should not ask again.
5. To see them as one group: mark them in the session list, right-click, and choose the group. No command does this from outside.

From then on, talk to Team Lead. You can enter any other chat and talk to it too.

Do not copy `_memory/` or the plans folder. They belong to the project they were made in.

## The roles
Team Lead, AI Researcher, Software Architect, AI Engineer, AgentOps, Product Manager, Project Manager, QA, Customer, Memory and Docs. Another member of a role gets a number, such as `AI Engineer 2`.

## What is enforced, and what is only asked
| Enforced by a hook | Written in the role |
|---|---|
| A member cannot open a question window. Only Team Lead can | Results and questions go to Team Lead |
| Team Lead cannot edit files outside `_memory/` and the plans folder | Team Lead does not change files through shell commands either |
| A chat keeps its role after compaction and when it is opened again | No work without an approved task |

The component never changes permissions. Without a rule in the project's settings, nothing stops a merge into the main branch except the role text.

## What is where
| Place | Content |
|---|---|
| `roles/` | One text for each role, and one for everybody |
| `agents/` | `team:qa` and `team:customer`, which start every check from nothing |
| `skills/` | `team:recruit` and `team:run-task`, used by Team Lead |
| `customer-card.md` | An empty card. The filled one is project data, in the plans folder |
| `_memory/team/` in the project | One small file for each member: name, role, chat |

`bash .claude/skills/team/bin/team roster` lists the members, and `team open` opens the ones that are missing.

## Remove it
Delete this folder, and `_memory/team/`. Memory goes on without it. The chats stay, as ordinary chats.

## Known limits
- After a window reload a member sleeps until its tab is shown. Ask Team Lead to wake the team, or click the tab.
- Opening tabs works in VS Code. Anywhere else, open a chat and write `Team role: <name>` as its first message.
- Keep all chats in the same permission mode. Otherwise messages may wait for approval.
- Work costs, not open chats. About three or four members at work at the same time is enough.
