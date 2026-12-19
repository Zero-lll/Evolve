import type { Preview, Roll } from '../api'

const timeTopics = new Set(['available_time','workout_skip','subjective_fatigue','sleep','schedule_constraint','effort','state','workout_intention','correction'])

export function planDate(draft?: Preview) {
  const events=draft?.events || []
  return (events.find(x=>x.topic==='available_time') || events.find(x=>timeTopics.has(x.topic)))?.date
}

export function focusDay(week: Roll['week'], date?: string) {
  return Math.max(0, week.findIndex(x=>x.date===date))
}

export function canAdjust(draft?: Preview) {
  return !!planDate(draft) && !draft?.events.some(x=>x.operation==='DELETE'||x.topic==='correction'||x.fields.uncertain||x.fields.no_adjust||x.topic==='workout_intention')
}
