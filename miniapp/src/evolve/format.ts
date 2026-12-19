import type { Preview } from './api'

export const labels: Record<string, string> = {
  free_note:'个人随记', workout_intention:'训练意愿', motivation:'动力', workout_completion:'训练完成', workout_skip:'未训练',
  recovery_feedback:'练后感受', emotional_state:'心情', available_time:'可用时间', schedule_constraint:'日程',
  correction:'纠正', workout_performance:'动作表现', workout: '训练', effort: '感受', sleep: '睡眠', weight: '体重', goal: '目标',
  routine: '习惯', preference: '偏好', energy: '精神', state: '临时状态', meal_note: '饮食随记', feedback: '反馈'
}
export function detail(item: Preview['events'][number]) {
  const f = item.fields
  if (item.topic === 'workout') return f.exercise + ' · ' + (f.weight_kg == null ? '自重' : f.weight_kg + ' kg') +
    ' · ' + f.sets + ' 组 · ' + (Array.isArray(f.reps_by_set) ? f.reps_by_set.join(' / ') : '每组 ' + f.reps) + ' 次'
  if (item.topic==='available_time') return item.date+' · '+(f.minutes==null?'恢复正常安排':f.minutes+' 分钟')
  if (item.topic==='workout_performance') {
    const previous=Array.isArray(f.previous_sets) ? (f.previous_sets as unknown as Array<{kg:number|null;reps:number}>).map(x=>(x.kg??'自重')+' × '+x.reps).join(' / ') : ''
    return item.evidence+(previous?' · 上次各组 '+previous:'')+(f.planned_sets?' · 计划 '+f.planned_sets+' 组 × '+f.planned_reps:'')+' · 差额 '+f.delta+' 次。'+(f.question||'')
  }
  return item.evidence
}
