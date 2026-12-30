import { endQuestionsWhenDue, startClock } from './clock.js'
import { addLevelTool, followLevel } from './level.js'

// Only Team Lead and Task Manager ask the user. A Stop hook of the user's own settings may send every chat to the question window,
// and in the chat of any other member that one request is dropped. Every other Stop hook is followed as before.
// The first line of role_text in bin/team.py tells whose chat this is.
const MEMBER = /^# You are (?!Team Lead,|Task Manager,).+, at Staff level/m

export const register = on => {
  endQuestionsWhenDue(on)
  followLevel(on)
  on('session.start', async ($, e, next) => { // a module may have only one of these
    startClock($)
    await addLevelTool($)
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
