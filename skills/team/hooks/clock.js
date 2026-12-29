// The clock of the team. Once a minute `team due` in bin/team.py says what is due in this chat, and only there are the hours and the roles.
// It can end a question that is open on the screen, and it can start a turn.
const MINUTE = 60_000
const openQuestions = new Set()
let isPromptWaiting = false

async function tick($) {
  const { stdout } = await $.process.run(['bash', `${$.plugin.root}/bin/team`, 'due', await $.session.id()], { env: await $.process.hookEnv() })
  const due = JSON.parse(stdout.trim() || '{}')
  if (due.close) openQuestions.forEach(end => end({ deny: due.close }))
  if (!due.prompt || isPromptWaiting) return
  isPromptWaiting = true // while a turn runs, the prompt waits for its end
  try { await $.prompt.submit({ text: due.prompt }) } finally { isPromptWaiting = false }
}

export function startClock($) {
  $.clock.every(MINUTE, () => tick($))
}

export const endQuestionsWhenDue = on =>
  on('tool.call', { tool: 'AskUserQuestion' }, async ($, e, next) => {
    let end
    const ended = new Promise(resolve => { end = resolve })
    openQuestions.add(end)
    try { return await Promise.race([next(e), ended]) } finally { openQuestions.delete(end) }
  })
