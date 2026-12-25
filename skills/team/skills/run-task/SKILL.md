---
name: run-task
description: Takes one task through the team, from the need to a merged, tagged and recorded result. Use when Team Lead starts, continues or closes a task, or decides which roles a task needs.
---

# run-task

## Purpose
The shortest safe way from a need to a checked result. The task document in the plans folder holds the state, so that any chat can continue from it.

## Order of work
Skip every step the task does not need, and say which. A small, clear change that can be undone needs one engineer and QA only: the user's request is the approval, and you write the task document yourself in a few lines.

1. **Need.** Product Manager writes the task document: what is needed and why, what is out of scope, acceptance conditions. When the result goes to a real recipient, Customer answers from the card first.
   **Gate:** bring it to the user in a few lines: what is needed, what will not be done, when it is done, and what is only assumed. No work before they approve. A later change to the page goes back to them, and so does new scope that a check brings up.
2. **Facts**, only when one is missing: AI Researcher.
3. **Structure**, only when the change touches it: Software Architect.
4. **Build:** AI Engineer, on a branch in a separate working copy. A change to the harness (instructions, rules, skills, agents, hooks, settings) goes to Harness Engineer, who is also asked before one is planned. Two engineers work at once only on different files.
5. **Check:** QA against the conditions. Customer after it, when there is a real recipient.
6. **Merge and tag:** see below.
7. **Install and record:** AgentOps installs. Memory and Docs makes sure that the records are complete.

Project Manager joins in long work, and keeps the list of versions in all work.

## Merge and tag
- Go over the change itself, not only its description. Return remarks to the one who owns them: code to the engineer, structure to the architect, conditions to the Product Manager.
- Merge into the shared work branch, then delete the merged branch and its working copy. A rejected branch stays, with the reason.
- All members use one GitHub account, and nobody can formally approve their own pull request. Write the approval as a comment, then merge.
- Tag after a merge that QA passed and whose result really ran. No check, no tag.
- Going back: a pull request that reverts the change, or a new branch from the last tag that worked. History is never deleted.

## When a finding stops the work
- Only when it breaks a written condition, or really harms whoever receives the result, and can be reproduced.
- Everything else goes on the "later" list in the task document. No code is written for it without a decision.
- One check and one re-check. After that you decide, and record the reason. The user is asked only when you are truly torn or the harm is hard to undo.

## The task document
- `state:` is one of idea, in planning, awaiting approval, approved, in progress, on hold, done, dropped. You change it when it changes.
- Add `owner:` with the member who has it now, and the branch, pull request and tag when they exist.
- Switching to another task in the middle: this one goes on hold, with a handoff record.

## Hard Prohibitions
- Never start work on a task the user has not approved.
- Never merge into the main branch without the user's approval in this conversation.
- Never tag what was not checked.
