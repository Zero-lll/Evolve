import { useEffect, useRef, useState } from 'react'
import { Button, Input, Text, View } from '@tarojs/components'
import Taro from '@tarojs/taro'
import { readCacheSession } from '../../core/read-cache'
import { errorMessage } from '../../core/request'
import { evolveApi, type Advice, type Memory, type Dashboard } from '../../services/evolve'
import { workoutApi } from '../../services/workouts'
import type { WorkoutProgress } from '../../types/api'
import { detail, labels } from './Capture'

export const day = ['', '周一', '周二', '周三', '周四', '周五', '周六', '周日']
export const tab = (name: string) => Taro.switchTab({url: '/pages/' + name + '/index'})
const open = (name: string) => Taro.navigateTo({url: '/pages/' + name + '/index'})
const review = (id: string) => Taro.navigateTo({url:'/pages/plan-proposal-detail/index?id=' + encodeURIComponent(id)})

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
    {state.pending && <Button onClick={() => review(state.pending!)}>查看待确认调整</Button>}
    <Button className='ev-primary' onClick={() => tab('workouts')}>进入训练</Button>
    <Button onClick={() => open('plan-builder')}>新建计划</Button>
  </>
}

export function Coach({state, refresh}: {state: Dashboard; refresh: () => Promise<void>}) {
  const [input, setInput] = useState('')
  const [question, setQuestion] = useState('')
  const [advice, setAdvice] = useState<Advice>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [expanded, setExpanded] = useState(false)
  const lock = useRef(false)
  async function ask(q: string, propose = false) {
    if (!q.trim() || lock.current) return
    lock.current = true
    setBusy(true)
    setError('')
    try {
      const result = await evolveApi.coach(q.trim(), propose, advice?.history[0])
      setInput('')
      setQuestion(q.trim())
      setAdvice(result)
      setExpanded(false)
      if (result.proposal) {
        await refresh()
        await review(result.proposal.id)
      }
    } catch (e) { setError(errorMessage(e,'无法获取回答，请稍后再试。')) }
    finally { lock.current = false; setBusy(false) }
  }
  return <>
    {state.pending && <Button className='ev-item' onClick={() => review(state.pending!)}>查看待确认调整 ›</Button>}
    {advice && <View className='ev-item'>
      <Text className='ev-heading'>{question}</Text>
      <Text>{advice.reply}</Text>
      {advice.reflection && <Text className='ev-hint'>待验证 · {advice.reflection.text}</Text>}
      {advice.action === 'suggest' && !state.pending &&
        <Button className='ev-primary' disabled={busy} onClick={() => ask(question,true)}>预览计划调整</Button>}
      {Boolean(advice.history.length || advice.evidence.length || advice.journal.length) &&
        <Button onClick={() => setExpanded(!expanded)}>{expanded ? '收起依据' : '教练参考了什么？'}</Button>}
      {expanded && <>
        {advice.evidence.map(x => <Text className='ev-hint' key={x.memory_id}>{x.date} · {x.text}</Text>)}
        {advice.journal.map(x => <Text className='ev-hint' key={x.id}>{x.date} · {x.text}</Text>)}
        {advice.history.map((x,i) => <Text className='ev-hint' key={i}>{x.date} · {x.exercise} {x.sets} 组，共 {x.reps} 次</Text>)}
      </>}
      {advice.history.length > 0 && <Button disabled={busy} onClick={() => ask('再上一次呢？')}>再上一次呢？</Button>}
    </View>}
    <View className='ev-row'>
      <Input className='ev-field' placeholder='想问点什么？' maxlength={400} disabled={busy}
        value={input} onInput={e => setInput(e.detail.value)} onConfirm={e => ask(e.detail.value)} />
      <Button disabled={busy} onClick={() => ask(input)}>{busy ? '稍等…' : '提问'}</Button>
    </View>
    {error && <Text className='ev-warning'>{error}</Text>}
    {(advice ? ['下一练怎么安排？'] : ['上次训练表现怎么样？','下一练怎么安排？','还记得我的习惯吗？']).map(q =>
      <Button key={q} disabled={busy} className='ev-link' onClick={() => ask(q)}>{q}</Button>)}
    <Button className='ev-link' onClick={() => tab('agent')}>完整 Agent 与会话历史 ›</Button>
  </>
}

export function History({edit,refresh}: {edit: (m?: Memory) => void; refresh: () => Promise<void>}) {
  const [rows,setRows] = useState<Memory[]>([])
  const [more,setMore] = useState(false)
  const [expired,setExpired] = useState(false)
  const [error,setError] = useState('')
  const [busy,setBusy] = useState(false)
  const request = useRef(0)
  async function load(offset = 0) {
    const id = ++request.current
    setBusy(true)
    setError('')
    try {
      const batch = await evolveApi.memories(offset, expired)
      if (request.current !== id) return
      setRows(old => offset ? [...old,...batch] : batch)
      setMore(batch.length === 50)
    } catch (e) { setError(errorMessage(e,'暂时读不到记忆。')) }
    finally { if (request.current === id) setBusy(false) }
  }
  useEffect(() => { void load() },[expired])
  async function exportRecords() {
    const account = readCacheSession()
    const browser = process.env.TARO_ENV === 'h5'
    const consent = await Taro.showModal({title:'导出我的记忆？',content:
      '包括已过期的记录，可能含有私人信息。' + (browser ? '将保存为本地 JSON 文件。' : '将复制到系统剪贴板，请注意保护隐私。')})
    if (!consent.confirm) return
    setBusy(true)
    try {
      const records: Memory[] = []
      for (;;) {
        if (account !== readCacheSession()) throw new Error('账号已变更，请重试。')
        const batch = await evolveApi.memories(records.length, true)
        records.push(...batch)
        if (batch.length < 50) break
      }
      if (account !== readCacheSession()) throw new Error('账号已变更，请重试。')
      const data = JSON.stringify(records,null,2)
      if (process.env.TARO_ENV === 'h5') {
        const link = document.createElement('a')
        link.href = URL.createObjectURL(new Blob([data],{type:'application/json'}))
        link.download = 'evolve-memories.json'
        link.click()
        setTimeout(() => URL.revokeObjectURL(link.href), 5000)
      } else {
        await Taro.setClipboardData({data})
      }
    } catch (e) { setError(errorMessage(e,'导出失败，请重试。')) }
    finally { setBusy(false) }
  }
  async function erase(item: Memory) {
    const result = await Taro.showModal({title:'删除这条记忆？',content: item.session_id || item.weight_log_id
      ? '由这条记忆写入的训练或体重记录也会删除，无法撤销。' : '删除后教练将不再引用它，无法撤销。',confirmText:'删除'})
    if (!result.confirm) return
    try {
      setBusy(true)
      await evolveApi.erase(item)
      setRows(old => old.filter(x => x.memory_id !== item.memory_id))
      await load()
      await refresh()
    } catch (e) { setError(errorMessage(e,'删除失败，请刷新后再试。')) }
    finally { setBusy(false) }
  }
  return <>
    <View className='ev-row'>
      <Button disabled={busy} onClick={() => setExpired(!expired)}>{expired ? '仅看有效记忆' : '包含过期记忆'}</Button>
      <Button disabled={busy} onClick={exportRecords}>导出记忆</Button>
    </View>
    {error && <Button onClick={() => load()}>{error} · 重试</Button>}
    {!busy && !error && !rows.length && <Text className='ev-hint'>还没有记忆，想记的时候再来。</Text>}
    {rows.map(m => <View key={m.memory_id} className='ev-item'>
      <Text className='ev-hint'>{m.date} · {m.fields.verbatim ? '随记' : labels[m.topic]} · {m.status === 'expired' ? '已过期' :
        m.valid_until ? '短期' : m.kind === 'episodic' ? '历史记录' : '长期'}</Text>
      <Text>{detail(m)}</Text>
      <View className='ev-row'>
        {m.source !== 'proposal' && <Button disabled={busy} onClick={() => edit(m)}>纠正</Button>}
        <Button disabled={busy} onClick={() => erase(m)}>删除</Button>
      </View>
    </View>)}
    {more && <Button disabled={busy} onClick={() => load(rows.length)}>加载更多</Button>}
  </>
}

export function Growth() {
  const [result,setResult] = useState<WorkoutProgress>()
  const [error,setError] = useState('')
  useEffect(() => {
    workoutApi.progress().then(setResult).catch(e => setError(errorMessage(e,'暂时无法读取进度。')))
  },[])
  return <>
    {error && <Text className='ev-warning'>{error}</Text>}
    {result && <View className='ev-item'>
      <Text className='ev-hint'>最近 {result.weeks} 周</Text>
      <Text className='ev-heading'>训练 {result.total_sessions} 次 · 完成 {result.total_sets} 组</Text>
      <Text>{result.total_reps} 次动作 · {result.total_volume_kg} kg 训练量</Text>
    </View>}
    <Button className='ev-link' onClick={() => open('history')}>训练历史 ›</Button>
    <Button className='ev-link' onClick={() => open('weight')}>体重与趋势 ›</Button>
    <Button className='ev-link' onClick={() => tab('nutrition')}>饮食与营养 ›</Button>
    <Button className='ev-link' onClick={() => tab('me')}>个人档案与健康限制 ›</Button>
  </>
}
