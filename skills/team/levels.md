# Models and levels of thinking

A level belongs to the model beside it. The same word on another model is not the same level. Opus 5.6 stands wherever no source shows that a cheaper model does the work as well, and no model above it is used.

Use a model other than the one of a chat in an agent or in a new chat. A switch in a long chat reads all of it again without the cache, and that costs more than a short job saves.

## Work
Team Lead names the level and the model of the row in every brief, and does not ask the user about them. When two rows fit, take the one with the stronger model, and on the same model the higher level.

| Work | Level | Model | Why | How sure is the model |
|---|---|---|---|---|
| One known step whose result shows at once: the state of a task, a sync, a rename | medium | Sonnet 5.6 | There is nothing to find out, and a mistake is seen immediately | Weak: one small test, of a rename |
| Write new code or a script from a clear brief, without touching what is in use | medium | Sonnet 5.6 | The brief already holds the decisions | Weak to medium: two tests |
| Write a document or a summary from a clear brief | medium | Opus 5.6 | The brief already holds the decisions, and how it reads still counts | Weak to medium: one test of documents. Summaries: judgement |
| Change, fix, install or delete something that is in use | high | Opus 5.6 | What already works has cases that nobody wrote down | Medium. Install and delete: judgement |
| Check a result, look for contradictions, or read a text as its reader and say what is not clear | high | Opus 5.6 | A fault that is missed here reaches the user | Medium for code. Contradictions: judgement. Reading: weak |
| Find facts in many sources, or run a trial | high | Opus 5.6 | A search that stops early gives a wrong answer that looks right | Judgement |
| Decide what others build on: structure, contract, acceptance conditions | high | Opus 5.6 | A wrong choice is repeated in everything built on it | Judgement |
| Check security, or solve what a try at high did not solve | xhigh | Opus 5.6 | The answer lies in cases that nobody named | Medium for security. The rest: judgement |

## Roles
The level and the model of a chat that has no brief. That all of them stay on Opus 5.6 is a decision of the user, and no source measures a role. A member that gets work from the user directly takes the row of that work.

| Role | Level | Model | Why |
|---|---|---|---|
| Team Lead | high | Opus 5.6 | Opens the evidence, decides and merges |
| Task Manager | medium | Opus 5.6 | Writes down what the user says, and the user sees every answer |
| Product Manager | high | Opus 5.6 | Writes the conditions that everyone works by |
| Project Manager | medium | Opus 5.6 | Compares states with files and records |
| AI Researcher | high | Opus 5.6 | Finds facts in many sources |
| Software Architect | high | Opus 5.6 | Decides what others build on |
| AI Engineer | high | Opus 5.6 | Mostly changes code that is in use |
| Harness Engineer | high | Opus 5.6 | A change of the harness reaches every chat |
| AgentOps | high | Opus 5.6 | Changes the live copy |
| GT | high | Opus 5.6 | Checks are measured against its data |
| Simplifier | high | Opus 5.6 | Checks a result |
| Security | xhigh | Opus 5.6 | Checks security |

## Agents

| Agent | Level | Why |
|---|---|---|
| `team:qa`, `team:customer` | high | Check a result |
| `memory:docs`, `team:harness-review` | high | Look for contradictions |
| `team:context-engineer` | high | Finds facts in many sources, and runs trials |
| `rule-reviewer`, on Haiku 5.5 | high | Has to follow the text of a rule strictly |

An agent on a cheaper model does not take the level of the chat that starts it. Name both in the parameters of the call, `model` and `effort`. In the text of its prompt they change nothing.

## The level on another model
For an agent, and for one step to the next model. The order is Haiku, Sonnet, Opus.

| Model | Level |
|---|---|
| Opus 5.6 | low for one known step, medium for something new from a clear brief, high for the rest |
| Sonnet 5.6 | medium for one known step or something new from a clear brief, high for the rest |
| Haiku 5.5 | medium for a short and clear job. high for a check against a text, a longer job, or facts from sources. For more than high, take Sonnet 5.6 |
