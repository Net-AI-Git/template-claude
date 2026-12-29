import { expect, test } from 'claude-code/testing'

// One turn of the main conversation with two requests, and the level each was sent with.
const turn = async ($: any, seen: unknown[], between = async () => {}) => {
  const from = seen.length
  for (const index of [0, 1]) {
    const step = $.turn.step({ turnId: 't', index, model: 'claude-opus-5-6', effort: 'xhigh', messageCount: 1 })
    for await (const _ of step) { /* the response */ }
    if (index === 0) await between()
  }
  await $.turn.complete({ turnId: 't', reason: 'answer', answer: '', isAborted: false, durationMs: 1 })
  return seen.slice(from)
}

// Stands in for Claude Code. `ofRole` is what `team level` prints for this chat.
const engine = (on: any, ofRole: string) => {
  const seen: unknown[] = []
  const submitted: string[] = []
  const kept: Record<string, unknown> = {}
  on('session.id', () => ({ value: 'chat-1' }))
  on('store.get', (_: any, e: any) => ({ value: kept[e.key] }))
  on('store.set', (_: any, e: any) => { kept[e.key] = e.value; return { value: undefined } })
  on('process.hookEnv', () => ({ value: {} }))
  on('process.run', () => ({ value: { exitCode: 0, stdout: `${ofRole}\n`, stderr: '' } }))
  on('prompt.submit', (_: any, e: any) => { submitted.push(e.text); return { text: e.text } })
  on('turn.complete', (_: any, e: any) => ({ text: e.answer }))
  on('turn.step', async function* (_: any, e: any) { seen.push(e.effort); return { turnId: e.turnId, index: e.index, answer: '', toolUses: [] } })
  return { seen, submitted }
}

test('a level starts with the next turn, which starts by itself, and holds', async ($, on) => {
  const { seen, submitted } = engine(on, 'high')
  const set = (level: string) => $.tool.call({ tool: 'mcp__team__set_level', level })

  expect(await turn($, seen)).toEqual(['high', 'high'])
  let answer: any
  expect(await turn($, seen, async () => { answer = await set('high') })).toEqual(['high', 'high'])
  expect(answer.result).toContain('already')
  expect(submitted.length).toBe(0)

  expect(await turn($, seen, async () => { await set('low') })).toEqual(['high', 'high'])
  expect(submitted.length).toBe(1)
  expect(await turn($, seen)).toEqual(['low', 'low'])
  expect(submitted.length).toBe(1)
})

test('an agent cannot change the level of the chat that started it', async ($, on) => {
  const { seen, submitted } = engine(on, 'high')
  const answer: any = await $.tool.call({ tool: 'mcp__team__set_level', level: 'low', agentId: 'agent-1' } as any)
  expect(answer.deny).toContain('An agent has no level to set')
  expect(await turn($, seen)).toEqual(['high', 'high'])
  expect(submitted.length).toBe(0)
})

test('a chat without a role keeps its own level, and so does an agent', async ($, on) => {
  const { seen } = engine(on, '')
  expect(await turn($, seen)).toEqual(['xhigh', 'xhigh'])

  await $.tool.call({ tool: 'mcp__team__set_level', level: 'low' })
  for await (const _ of $.turn.step({ turnId: 'a', index: 0, model: 'claude-opus-5-6', effort: 'medium', messageCount: 1, agentId: 'agent-1' } as any)) { /* the response */ }
  expect(seen.at(-1)).toBe('medium')
})
