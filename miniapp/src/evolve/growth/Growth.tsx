import { Review } from './Review'
import { useEffect, useState } from 'react'
import { Button, Text, View } from '@tarojs/components'
import { errorMessage } from '../../core/request'
import { workoutApi } from '../../services/workouts'
import type { WorkoutProgress } from '../../types/api'
import { openPage, tab } from '../navigation'

export function Growth() {
  const [result,setResult] = useState<WorkoutProgress>()
  const [error,setError] = useState('')
  useEffect(() => {
    workoutApi.progress().then(setResult).catch(e => setError(errorMessage(e,'暂时无法读取进度。')))
  },[])
  return <>
    <Review />
    {error && <Text className='ev-warning'>{error}</Text>}
    {result && <View className='ev-item'>
      <Text className='ev-hint'>最近 {result.weeks} 周</Text>
      <Text className='ev-heading'>训练 {result.total_sessions} 次 · 完成 {result.total_sets} 组</Text>
      <Text>{result.total_reps} 次动作 · {result.total_volume_kg} kg 训练量</Text>
    </View>}
    <Button className='ev-link' onClick={() => openPage('history')}>训练历史 ›</Button>
    <Button className='ev-link' onClick={() => openPage('weight')}>体重与趋势 ›</Button>
    <Button className='ev-link' onClick={() => tab('nutrition')}>饮食与营养 ›</Button>
    <Button className='ev-link' onClick={() => tab('me')}>个人档案与健康限制 ›</Button>
  </>
}
