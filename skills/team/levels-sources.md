# Levels of thinking: the sources behind the table

Read on 2026-12-29. "Documented" means that Anthropic names this level for this kind of work. "Measured" says on which model. Nobody measured the work of our own team, that is Issue 64 of template-claude.

## The sources
- **S1** Claude Code documentation, "Choose an effort level". No date on the page. https://code.claude.com/docs/en/model-config
- **S2** Claude API documentation, "Effort". No date. https://platform.claude.com/docs/en/build-with-claude/effort
- **S3** Anthropic, "Getting the most out of Opus 5.6", 2026-12-21. https://claude.dev/blog/getting-the-most-out-of-opus-5-6/
- **S4** Anthropic, "Spending your effort", 2026-09-25, on Opus 5.5 and Fable 5.1. https://claude.dev/blog/spending-your-effort/
- **S5** Claude API documentation, measured results of Anthropic, mostly on Opus 5.5, September to November 2026. https://platform.claude.com/docs/en/about-claude/models/optimizing-for-cost-and-intelligence
- **S6** Zapier AutomationBench, Opus 5.6, 2026-12-15: 100 business tasks, 5 trials each. https://zapier.com/benchmarks/claude-opus5_6-report
- **S7** Artificial Analysis, Opus 5.6, December 2026, an index of nine tests. https://artificialanalysis.ai/models/claude-opus-5-6
- **S8** S. Kagawa, "Reasoning Effort Is Not a Quality Setting", updated 2026-09-19, on Opus 5: one feature, one run for each level. https://dev.to/shinpr/reasoning-effort-is-not-a-quality-setting-5aoe
- **S9** arXiv 2607.02436, v2 of 2026-09-05, on Opus 4.7: one web app, 18 runs for each level. https://arxiv.org/abs/2607.02436
- **S10** Claude API documentation, guides for Haiku 5.5, Sonnet 5.6, Fable 5.2 and Opus 5.6. No date. https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-haiku-5-5, https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-sonnet-5-6, https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-fable-5-2, https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-opus-5-6
- **S11** Claude Code documentation, "Choose an effort level" for subagents. No date. https://code.claude.com/docs/en/sub-agents
- **S12** Anthropic, "Choosing a Claude model and effort level in Claude Code", 2026-07-07. https://claude.com/blog/claude-model-and-effort-level-in-claude-code

## Measured on Opus 5.6 itself
| Level | S7 index | S7 tokens per task | S6 passed in all 5 trials | S6 the same, less for needless calls | S6 cost per task |
|---|---|---|---|---|---|
| low | 59 | 30,900 | 53% | 38.5% | $0.88 |
| medium | 59 | 34,400 | 55% | 39.3% | $0.91 |
| high | 61 | 44,800 | 59% | 39.8% | $0.97 |
| xhigh | 62 | 68,200 | 56% | 35.3% | $1.12 |
| max | 65 | 200,000 | 63% | 29.2% | $1.95 |

Neither test covers planning, code review, leading other agents, or work like that of this team.

## Row by row
| Row | Standing | For | Against, or missing |
|---|---|---|---|
| Known step, low | Documented for Opus 5.6 | S3: try low on tasks that you can quickly check. S1: a small change like a rename | Only safe for a known step. S5, Opus 5.5: 34 points lower at low than at medium in a search for defects |
| New from a clear brief, medium | Documented for Opus 5.6 | S3: common features at medium. S1: a new feature with a clear scope | S5, Opus 5.5: 92.8% of coding tasks solved at medium, 95.3% at high. For documents and summaries: judgement |
| Change something in use, high | Documented, and the official sources disagree | S1 and S4: high for a bug in an existing codebase. S5: the same 92.8% and 95.3%, $0.21 and $0.29 a task | S3, newer and about Opus 5.6, puts common bug fixes at medium. For install and delete: judgement |
| Check a result, high | Documented | S1: high where verification matters. S4: code review gains from effort. S5, Opus 5.5, defects found (F1): low 0.49, medium 0.83, high 0.85 | From medium to high the ranges of the runs overlap. S8: high better in code review (92.0 to 89.5), worse in design review (72.5 to 76.5) |
| Facts and trials, high | low is ruled out by measurement. high over medium is judgement | S5, Opus 5.5: 13.3 points lower at low than at medium in research. S10: high for research on Fable 5.2, and for knowledge work on Haiku 5.5 | No source compares medium and high in research on an Opus model. S3 and the guide for Opus 5.6 in S10 say that it can read more than a task needs |
| Decide what others build on, high | Judgement, the weakest row | S2, a general line for all models: high for complex reasoning | S8: a design got 83.0 at medium and 59.0 at high, one run each. S4: more effort finds missed cases, but does not repair a wrong approach |
| Security, xhigh | Judgement between two sources | S1 and S4 name max for finding vulnerabilities. S4, Fable 5.1: security tasks 64% at the lowest levels, 87% at the highest | S4 counts high, xhigh and max together, so it does not show that xhigh beats high. S6: xhigh below high on Opus 5.6 |
| What high did not solve, xhigh | Judgement | S5, Opus 5.5: failed tasks run again at a higher level, about 97% solved, against 95.3% with everything at high. S9: 28% of first tries perfect at high, 89% at xhigh | S5 went from low or medium to high, and not to xhigh. S9 is one task on an older model |

## Roles and agents
- No source measures a role. Each role takes the row of its main work, and that choice is judgement for all of them.
- Without any row behind them, so judgement only: Team Lead, Task Manager, Project Manager, and `team:customer`.
- `team:qa` takes the row "Check a result", and `team:context-engineer` the row "Facts and trials", and `team:cleaner` the row "Known step". `memory:docs` and `team:harness-review` look for contradictions, which no source names. That each takes its row is judgement.
- `rule-reviewer`: documented. S10 names high for Haiku 5.5 when following instructions matters most, and says that at low it is more likely to skip a check.

## Cheaper models
- Haiku 5.5: documented in S2 and S10, also the advice to compare with Sonnet 5.6 above high.
- Sonnet 5.6: S2 says start at medium, then high and xhigh before max, and that it checks its work less at low. That it takes the level of our row is judgement.
- An agent on another model does not take the level of the chat: documented in S11.

## Why max is not in the table
It has the best score in both tests on Opus 5.6. It needs 4.5 times the tokens of high in S7 and twice the cost in S6, and the score that counts needless calls falls from 39.8% to 29.2%. S1 warns of overthinking and says to test it before using it widely.
