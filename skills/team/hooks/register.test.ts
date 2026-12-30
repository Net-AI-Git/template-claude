import { expect, test } from 'claude-code/testing'

const ASK = 'Re-ask through AskUserQuestion: one question per decision.'
const start = (name: string) => ({ additionalContext: [`# You are ${name}, at Staff level, in this project's team (0.3.3)\n\nText.`] })

test('only the chat of a member is not sent to the question window', async ($, on) => {
  let context = {}
  let stop = {}
  on('classic.SessionStart', () => context)
  on('classic.UserPromptSubmit', () => context)
  on('classic.Stop', () => stop)
  const answers = async (block: string) => {
    stop = { block }
    return (await $.classic.Stop({ stop_hook_active: false })).block
  }

  for (const [name, dropped] of [['QA', true], ['AI Engineer 2', true], ['Team Lead', false], ['Task Manager', false]] as const) {
    context = start(name)
    await $.classic.SessionStart({ source: 'resume' })
    expect(await answers(ASK)).toBe(dropped ? undefined : ASK)
    expect(await answers('Fix what the rule requires.')).toBe('Fix what the rule requires.')
    stop = { block: ASK, additionalContext: ['Rule reviewers raised this.'] }
    expect((await $.classic.Stop({ stop_hook_active: false })).additionalContext).toEqual(['Rule reviewers raised this.'])
  }

  context = {}
  await $.classic.SessionStart({ source: 'startup' })
  expect(await answers(ASK)).toBe(ASK)
  context = start('Customer')
  await $.classic.UserPromptSubmit({ prompt: 'Team role: Customer' })
  context = {}
  await $.classic.UserPromptSubmit({ prompt: 'Go on.' })
  expect(await answers(ASK)).toBe(undefined)
})
