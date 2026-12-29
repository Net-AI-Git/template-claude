import { endQuestionsWhenDue, startClock } from './clock.js'

// Only Team Lead asks the user. A Stop hook of the user's own settings may send every chat to the question window,
// and in the chat of a member that one request is dropped. Every other Stop hook is followed as before.
// The first line of role_text in bin/team.py tells whose chat this is.
const MEMBER = /^# You are (?!Team Lead,).+, at Staff level/m

export const register = on => {
  endQuestionsWhenDue(on)
  on('session.start', ($, e, next) => {
    startClock($)
    return next(e)
  })
  let isMember = false
  const readRole = async (e, next) => {
    const result = await next(e)
    isMember ||= (result.additionalContext ?? []).some(text => MEMBER.test(text))
    return result
  }
  on('classic.SessionStart', ($, e, next) => {
    isMember = false
    return readRole(e, next)
  })
  on('classic.UserPromptSubmit', ($, e, next) => readRole(e, next))
  on('classic.Stop', async ($, e, next) => {
    const { block, ...rest } = await next(e)
    return block === undefined || (isMember && block.includes('AskUserQuestion')) ? rest : { ...rest, block }
  })
}
