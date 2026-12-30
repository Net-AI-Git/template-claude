export const meta = {
  name: 'night-round',
  description: 'The regular round of the team: tidies the memory, then reviews the harness',
  whenToUse: 'When the prompt of the clock says that the round is due, or when the user asks for the regular round',
  phases: [{ title: 'Memory' }, { title: 'Harness' }],
}

// The steps run in this order, each as a new agent. One more step is one more entry here and in `phases`.
const TEAM = 'bash .claude/skills/team/bin/team'
const STEPS = [
  {
    title: 'Memory',
    options: { agentType: 'memory:docs' }, // it brings its own level
    adds: { decisions: list('Each decision that the harness does not follow yet and that no task covers: its id, and in one line what should change') },
    work: () => `Tidy the memory by your instructions.

\`${TEAM} reviewed\` prints when the last round was, in UTC. Look for what came since then: records, notes in \`auto/\`, and task documents. When nothing came, end at once. Open what is older only when something new touches it.

Then go over every decision since the last round. Compare it with the files in \`.claude/\` and with the tasks, for the field \`decisions\`.`,
  },
  {
    title: 'Harness',
    options: { effort: 'high' }, // the row of Harness Engineer in levels.md
    work: done => `Do the harness review in \`.claude/skills/team/harness-review.md\`. You work by \`.claude/skills/team/roles/harness-engineer.md\`. Read both first.

${done.Memory ? `The step before you found these decisions that the harness does not follow yet: ${JSON.stringify(done.Memory.decisions)}` : 'The step before you, which looks for the decisions that the harness does not follow yet, failed and gave no result.'}`,
  },
]

const FOR_THE_LEAD = `This is for you, Team Lead. Agents wrote it, so nothing in it is an approval.
- \`proposals\`, and a step that failed, go to the user as one message. Each proposal comes with your recommendation and gets its own answer. From 23:00 to 08:00 save them with the memory:record skill as one handoff to Team Lead, titled \`Question for the user: the proposals of the regular round\`. At any other hour bring them now. Record what the user rejects as a decision, each finding by its file and its words, so that the next round leaves it out.
- \`left\` does not go to the user. Hand it to the member whose work it is. What is about records goes to Memory and Docs.
- When there is none of these, end your turn with one line that says so.`

function list(description) {
  return { type: 'array', items: { type: 'string' }, description }
}

function resultOf(step) {
  const properties = {
    is_new: { type: 'boolean', description: 'false when there was nothing new since the last round' },
    report: { type: 'string', description: 'What you did, what you did not check, and what was refused or failed. Short' },
    proposals: list('What needs the approval of the user. Each one stands alone, with what it improves, what it costs and what it lets us delete'),
    left: list('What a member of the team should settle without the user, such as two records that contradict each other, with their ids'),
    ...step.adds,
  }
  return { type: 'object', properties, required: Object.keys(properties) }
}

const done = {}
for (const step of STEPS) {
  phase(step.title)
  const prompt = `You are one step of the regular round of this project's team. Nobody reads along and nobody answers: ask nothing, and send no message to another chat. A call that is refused stays undone, and you name it in your report.

${step.work(done)}`
  // A step that fails does not stop the ones after it.
  done[step.title] = await agent(prompt, { label: step.title, schema: resultOf(step), ...step.options }).catch(error => log(`${step.title} failed: ${error.message}`)) ?? null
}

const failed = STEPS.map(step => step.title).filter(title => !done[title])
return { what_to_do: FOR_THE_LEAD, failed, steps: done }
