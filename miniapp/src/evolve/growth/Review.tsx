import { useEffect, useRef, useState } from 'react'
import { Button, Text, View } from '@tarojs/components'
import { errorMessage } from '../../core/request'
import { evolveApi, type Insights } from '../api'
import { day, reviewProposal } from '../navigation'
import { Learning } from './Learning'
import { labels } from '../format'

export function Review({about = false}: {about?: boolean}) {
  const [info, setInfo] = useState<Insights>()
  const [status, setStatus] = useState('')
  const [retry, setRetry] = useState(0)
  const [summary,setSummary]=useState('')
  const [busy, setBusy] = useState(false)
  const [view, setView] = useState<'weekly'|'timeline'>('weekly')
  const [keep,setKeep] = useState<number[]>([])
  const [count,setCount] = useState(8)
  const [editing,setEditing] = useState(false)
  const [expanded,setExpanded] = useState(false)
  const nonce=useRef('')
  useEffect(() => {
    let active=true
    setStatus('')
    setInfo(undefined)
    evolveApi.insights(about).then(data => {
      if (!active) return
      setInfo(data)
      setKeep(data.training_days.slice(0,data.suggested || 0))
    }).catch(e => { if (active) setStatus(errorMessage(e,'暂时无法读取。')) })
    return () => { active=false }
  },[retry,about])
  if (!info) return status
    ? <Button onClick={() => setRetry(n=>n+1)}>{status} · 重试</Button>
    : <Text className='ev-hint'>正在查看记录…</Text>
  const data=info
  const mayPreview=keep.length>0 && keep.length<data.training_days.length
  async function propose() {
    if (busy || !mayPreview) return
    setBusy(true)
    setStatus('')
    try {
      if (!nonce.current) nonce.current='days-'+Date.now()+'-'+Math.random().toString(16).slice(2)
      const p=await evolveApi.weekly(data.fingerprint,keep,nonce.current)
      await reviewProposal(p.id)
    } catch(e) { setStatus(errorMessage(e,'没能生成调整，请刷新再试。')) }
    finally { setBusy(false) }
  }
  if (about) return <View className='ev-item ev-about'>
    <Button className='ev-fold' onClick={() => setExpanded(!expanded)}>教练对我的了解<Text>{expanded?'收起':'展开'}</Text></Button>
    {expanded && <>
      <Learning data={data.learning} refresh={()=>setRetry(n=>n+1)} />
      {data.profile.length===0 && <Text className='ev-hint'>说说你的目标或习惯，确认后会在这里看到。</Text>}
      {data.profile.map(x=><View key={x.id} className='ev-claim'>
        <Text>{x.text}</Text><Text className='ev-hint'>{labels[x.topic]} · {x.date} · {x.source?.includes('voice')?'语音':'文字'} · 第 {x.version} 版</Text>
      </View>)}
      {data.patterns.map(x=><View key={x} className='ev-claim'>
        <Text className='ev-hint'>从记录中发现 · 待你确认</Text><Text>{x}</Text>
      </View>)}
      <Text className='ev-hint'>发现不会自动变成偏好。可用「记一笔」告诉教练，或在下面纠正和删除原记录。</Text>
    </>}
  </View>
  return <>
    <View className='ev-switch'>
      <Button className={view==='weekly'?'chosen':''} onClick={()=>setView('weekly')}>每周复盘</Button>
      <Button className={view==='timeline'?'chosen':''} onClick={()=>setView('timeline')}>成长时间线</Button>
    </View>
    {view==='weekly' ? <View className='ev-item ev-review'>
      <Button className='ev-link' disabled={busy} onClick={async()=>{setBusy(true);try{const r=await evolveApi.weeklySummary();setSummary(r.output?'DeepSeek · '+r.output.answer:'本地复盘 · 请查看下方四周记录')}catch{setSummary('暂时无法生成复盘')}finally{setBusy(false)}}}>听听教练怎么说</Button>
      {summary && <Text className='ev-line'>{summary}</Text>}
      <Text className='ev-hint'>{data.start} 至 {data.through} · 最近四个完整周</Text>
      {data.sample===0 ? <Text>前四个完整周没有训练记录。本周的训练会在下周纳入复盘。</Text> : <>
        <Text className='ev-heading'>平均每周 {data.average} 练</Text>
        <View className='ev-weeks'>{data.weeks.map((n,i)=><View key={i}>
          <Text>{n} 天</Text><View className='ev-bar' style={{height: (n*7+2)+'px'}} />
          <Text className='ev-hint'>{3-i===0?'上周':(4-i)+' 周前'}</Text>
        </View>)}</View>
        {data.completion_pct!==null && <Text>按当前每周 {data.target} 练，出勤完成率 {data.completion_pct}%</Text>}
        <Text className='ev-hint'>同日只计一次，每周最多计至目标。{data.linked_days? '有计划关联的 '+data.linked_days+' 天中，'+data.fully_executed_days+' 天练到了当次安排的所有动作。':'自由训练和补记只计出勤。'}</Text>
        {data.performance.slice(0,2).map(x=><Text className='ev-line' key={x.exercise}>{x.exercise} · {x.samples} 次记录，{x.first_kg || '自重'} → {x.latest_kg || '自重'}{x.peak_kg ? ' kg，最高 '+x.peak_kg+' kg' : ''}</Text>)}
        {data.weight_delta!==null && <Text className='ev-line'>体重变化 {data.weight_delta>0?'+':''}{data.weight_delta} kg</Text>}
        {data.decisions.accepted+data.decisions.rejected>0 && <Text className='ev-hint'>最近 90 天采纳 {data.decisions.accepted} 次，保留原计划 {data.decisions.rejected} 次。本窗口观察到 {data.decisions.observed} 个新计划的后续训练。</Text>}
      </>}
      <Learning data={data.learning} refresh={()=>setRetry(n=>n+1)} />
      {data.outcomes?.map(x=><Text className='ev-hint' key={x.id}>调整前一周训练 {x.before} 天，{x.week} 起一周按新计划训练 {x.after} 天。仅比较记录，未记录不代表未完成。</Text>)}
      {data.suggested ? <>
        <Text className='ev-heading'>试试每周 {data.suggested} 练？</Text>
        {!editing ? <Button className='ev-link' onClick={()=>setEditing(true)}>选择保留的训练日 ›</Button> : <>
          <Text className='ev-hint'>只保留下方选中的训练日。其他日的动作将移出后续计划，确认前可以查看差异。</Text>
          <View className='ev-days'>{data.training_days.map(d=><Button key={d} disabled={busy}
            className={keep.includes(d)?'kept':''} onClick={()=>{
              nonce.current=''
              setKeep(prev=>prev.includes(d)?prev.filter(x=>x!==d):[...prev,d])
            }}>{day[d]}</Button>)}</View>
          <Button className='ev-primary' disabled={busy||!mayPreview} onClick={propose}>{busy?'正在核对…':'预览调整 · 每周 '+keep.length+' 练'}</Button>
          <Button disabled={busy} onClick={()=>setEditing(false)}>暂不调整</Button>
        </>}
      </> : data.confidence==='不足' && <Text className='ev-hint'>记录还少，先不推断长期习惯。</Text>}
      {status && <Button onClick={()=>setRetry(x=>x+1)}>{status} · 刷新</Button>}
    </View> : <View>
      {data.patterns.length>0 && <View className='ev-item'>
        <Text className='ev-hint'>本周发现 · 等你核实</Text>
        {data.patterns.map(x=><Text key={x} className='ev-line'>{x}</Text>)}
      </View>}
      {!data.timeline.length && <Text className='ev-hint'>训练和目标的变化会出现在这里。</Text>}
      {data.timeline.slice(0,count).map(x=><View className='ev-item' key={x.id}>
        <Text className='ev-hint'>{x.date} · {x.kind==='training'?'训练':x.kind==='goal'?'目标':'计划反馈'}</Text>
        <Text>{x.text}</Text>
      </View>)}
      {count<data.timeline.length && <Button onClick={()=>setCount(x=>x+8)}>查看更早记录</Button>}
    </View>}
  </>
}
