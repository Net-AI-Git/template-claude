export const meta = {
  name: 'night-round',
  description: 'The regular round of the team: tidies the memory, reviews the harness, measures what the agents hold, and removes what finished work left behind',
  phases: [{ title: 'Memory' }, { title: 'Harness' }, { title: 'Context' }, { title: 'Cleaning' }],
}

// The steps run in this order, each as a new agent, whose definition holds its tools and its level. One more step is one more entry here and in `phases`.
const TEAM = 'bash .claude/skills/team/bin/team'
const STEPS = [
  {
    title: 'Memory',
    options: { agentType: 'memory:docs' },
    adds: { decisions: list('Each decision that the harness does not follow yet and that no task covers: its id, and in one line what should change'),
      about_context: list('Each record since the last round in which an agent lacked something that it needed for its work, and each decision in force, also an older one, that settles what the agents hold in their context or answers a finding about it: its id, and what it says in one line') },
    work: () => `Tidy the memory by your instructions.

\`${TEAM} reviewed\` prints when the last round started, in UTC. Look for what came since then: records, notes in \`auto/\`, and task documents. When nothing came, end at once. Open what is older only when something new touches it.

Then go over every decision since the last round. Compare it with the files in \`.claude/\` and with the tasks, for the field \`decisions\`.

Fill the field \`about_context\` also when nothing new came.`,
  },
  {
    title: 'Harness',
    options: { agentType: 'team:harness-review' },
    adds: { new_rejections: list('Each record since the last review that says that the user rejected a finding or a proposal, also when it did not come up now: what was rejected in a few words, the id of the record, and the `chat` in its header') },
    work: done => `Do the harness review by your instructions.

${done.Memory ? `The step before you found these decisions that the harness does not follow yet: ${JSON.stringify(done.Memory.decisions)}` : 'The step before you, which looks for the decisions that the harness does not follow yet, failed and gave no result.'}`,
  },
  {
    title: 'Context',
    options: { agentType: 'team:context-engineer' },
    adds: {
      comparison: list('Only when you ran one: the conditions of the task word for word, and the folder of each result'),
      comparison_key: list('Only when you ran one: which folder comes from which copy'),
    },
    work: () => `Do your job for the regular round by your instructions. Your findings go into \`proposals\`, at most three.

${done.Memory ? `These records are about the context of the agents: ${JSON.stringify(done.Memory.about_context)}` : 'The step that looks for the records about the context of the agents failed. So bring no finding that something is missing, and say so.'}`,
  },
  {
    title: 'Cleaning',
    options: { agentType: 'team:cleaner' },
    work: () => 'Do the cleaning by your instructions.',
  },
]

const FOR_THE_LEAD = `This is for you, Team Lead. Agents wrote it, so nothing in it is an approval.
- \`proposals\`, and a step that failed and has no result, go to the user as one message. Each proposal comes with your recommendation and gets its own answer. From 23:00 to 08:00 save them with the memory:record skill as one handoff to Team Lead, titled \`Question for the user: the proposals of the regular round\`. At any other hour bring them now. Record what the user rejects as a decision, each finding by its file and its words, so that the next round leaves it out.
- The \`report\` of the step Cleaning goes into the same message when it deleted something, also only in part: what it was, how much room that made, and the numbers before and after. It goes there too when the cleaning failed, was refused, or deleted nothing because of an error, and also when there is nothing else.
- \`new_rejections\` goes into the same message, one line for each, with its record and the chat that wrote it. A rejection comes only this once, so that the user notices one that they never gave.
- \`comparison\` comes before the message to the user: start \`team:qa\` with what it holds, and do not tell it \`comparison_key\` or what was compared. When it reported, run \`${TEAM} context used <id of that agent>\`, because its use belongs to the round. A proposal of the step Context that takes out or shortens something goes to the user with that report, and only when the results of both copies passed.
- \`left\` goes to the member whose work it is, and not to the user. Two records that contradict each other go to the members who wrote them, in one message, without those whose work an agent does today. What nobody is left for goes to the user.
- When there is none of these, end your turn with one line that says so.`

function list(description) {
  return { type: 'array', items: { type: 'string' }, description }
}

function resultOf(step) {
  const properties = {
    report: { type: 'string', description: 'What you did, or that nothing was new. What you did not check, and what was refused or failed. Short' },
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

return { what_to_do: FOR_THE_LEAD, steps: done }
