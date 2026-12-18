import { useEffect, useRef, useState } from 'react'
import { Button, Text, Textarea, View } from '@tarojs/components'
import Taro, { useDidHide } from '@tarojs/taro'
import { errorMessage } from '../../core/request'
import { evolveApi, type Memory, type Preview } from '../../services/evolve'
import { record, type Recording } from './record'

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

type Props = { voice: boolean; old?: Memory; initial?: string; close: (saved: boolean) => void }

export default function Capture({voice,old,initial,close}: Props) {
  const [text, setText] = useState(initial ?? old?.evidence ?? '')
  const [original, setOriginal] = useState('')
  const [phase, setPhase] = useState<'idle' | 'starting' | 'listening' | 'sending'>('idle')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [draft, setDraft] = useState<Preview>()
  const recording = useRef<Recording>()
  const generation = useRef(0)
  const locked = useRef(false)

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
        ready: () => { if (generation.current === id) setPhase('listening') },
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
      const result = await evolveApi.preview(text.trim(), source, old?.memory_id, note)
      if (result.questions.length) setError(result.questions.join(' '))
      else setDraft(result)
    })
  }
  function decide(action: 'confirm' | 'reject', leave = false) {
    cancelVoice()
    void run(async () => {
      if (draft?.proposal_id && draft.version) {
        try {
          await evolveApi.decide(draft.proposal_id, draft.version, action)
        } catch (e) {
          if (action === 'confirm') throw e
          Taro.showToast({title:'预览未撤回，过期后失效',icon:'none'})
        }
      }
      if (leave || action === 'confirm') close(action === 'confirm')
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
      {draft.events.map((x,i) => <View key={i} className='ev-item'>
        <Text className='ev-hint'>{x.date} · {x.fields.verbatim ? '随记' : labels[x.topic]}{x.ttl_days ? ' · 有效 ' + x.ttl_days + ' 天' : ''}</Text>
        <Text>{detail(x)}</Text>
        {x.previous_text && <Text className='ev-warning'>将替换「{x.previous_text}」</Text>}
      </View>)}
      <Button className='ev-primary' disabled={busy} onClick={() => decide('confirm')}>确认记录</Button>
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
