// The level of thinking of this chat: the one it set with the tool, and before that the one of its role in levels.md.
// Claude Code sends no new level in the middle of a turn. So the turn in which the level changed ends, and this file starts the next one.
const LEVELS = ['low', 'medium', 'high', 'xhigh']
let current
let startsNextTurn = false

export async function addLevelTool($) {
  await $.tool.register({
    name: 'set_level',
    isDeferred: false,
    description: 'Sets the level of thinking of this chat, and of no other.',
    inputSchema: { type: 'object', properties: { level: { type: 'string', enum: LEVELS } }, required: ['level'] },
  })
}

async function levelOfChat($) {
  const session = await $.session.id()
  const chosen = await $.store.get(session)
  if (chosen) return chosen
  const role = await $.process.run(['bash', `${$.plugin.root}/bin/team`, 'level', session], { env: await $.process.hookEnv() })
  return LEVELS.find(level => level === role.stdout.trim())
}

export const followLevel = on => {
  on('tool.call', { tool: 'mcp__team__set_level' }, async ($, e) => {
    if (e.agentId !== undefined) return { deny: 'An agent has no level to set: this tool changes the level of the chat that started it. Go on with your work.' }
    await $.store.set(await $.session.id(), e.level)
    startsNextTurn = e.level !== current
    return { result: startsNextTurn
      ? `The level is ${e.level} from the next turn on. Call no other tool now. End this turn with one status line, and the next turn starts by itself.`
      : `This chat is at ${e.level} already. Go on.` }
  })
  on('turn.step', async function* ($, e, next) {
    if (e.agentId !== undefined) return yield* next(e)
    if (e.index === 0) {
      current = e.effort // also when the next line fails
      current = (await levelOfChat($)) ?? current
    }
    return yield* next({ ...e, effort: current })
  })
  on('turn.complete', ($, e, next) => {
    if (startsNextTurn && e.agentId === undefined) {
      startsNextTurn = false
      void $.prompt.submit({ text: 'The new level of thinking is in force. Go on with the work that you set it for.' })
    }
    return next(e)
  })
}
