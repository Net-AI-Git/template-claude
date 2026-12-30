// The clock of the team. `team due` in bin/team.py says what is due in this chat, and only there are the hours and the roles.
// It can start a turn, end a question that is open on the screen when the night begins, and refuse one at night.
const MINUTE = 60_000
const THE_USER = ['composer', 'bridge'] // typed in this chat, or sent to it from another device
const openQuestions = new Set()
let isPromptWaiting = false
let isTurnOfUser = false // the night refuses no question to a user who just wrote

async function askWhatIsDue($) {
  const { stdout } = await $.process.run(['bash', `${$.plugin.root}/bin/team`, 'due', await $.session.id()], { env: await $.process.hookEnv() })
  return JSON.parse(stdout.trim() || '{}')
}

async function tick($) {
  const due = await askWhatIsDue($)
  if (due.close && openQuestions.size) {
    isTurnOfUser = false // the same question must not open again
    openQuestions.forEach(end => end({ deny: due.close }))
  }
  if (!due.prompt || isPromptWaiting) return
  isPromptWaiting = true // while a turn runs, the prompt waits for its end
  try { await $.prompt.submit({ text: due.prompt }) } finally { isPromptWaiting = false }
}

export function startClock($) {
  $.clock.every(MINUTE, () => tick($))
}

export const guardQuestions = on => {
  on('prompt.submit', ($, e, next) => {
    const isOfUser = THE_USER.includes(e.origin.kind)
    if (isOfUser || e.turnId === undefined) isTurnOfUser = isOfUser // a message with a turnId came in the middle of a turn
    return next(e)
  })
  on('tool.call', { tool: 'AskUserQuestion' }, async ($, e, next) => {
    const { close } = await askWhatIsDue($).catch(() => ({})) // the clock still ends the question
    if (close) return isTurnOfUser ? next(e) : { deny: close }
    let end
    const ended = new Promise(resolve => { end = resolve })
    openQuestions.add(end)
    try { return await Promise.race([next(e), ended]) } finally { openQuestions.delete(end) }
  })
}
