import { expect, mock, test } from 'claude-code/testing'

const MINUTE = 60_000

test('the clock ends an open question, starts a turn, and goes on after a failure', async ($, on) => {
  const clock = mock.clock(on)
  let due: unknown = {}
  let endsTurn = () => {}
  const asked: string[][] = []
  const submitted: string[] = []
  on('session.start', () => ({ cwd: '/work' }))
  on('session.id', () => ({ value: 'chat-1' }))
  on('process.hookEnv', () => ({ value: { CLAUDE_PROJECT_DIR: '/work' } }))
  on('process.run', (_: any, e: any) => {
    asked.push([...e.argv.slice(-2), e.init.env.CLAUDE_PROJECT_DIR])
    return due === undefined ? { deny: 'no such program' } : { value: { exitCode: 0, stdout: JSON.stringify(due), stderr: '' } }
  })
  on('prompt.submit', async (_: any, e: any) => {
    submitted.push(e.text)
    await new Promise<void>(resolve => { endsTurn = resolve })
    return { text: e.text }
  })
  on('tool.call', () => new Promise(() => {})) // a question that nobody answers
  const question = () => $.tool.call({ tool: 'AskUserQuestion', questions: [] }) as Promise<any>

  await $.session.start({ surface: 'none', isInteractive: false, cwd: '/work' })
  await clock.advance(MINUTE)
  expect(asked).toEqual([['due', 'chat-1', '/work']])

  const first = question()
  due = undefined
  await clock.advance(MINUTE)
  due = { close: 'It is night.' }
  await clock.advance(MINUTE)
  expect((await first).deny).toBe('It is night.')

  due = { prompt: 'Good morning.' }
  await clock.advance(3 * MINUTE)
  expect(submitted).toEqual(['Good morning.'])

  const second = question() // the prompt still waits for the end of a turn, and the next night comes
  due = { close: 'It is night again.' }
  await clock.advance(MINUTE)
  expect((await second).deny).toBe('It is night again.')

  endsTurn()
  due = { prompt: 'Good morning.' }
  await clock.advance(2 * MINUTE)
  expect(submitted.length).toBe(2)
})
