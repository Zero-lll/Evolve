import type { Preview } from './api'

export const labels: Record<string, string> = {
  workout: '训练', effort: '感受', sleep: '睡眠', weight: '体重', goal: '目标',
  routine: '习惯', preference: '偏好', state: '临时状态', meal_note: '饮食随记', feedback: '反馈'
}
export function detail(item: Preview['events'][number]) {
  const f = item.fields
  if (item.topic === 'workout') return f.exercise + ' · ' + (f.weight_kg == null ? '自重' : f.weight_kg + ' kg') +
    ' · ' + f.sets + ' 组 × ' + f.reps + ' 次'
  return item.evidence
}
