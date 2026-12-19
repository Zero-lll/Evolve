import { useEffect, useRef, useState } from 'react'
import { Button, Switch, Text, Textarea, View } from '@tarojs/components'
import Taro, { useDidHide } from '@tarojs/taro'
import { ApiRequestError, errorMessage } from '../../core/request'
import { evolveApi, type Memory, type Preview } from '../api'
import { record, type Recording } from './record'

import { journal, type Pending } from './recovery'
import { canAdjust, planDate } from '../plans/flow'
import { detail, labels } from '../format'

type Props = { voice: boolean; old?: Memory; initial?: string; allowAuto: boolean; close: (saved: boolean, feedback?: string, date?:string) => void }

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

export default function Capture({voice,old,initial,close,allowAuto}: Props) {
  const [recovery]=useState(()=>journal().read())
  const replaceId=old?.memory_id || recovery?.replaceId
  const [saved]=useState(()=>journal(replaceId))
  const conflict=!!old && !!recovery && recovery.replaceId!==old.memory_id
  const [pending,setPending]=useState<Pending|undefined>(recovery?.pending)
  const [text,setText]=useState(recovery?.text ?? initial ?? old?.evidence ?? '')
  const [warning,warn]=useState('')
  const [audio,setAudio]=useState<ArrayBuffer>()
  const noteMode=useRef(!!recovery?.note || !!old?.fields.verbatim)
  function persist(value:string,request?:Pending){
    if(!saved.store(value,request,noteMode.current))warn('本机无法保存草稿，请保持页面打开。')
  }
  function edit(value:string){
    setText(value)
    persist(value)
  }
  const [draft, setDraft] = useState<Preview>()
  const [followUp,setFollowUp]=useState('')
  const [auto,setAuto] = useState(true)
  const adjustable = allowAuto && !replaceId && canAdjust(draft)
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
    setAudio(undefined)
    if (recording.current || locked.current || !saved.active()) return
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
        done: wav => { void transcribe(wav,id) }
      })
    } catch { failed() }
  }
  async function transcribe(wav:ArrayBuffer,id:number){
    if(generation.current!==id || !saved.active())return
    setAudio(undefined)
    setPhase('sending')
    setError('')
    try {
      const result=await evolveApi.transcribe(wav)
      if(generation.current!==id || !saved.active())return
      edit(text ? text+'，'+result.text : result.text)
      setOriginal(result.text)
    } catch(e){
      if(generation.current===id && saved.active()){
        setAudio(wav)
        setError(errorMessage(e,'转写中断，可重试或打字。'))
      }
    } finally {if(generation.current===id)cancelVoice()}
  }
  function interrupt(){
    if(phase==='listening')recording.current?.finish()
    if(phase==='starting'){cancelVoice();setError('录音中断，请重新录制或打字。')}
  }
  useDidHide(interrupt)
  useEffect(()=>{
    if(process.env.TARO_ENV!=='h5')return
    const hide=()=>{if(document.hidden)interrupt()}
    document.addEventListener('visibilitychange',hide)
    return ()=>document.removeEventListener('visibilitychange',hide)
  },[phase])
  useEffect(() => {
    if (voice && !recovery) start()
    return cancelVoice
  }, [])

  async function run(task: () => Promise<void>) {
    if (locked.current || !saved.active()) return
    locked.current = true
    setBusy(true)
    setError('')
    try { await task() }
    catch (e) { setError(errorMessage(e,'操作失败，请稍后重试。')) }
    finally { locked.current = false; setBusy(false) }
  }
  const [duplicate,setConflict]=useState<Preview['conflict']>()
  function preview(note: boolean, resolution?:import('../api').Resolution, extra=false) {
    setConflict(undefined)
    if (!text.trim()) return setError('先写一句想记住的事吧。')
    void run(async () => {
      noteMode.current=note
      persist(text)
      const source = !original ? 'text' : original === text ? 'voice' : 'voice_edited'
      const result = await evolveApi.preview(text.trim(), source, replaceId, note, flow.current, Math.min(86400000, Math.max(0, Date.now() - opened.current)),resolution,extra)
      if(result.conflict){setDraft(undefined);setConflict(result.conflict)}
      if (result.questions.length) setError(result.questions.join(' '))
      else setDraft(result)
    })
  }
  function completed(message:string,date?:string){
    if(!saved.active())return
    saved.store('')
    close(true,message,date)
  }
  async function confirm(request:Pending){
    setPending(request)
    persist(text,request)
    const result=await evolveApi.decide(request.id,request.version,'confirm',request.auto)
    if(result.status!=='applied')throw new Error('请核对保存状态。')
    if (result.planning_question && saved.active()) {
      saved.store('')
      setPending(undefined)
      setDraft(undefined)
      setText('')
      setOriginal('')
      opened.current=Date.now()
      flow.current=Date.now().toString(16)+Math.random().toString(16).slice(2).padEnd(12,'0')
      setFollowUp(result.planning_question)
      return
    }
    completed(result.planning_review?'已记下，多日调期请到今日计划确认':result.adjustment?'已记下，短期计划已自动调整':result.adjustment_skipped?'已记下，请核对计划':draft?captureFeedback(draft):'已确认保存',result.planning_review?.day || result.adjustment?.day || request.date)
  }
  function reconcile(retry=false){
    if(!pending)return
    void run(async()=>{
      const result=await evolveApi.captureStatus(pending.id).catch(e=>{
        if(e instanceof ApiRequestError && e.statusCode===404)return {status:'missing',version:0}
        throw e
      })
      if(result.status==='applied')return completed('已保存，无需重复提交',pending.date)
      if(result.status==='pending_confirmation' && result.version===pending.version){
        if(retry)return confirm(pending)
        setError('还没有确认保存，可以重试原请求。')
        return
      }
      setPending(undefined)
      setDraft(undefined)
      if(!conflict)persist(text)
      setError('原预览已失效，文字已保留。请重新预览。')
    })
  }
  function decide(action:'confirm'|'reject',leave=false){
    cancelVoice()
    void run(async()=>{
      if(draft?.proposal_id && draft.version){
        if(action==='confirm')return confirm({id:draft.proposal_id,version:draft.version,auto:adjustable&&auto,date:planDate(draft)})
        try{ await evolveApi.decide(draft.proposal_id,draft.version,'reject') }
        catch{ Taro.showToast({title:'预览过期后自动失效',icon:'none'}) }
      }
      if(leave){saved.store('');close(Boolean(followUp))}
      else setDraft(undefined)
    })
  }
  if(conflict && !pending)return <View className='ev-content'>
    <Text>还有一份未保存的{recovery?.replaceId?'纠正':'记录'}草稿。请从原入口继续，或丢弃后重新开始。</Text>
    <Button onClick={()=>close(false)}>返回</Button>
    <Button onClick={async()=>{if((await Taro.showModal({title:'丢弃上次草稿？',content:'丢弃后无法恢复。'})).confirm){saved.store('');close(false)}}}>丢弃草稿</Button>
  </View>
  return <View className='ev-content'>
    <View className='ev-row'>
      <Text className='ev-title'>{pending?'核对保存结果':replaceId ? '纠正记忆' : draft ? '确认一下' : '记一笔'}</Text>
      <Button disabled={busy} onClick={async()=>{
        if(pending)return close(false)
        if(followUp && !text.trim())return completed('已记下，计划未变')
        if(text.trim() && text!==old?.evidence && !(await Taro.showModal({title:'丢弃这次输入？',content:'取消后将清除本机草稿。',confirmText:'丢弃',cancelText:'继续编辑'})).confirm)return
        decide('reject',true)
      }}>{pending?'稍后核对':'取消'}</Button>
    </View>
    {!!followUp && !draft && !pending && <Text className='ev-hint'>已记下，计划未变。{followUp}</Text>}
    {!!warning && <Text className='ev-warning'>{warning}</Text>}
    {pending ? <>
      <Text className='ev-hint'>{busy?'正在确认保存…':'上次保存结果尚未确认。重试会先查询原记录，不会另建一条。'}</Text>
      <Button disabled={busy} onClick={()=>reconcile()}>查询保存结果</Button>
      <Button className='ev-primary' disabled={busy} onClick={()=>reconcile(true)}>核对并重试</Button>
    </> : phase !== 'idle' ? <View className='ev-listening'>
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
      {!replaceId && draft.events.some(x=>x.topic==='workout' && !x.resolution && !x.replaces && x.operation!=='DELETE') && <View className='ev-row'>
        <Text className='ev-hint'>额外训练，不计入计划完成度</Text>
        <Switch checked={draft.events.some(x=>x.attribution==='extra')} disabled={busy} color='#52745c' onChange={e=>preview(false,undefined,e.detail.value)} />
      </View>}
      {adjustable && <View className='ev-row'>
        <Text className='ev-hint'>这次允许教练调整未来 7 天 · 可撤销</Text>
        <Switch checked={auto} disabled={busy} color='#52745c' onChange={e=>setAuto(e.detail.value)} />
      </View>}
      <Button className='ev-primary' disabled={busy} onClick={() => decide('confirm')}>{draft.events.some(x => x.operation === 'DELETE') ? '确认删除' : '确认记录'}</Button>
      <Button disabled={busy} onClick={() => decide('reject')}>返回修改</Button>
    </> : <>
      {recovery && <Text className='ev-hint'>已恢复本机草稿，请核对后再保存。{noteMode.current?'上次选择了只作随记。':''}</Text>}
      {audio && <Button onClick={()=>void transcribe(audio,++generation.current)}>重试转写本段录音</Button>}
      <Textarea className='ev-field' maxlength={800} value={text} disabled={busy}
        placeholder='今天做了什么，或者有什么感受？' onInput={e => {setConflict(undefined);edit(e.detail.value)}} />
      {duplicate && <View className='ev-item'>
        {duplicate.rows.map(row=><View key={row.id}>
          <Text className='ev-hint'>{row.label}</Text>
          <Button disabled={busy} onClick={()=>preview(false,{action:'append',target:row.id,version:duplicate.version})}>把本次输入作为追加组</Button>
          <Button disabled={busy} onClick={()=>preview(false,{action:'correct',target:row.id,version:duplicate.version})}>用本次输入替换这条的全部组</Button>
        </View>)}
        {duplicate.can_plan && <Button disabled={busy} onClick={()=>preview(false,{action:'planned',version:duplicate.version})}>这次按计划训练</Button>}
        <Button disabled={busy} onClick={()=>preview(false,{action:'separate',version:duplicate.version})}>额外训练，不计入计划完成度</Button>
        <Button disabled={busy} onClick={()=>{setConflict(undefined);setError('')}}>取消保存</Button>
      </View>}
      <View className='ev-row'>
        <Button disabled={busy} onClick={start}>语音输入</Button>
        {!replaceId && <Button disabled={busy} onClick={() => preview(!noteMode.current)}>{noteMode.current?'改作训练记录':'只作随记'}</Button>}
      </View>
      <Button className='ev-primary' disabled={busy} onClick={() => preview(noteMode.current || Boolean(old?.fields.verbatim))}>{noteMode.current?'预览随记':'预览记录'}</Button>
      {!!text.trim() && <Button disabled={busy} onClick={()=>{if(saved.store(text,undefined,noteMode.current))close(false);else warn('本机无法保存草稿，请保持页面打开。')}}>保留草稿，稍后再记</Button>}
      <Text className='ev-hint'>文字草稿暂存本机，超过 24 小时后再次打开时清除，取消、保存或退出账号后清除。录音只在本页临时保留。</Text>
    </>}
    {error && <Text className='ev-warning'>{error}</Text>}
  </View>
}
