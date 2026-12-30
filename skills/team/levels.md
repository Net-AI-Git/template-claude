# Levels of thinking

The levels are meant for Claude Opus 5.6. The same word on another model is not the same level.

## Work
Team Lead names one of these levels in every brief. When two rows fit, take the higher one.

| Work | Level | Why |
|---|---|---|
| One known step whose result shows at once: the state of a task, a sync, a rename | low | There is nothing to find out, and a mistake is seen immediately |
| Make something new from a clear brief, without touching what is in use: a script, a document, a summary | medium | The brief already holds the decisions |
| Change, fix, install or delete something that is in use | high | What already works has cases that nobody wrote down |
| Check a result, or look for contradictions | high | A fault that is missed here reaches the user |
| Find facts in many sources, or run a trial | high | A search that stops early gives a wrong answer that looks right |
| Decide what others build on: structure, contract, acceptance conditions | high | A wrong choice is repeated in everything built on it |
| Check security, or solve what a try at high did not solve | xhigh | The answer lies in cases that nobody named |

## Roles
The level of a chat that has no brief. A member that gets work from the user directly takes the row of that work.

| Role | Level | Why |
|---|---|---|
| Team Lead | high | Opens the evidence, decides and merges |
| Task Manager | medium | Writes down what the user says, and the user sees every answer |
| Product Manager | high | Writes the conditions that everyone works by |
| Project Manager | medium | Compares states with files and records |
| AI Researcher | high | Finds facts in many sources |
| Software Architect | high | Decides what others build on |
| AI Engineer | high | Mostly changes code that is in use |
| Harness Engineer | high | A change of the harness reaches every chat |
| AgentOps | high | Changes the live copy |
| GT | high | Checks are measured against its data |
| Simplifier | high | Checks a result |
| Security | xhigh | Checks security |
| QA | high | Checks a result |
| Customer | high | Checks a result |
| Memory and Docs | high | Looks for contradictions |
| Optimizer | high | Deletes what cannot be brought back |

## Agents

| Agent | Level | Why |
|---|---|---|
| `team:qa`, `team:customer` | high | Check a result |
| `memory:docs`, `team:harness-review` | high | Look for contradictions |
| `rule-reviewer`, on Haiku 5.5 | high | Has to follow the text of a rule strictly |

An agent on a cheaper model does not take the level of the chat that starts it. Name the model and the level together.

| Model | Level |
|---|---|
| Sonnet 5.6 | The level of the row of the work |
| Haiku 5.5 | medium for a short and clear job. high for a check against a text, a longer job, or facts from sources. For more than high, take Sonnet 5.6 |
