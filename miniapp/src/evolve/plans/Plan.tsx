import { Button, Text, View } from '@tarojs/components'
import type { Dashboard } from '../api'
import { day, openPage, reviewProposal, tab } from '../navigation'

export function Plan({state,today}: {state: Dashboard; today: boolean}) {
  const days = today ? [state.weekday] : day.map((_,i) => i).filter(i => state.exercises.some(x => x.day === i))
  return <>
    <Text className='ev-hint'>{state.plan || '还没有活动计划'} {state.goal || ''}</Text>
    {days.map(i => <View className='ev-item' key={i}>
      <Text className='ev-heading'>{day[i]}</Text>
      {!state.exercises.some(x => x.day === i) && <Text>{state.plan ? '今天休息，自在安排。' : '可以先随手记一笔。'}</Text>}
      {state.exercises.filter(x => x.day === i).map((x,j) => <View key={j} className='ev-row'>
        <Text>{x.name}</Text><Text>{x.sets} 组 × {x.reps} · 休息 {x.rest} 秒</Text>
      </View>)}
    </View>)}
    {state.pending && <Button onClick={() => reviewProposal(state.pending!)}>查看待确认调整</Button>}
    <Button className='ev-primary' onClick={() => tab('workouts')}>进入训练</Button>
    <Button onClick={() => openPage('plan-builder')}>新建计划</Button>
  </>
}
