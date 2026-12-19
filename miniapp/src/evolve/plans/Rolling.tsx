import { useState, useEffect } from 'react'
import { Button, Text, View, Input } from '@tarojs/components'
import Taro from '@tarojs/taro'
import { errorMessage } from '../../core/request'
import { evolveApi, type Roll, type ExerciseLine } from '../api'
import { workoutApi } from '../../services/workouts'
import { openPage, tab } from '../navigation'

function executionText(entry: Roll['history'][number]) {
  const c = entry.completion
  if (!c || !c.planned) return entry.executed ? '已完成' : '尚未核实完成'
  const label = '已核实 ' + c.matched + '/' + c.planned + ' 组达标'
  if (c.status === 'complete') return label
  const reasons: Record<string, string> = {
    sets: '组数不足', reps: '次数未达标', weight: '重量未达标',
    missing_weight: '重量未记录', missing: '缺少动作记录',
    unsupported: '次数目标待核对', joint: '重量和次数未在同一组达标'
  }
  return [label, ...c.issues.map(x => reasons[x]).filter(Boolean)].join(' · ')
}

function lines(list: ExerciseLine[]) {
  return list.map(x=>x.name+' '+(x.weight==null?'':x.weight+'kg · ')+x.sets+' 组 × '+x.reps).join('，') || '休息'
}

export function Rolling({data,initial,update,record,growth,autoEnabled}:{
  data: Roll; initial:number; autoEnabled:boolean; update:(w:Roll)=>void;record:(text:string)=>void;growth:()=>void
}) {
  const [index,pick]=useState(initial)
  const [edit,toggle]=useState(false)
  const [log,history]=useState(false)
  const [pending,setPending]=useState(false)
  const [message,hint]=useState('')
  const [minutes,setMinutes]=useState('20')
  const kinds:Record<string,string>={SHORTEN:'精简',REDUCE:'减量',POSTPONE:'延期',RESCHEDULE:'多日重排',SWAP:'交换',REORDER:'换序'}
  const paused=data.paused_actions || []
  const [trial,showTrial]=useState(false)
  const d=data.week[index]
  const proposal=d.proposal
  const all=data.candidates||[]
  const rhythm=all.find(x=>x.action_type==='RHYTHM')
  const choice=data.assistant?.output?.choice
  const options=all.filter(x=>x.day===d.date).sort((a,b)=>Number(b.id===choice)-Number(a.id===choice))
  const automatic=data.history.find(x=>x.automatic && x.id===d.override)
  useEffect(()=>{
    if(data.trial && (data.follow || proposal.action!=='keep')) void evolveApi.seen(d.date).catch(()=>undefined)
  },[d.date,data.revision])
  async function change(action:string,target?:string,limit?:number) {
    if(pending) return
    if(['candidate','move','swap','replace','rest','short','reverse','undo'].includes(action)) {
      const result=await Taro.showModal({title:'确认这次临时调整？',content:action==='candidate'?(options.find(x=>x.id===target)?.reason||d.date)+' 总计划不变。':d.date+(target?' → '+target:'')+'，总计划保持不变。'})
      if(!result.confirm) return
    }
    setPending(true)
    hint('')
    try {
      if(action==='start' && data.base){
        if(!data.active_session)await workoutApi.start(data.base.id,data.weekday,data.revision)
        await openPage('workout-active')
        return
      }
      const result=await evolveApi.change({day:d.date,action,...(['candidate','pass_rhythm'].includes(action)?{candidate_id:target}:{target}),limit,revision:data.revision,request_id:Date.now()+'_'+Math.random().toString(36).slice(2)})
      update(result)
      toggle(false)
      if(action==='pass_rhythm')hint('本次保留原安排。')
      if(action==='undo' && automatic)hint('已撤销，接下来 7 天同类调整会先问你。')
      if(action==='bad_plan'||action==='bad_memory')hint('已记入试用报告')
    } catch(e) {
      hint(errorMessage(e,'暂时无法调整'))
      try { update(await evolveApi.rolling()) } catch {}
    } finally {setPending(false)}
  }
  async function exportTrial() {
    try {
      const report=await evolveApi.trial()
      await Taro.setClipboardData({data:JSON.stringify(report,null,2)})
      hint('脱敏统计已复制，不含训练原文')
    } catch {hint('复制失败，请检查剪贴板权限')}
  }
  const button=(label:string,action:string,target?:string,limit?:number)=>
    <Button key={action+(target||'')} disabled={pending} className='ev-link' onClick={()=>change(action,target,limit)}>{label}</Button>
  return <>
    <View className='ev-days ev-dates'>{data.week.map((x,i)=>
      <Button key={x.date} className={i===index?'kept':''} onClick={()=>{pick(i);toggle(false);hint('')}}>
        {i===0?'今天':i===1?'明天':x.date.slice(8)}<Text>{x.running?'训练中':x.done?'已记录':x.locked?'锁定':x.proposal.action!=='keep'||all.some(c=>c.day===x.date&&c.action_type!=='REVIEW_LONG_TERM')?'待定':x.override?'已调':x.items.length?'训练':'休息'}</Text>
      </Button>)}</View>
    {index===0 && data.rhythm_result && <Text className='ev-hint'>{data.rhythm_result}</Text>}
    {index===0 && rhythm && rhythm.day!==d.date && <Button className='ev-link' onClick={()=>{pick(data.week.findIndex(x=>x.date===rhythm.day));toggle(false);hint('')}}>看看 {rhythm.day.slice(5)} 的调期建议 ›</Button>}
    {!!data.active_session && <Button className='ev-primary' disabled={pending} onClick={()=>openPage('workout-active')}>继续逐组训练</Button>}
    <View className='ev-item'>
      <Text className='ev-hint'>{d.date} · {d.running?'正在训练':d.done?'已有完成记录':automatic?(automatic.automatic==='model'?'DeepSeek 自动调整':'本地教练自动调整'):d.override?'已确认调整':'原计划'} {data.preferred?' · '+data.preferred:''}</Text>
      <Text className='ev-heading'>{d.theme}{d.minutes?' · 约 '+d.minutes+' 分钟':''}</Text>
      {d.items.map((x,i)=><Text className='ev-line' key={i}>{lines([x])} · 休息 {x.rest} 秒</Text>)}
      {d.why && <Text className='ev-hint'>{d.why} · 原安排 {lines(d.base)}</Text>}
      {automatic?.undoable && button('撤销自动调整','undo')}
      {data.blocked && <Text className='ev-warning'>请先核对训练限制和近期反馈，暂不开始或调整训练。</Text>}
      {d.cap!=null && <Text className='ev-hint'>可用时间 {d.cap} 分钟</Text>}

      {options.length>0 && <Text className='ev-hint'>{options.some(x=>x.id===choice)?'DeepSeek 推荐 · 已通过本地约束检查':'本地规划 · 等你确认'}</Text>}
      {options.filter(x=>x.action_type!=='REVIEW_LONG_TERM' && (x.action_type!=='ASK'||x.reason!==proposal.reason)).map(x=><View className='ev-choice' key={x.id}>
        <Text className='ev-line'>{x.id===choice?'推荐 · ':''}{x.reason}</Text>
        {x.action_type==='RESTORE'?button('确认恢复调整前的安排','undo'):['ASK','PROGRESS'].includes(x.action_type)?
          <Button className='ev-link' onClick={()=>record('')}>补充记录</Button>:<>
          {x.observed_dates && <Text className='ev-hint'>依据记录 {x.observed_dates.map(day=>day.slice(5)).join('、')}</Text>}
          {x.affected_dates.map(k=><Text className='ev-hint' key={k}>{k.slice(5)} · {lines(x.original_plan[k])} → {lines(x.proposed_plan[k])}</Text>)}
          {button((x.affected_dates.length>1 && x.action_type==='SHORTEN'?'确认多日精简':({RHYTHM:'这次试试调期',REST:'确认本次休息',SHORTEN:'确认精简',REDUCE:'确认减量',POSTPONE:'确认延期',SWAP:'确认交换',RESCHEDULE:'确认多日重排',REORDER:'确认换序',SUBSTITUTE:'确认替换'} as Record<string,string>)[x.action_type]||'接受这次调整'),'candidate',x.id)}
        {x.action_type==='RHYTHM' && button('这次不调','pass_rhythm',x.id)}
        </>}
      </View>)}
      {proposal.action!=='keep' && <>
        {!options.some(x=>x.reason===proposal.reason && x.action_type!=='ASK') && <Text className='ev-line'>{proposal.reason}</Text>}
        {d.sources.map((s,i)=><Text key={i} className='ev-hint'>依据 · {s}</Text>)}
        {proposal.action!=='ask' && !options.some(x=>['REST','SHORTEN','REDUCE'].includes(x.action_type)) && <>
          <Text className='ev-heading'>建议 · {d.estimate?d.estimate+' 分钟':'休息'}</Text>
          <Text>{lines(proposal.items)}</Text>
          <Button disabled={pending} className='ev-primary' onClick={()=>change('accept')}>接受这次调整</Button>
        </>}
        {button('保持原计划','keep')}
      </>}
      {!data.blocked && !d.done && !d.running && <>
        {index===0 && d.items.length>0 && !data.active_session && (d.cap!=null && d.minutes>d.cap
          ? <Text className='ev-hint'>原计划超出可用时间，请先调整训练或纠正时间。</Text> : button('开始训练','start'))}
        {index===0 && d.items.length>0 && !data.active_session && <Button className='ev-link' onClick={()=>record(d.items.map(x=>x.name).join('，'))}>已练完，快捷记录</Button>}
        {button(d.locked?'解锁这天':'锁定这天',d.locked?'unlock':'lock')}
        {!d.locked && <Button className='ev-link' onClick={()=>toggle(!edit)}>{edit?'收起':'临时修改 ›'}</Button>}
        {edit && !d.locked && <>
          {d.items.length>0 && <>
            <Input className='ev-hint' type='number' value={minutes} onInput={e=>setMinutes(e.detail.value)}/>
            {button('精简至 '+minutes+' 分钟','short',undefined,Number(minutes))}
            {button('这次休息','rest')}
            {d.items.length>1 && button('反转动作顺序','reverse')}
            {data.week.map((x,i)=>i!==index&&!x.locked&&!x.done&&(x.items.length?
              <View key={x.date}>{button('与 '+x.date.slice(5)+' 调换训练日','swap',x.date)}
              {button('首项改为 '+x.items[0].name,'replace',x.date)}</View>
              :i>index&&button('延期至 '+x.date.slice(5),'move',x.date)))}
          </>}
          {!automatic && data.history.some(h=>h.undoable&&h.id===d.override)&&button('撤销上次调整','undo')}
        </>}
      </>}

    </View>
    <View className='ev-item'>
      <Text className='ev-hint'>明天 · {data.tomorrow.theme} {data.tomorrow.proposal.action!=='keep'?' · 有建议待确认':''}</Text>
      <Text>下次训练 · {data.next_training ? data.next_training.date.slice(5)+' '+data.next_training.theme:'七天内暂无安排'}</Text>
      {data.weekly && <Button className='ev-link' onClick={growth}>查看每周 {data.weekly} 练的长期建议 ›</Button>}
      {data.follow && <><Text>{data.follow}</Text><Button className='ev-link' onClick={()=>record('')}>说说近况</Button>{button('今天先不问','dismiss')}</>}
      {autoEnabled && paused.length>0 && <View className='ev-claim'>
        <Text className='ev-hint'>你最近撤销过{paused.map(k=>kinds[k]||k).join('、')}。撤销后 7 天内，同类调整只给建议。</Text>
        {button('提前恢复这些自动调整','resume_edits')}
      </View>}
      {button(autoEnabled?'关闭自动调整':'开启自动调整',autoEnabled?'auto_off':'auto_on')}
      <Text className='ev-hint'>{autoEnabled?'确认新记录后，教练可调整未来 7 天。总计划不变。':'只给建议，等你确认。开启后仅对新记录生效。'}</Text>
      {button(data.muted?'开启追问':'关闭追问',data.muted?'resume':'mute')}
      <Button className='ev-link' onClick={()=>history(!log)}>计划变化记录 {log?'−':'+'}</Button>
      {log && (data.history.length ? data.history.map(x=><View key={x.id} className='ev-claim'>
        <Text>{x.at.slice(0,10)} · {x.reason}</Text>
        {x.days.map(k=><Text key={k} className='ev-hint'>{k.slice(5)} · {lines(x.before[k])} → {lines(x.after[k])}</Text>)}
        <Text className='ev-hint'>{x.valid?(x.automatic?'自动调整':'已确认'):'已撤销或依据失效'} · {executionText(x)} · {x.undoable?'可撤销':'不可撤销'}</Text>
      </View>):<Text className='ev-hint'>还没有临时调整。</Text>)}
      <Button className='ev-link' onClick={()=>showTrial(!trial)}>个人试用与反馈 ›</Button>
      {trial && <>
        <Text className='ev-hint'>使用独立个人账号，先在档案设置目标、限制与器械，再建立计划。常用时间和训练历史可以用「记一笔」补充。</Text>
        <Button className='ev-link' onClick={()=>tab('me')}>个人档案</Button>
        <Button className='ev-link' onClick={()=>openPage('plan-builder')}>创建总计划</Button>
        {data.trial?<>{button('反馈一次不合理调整','bad_plan')}{button('反馈一次记忆错误','bad_memory')}
          <Button className='ev-link' onClick={exportTrial}>复制脱敏试用报告</Button></>:button('开启 14 天个人试用','trial')}
      </>}
      {message && <Text className='ev-warning'>{message}</Text>}
    </View>
  </>
}
