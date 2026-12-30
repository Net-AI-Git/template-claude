# The harness review

A standing task that the user approved, for a step of the regular round, or for Harness Engineer when asked in its chat. `<command>` is `bash .claude/skills/team/bin/team`.

1. `<command> reviewed` prints the last review. Get the decisions since then that the harness does not follow yet: the round hands them over, and in a chat you ask Memory and Docs. Open every record it names. When you got no answer, say so and leave out step 6.
2. Compare the installed version with the last review, and read the list of changes in between. The same version and no such decision mean that nothing is new: do only steps 4 and 6.
3. For what touches this harness, read its page and try it.
4. Also when nothing else is new, run the skill `claude-api` with the arguments `prompt-audit .claude`. Change no file. The findings that hold after you opened their places are one proposal together, one line each.
5. Besides these findings, bring at most three proposals, the most valuable first, each with what it improves, what it costs and what it lets us delete. One that comes from a decision names its id. What a task covers, what the user rejected before and what still waits for their answer is no proposal and no finding. "Nothing worth changing" is a full answer.
6. As a step of the round, run `<command> reviewed <version>`. In a chat leave it out: from that time on the next round looks for new records.
