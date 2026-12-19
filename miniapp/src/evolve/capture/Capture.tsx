import { useEffect, useRef, useState } from 'react'
import { Button, Switch, Text, Textarea, View } from '@tarojs/components'
import Taro, { useDidHide } from '@tarojs/taro'
import { errorMessage } from '../../core/request'
import { evolveApi, type Memory, type Preview } from '../api'
import { record, type Recording } from './record'

import { detail, labels } from '../format'

type Props = { voice: boolean; old?: Memory; initial?: string; close: (saved: boolean, feedback?: string) => void }

function captureFeedback(draft: Preview) {
  const events = draft.events
  if (events.some(x => x.operation === 'DELETE')) return '已撤销这条记录'
  if (events.some(x => x.operation === 'UPDATE')) return '已更新，之后会按新记录来'
  const movement = events.find(x => x.topic === 'workout')
  const goal = events.find(x => x.topic === 'goal')
  if (goal) return '记住了，后续建议会参考你的目标'
  if (events.some(x => ['sleep','effort','energy','state'].includes(x.topic))) return '已记下近况，只在短期内参考'
  if (movement) return '已记下' + movement.fields.exercise + '，可在成长里回看'
  return '已记下'
}

export default function Capture({voice,old,initial,close}: Props) {
  const [text, setText] = useState(initial ?? old?.evidence ?? '')
  const [draft, setDraft] = useState<Preview>()
  const [auto,setAuto] = useState(() => Taro.getStorageSync('evolve.autoPlan') !== 'off')
  const adjustable = !old && draft?.events.some(e=>['available_time','workout_skip','subjective_fatigue','sleep','schedule_constraint','effort','state'].includes(e.topic)) && !draft.events.some(e=>e.operation==='DELETE'||e.topic==='correction')
  const [original, setOriginal] = useState('')
  const [phase, setPhase] = useState<'idle' | 'starting' | 'listening' | 'sending'>('idle')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const recording = useRef<Recording>()
  const generation = useRef(0)
  const locked = useRef(false)
  const opened = useRef(Date.now())
  const flow = useRef(Date.now().toString(16) + Math.random().toString(16).slice(2).padEnd(12, '0'))

  function cancelVoice() {
    generation.current++
    recording.current?.cancel()
    recording.current = undefined
    setPhase('idle')
  }
  function start() {
    if (recording.current || locked.current) return
    const id = ++generation.current
    setPhase('starting')
    setError('')
    const failed = () => {
      if (generation.current !== id) return
      cancelVoice()
      setError('麦克风不可用，请检查录音权限，或直接打字。')
    }
    try {
      recording.current = record({
        failed,
        ready: () => { if (generation.current === id) {
          setPhase('listening')
          void evolveApi.voiceStart(flow.current).catch(() => undefined)
        } },
        done: async wav => {
          if (generation.current !== id) return
          setPhase('sending')
          try {
            const result = await evolveApi.transcribe(wav)
            if (generation.current !== id) return
            setText(text ? text + '，' + result.text : result.text)
            setOriginal(result.text)
          } catch (e) {
            if (generation.current === id) setError(errorMessage(e,'未能转写，请重试或打字。'))
          } finally {
            if (generation.current === id) cancelVoice()
          }
        }
      })
    } catch { failed() }
  }
  useDidHide(() => cancelVoice())
  useEffect(() => {
    if (voice) start()
    return cancelVoice
  }, [])

  async function run(task: () => Promise<void>) {
    if (locked.current) return
    locked.current = true
    setBusy(true)
    setError('')
    try { await task() }
    catch (e) { setError(errorMessage(e,'操作失败，请稍后重试。')) }
    finally { locked.current = false; setBusy(false) }
  }
  function preview(note: boolean) {
    if (!text.trim()) return setError('先写一句想记住的事吧。')
    void run(async () => {
      const source = !original ? 'text' : original === text ? 'voice' : 'voice_edited'
      const result = await evolveApi.preview(text.trim(), source, old?.memory_id, note, flow.current, Math.min(86400000, Math.max(0, Date.now() - opened.current)))
      if (result.questions.length) setError(result.questions.join(' '))
      else setDraft(result)
    })
  }
  function decide(action: 'confirm' | 'reject', leave = false) {
    cancelVoice()
    void run(async () => {
      let adjusted=false
      if (draft?.proposal_id && draft.version) {
        try {
          const result=await evolveApi.decide(draft.proposal_id, draft.version, action, action==='confirm' && !!adjustable && auto)
          adjusted=!!result.adjustment
        } catch (e) {
          if (action === 'confirm') throw e
          Taro.showToast({title:'预览未撤回，过期后失效',icon:'none'})
        }
      }
      if (leave || action === 'confirm') close(action === 'confirm', adjusted?'已记下，短期计划已自动调整':draft && captureFeedback(draft))
      else setDraft(undefined)
    })
  }
  return <View className='ev-content'>
    <View className='ev-row'>
      <Text className='ev-title'>{old ? '纠正记忆' : draft ? '确认一下' : '记一笔'}</Text>
      <Button disabled={busy} onClick={() => decide('reject', true)}>取消</Button>
    </View>
    {phase !== 'idle' ? <View className='ev-listening'>
      <Text>{phase === 'listening' ? '在听，慢慢说。' : phase === 'sending' ? '正在本地转写…' : '正在打开麦克风…'}</Text>
      <Text className='ev-hint'>最多 30 秒，转写后可以修改</Text>
      {phase === 'listening' && <Button className='ev-primary' onClick={() => recording.current?.finish()}>说好了</Button>}
      <Button onClick={cancelVoice}>改用打字</Button>
    </View> : draft ? <>
      {draft.assistant && <Text className='ev-hint'>{draft.assistant.output?'DeepSeek · '+draft.assistant.output.answer:'本地规则 · 模型未参与'}</Text>}
      {draft.events.map((x,i) => <View key={i} className='ev-item'>
        <Text className='ev-hint'>{x.date} · {x.fields.verbatim ? '随记' : labels[x.topic]}{x.ttl_days ? ' · 有效 ' + x.ttl_days + ' 天' : ''}</Text>
        <Text>{detail(x)}</Text>
        {x.previous_text && <Text className='ev-warning'>{x.operation === 'DELETE' ? '将删除这条记录及关联补记' : '将替换「' + x.previous_text + '」'}</Text>}
      </View>)}
      {adjustable && <View className='ev-row'>
        <Text className='ev-hint'>确认后自动调整未来 7 天 · 可撤销</Text>
        <Switch checked={auto} disabled={busy} color='#52745c' onChange={e=>{setAuto(e.detail.value);Taro.setStorageSync('evolve.autoPlan',e.detail.value?'on':'off')}} />
      </View>}
      <Button className='ev-primary' disabled={busy} onClick={() => decide('confirm')}>{draft.events.some(x => x.operation === 'DELETE') ? '确认删除' : '确认记录'}</Button>
      <Button disabled={busy} onClick={() => decide('reject')}>返回修改</Button>
    </> : <>
      <Textarea className='ev-field' maxlength={800} value={text} disabled={busy}
        placeholder='今天做了什么，或者有什么感受？' onInput={e => setText(e.detail.value)} />
      <View className='ev-row'>
        <Button disabled={busy} onClick={start}>语音输入</Button>
        {!old && <Button disabled={busy} onClick={() => preview(true)}>只作随记</Button>}
      </View>
      <Button className='ev-primary' disabled={busy} onClick={() => preview(Boolean(old?.fields.verbatim))}>预览记录</Button>
      <Text className='ev-hint'>例如，卧推 60 公斤 4 组，每组 8 次，最后一组很吃力。</Text>
    </>}
    {error && <Text className='ev-warning'>{error}</Text>}
  </View>
}
