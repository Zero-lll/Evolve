import { useState } from 'react'
import { Button, Text, View } from '@tarojs/components'
import { evolveApi, type Insights } from '../api'
import { errorMessage } from '../../core/request'

const titles: Record<string,string> = {
  time:'训练时段', weekly:'调整周频', sets:'减少组数', order:'调换顺序',
  duration:'延长训练', swap:'主动替换动作', morning:'早练', evening:'晚练'
}

export function Learning({ data,refresh }:{data:Insights['learning'];refresh:()=>void}) {
  const [open,setOpen]=useState(false)
  const [kind,choose]=useState('')
  const [busy,setBusy]=useState(false)
  const [message,setMessage]=useState('')
  if (!data) return null
  const options:Record<string,string>={...titles}
  Object.entries(data.movements || {}).forEach(([key,label])=>{ options[key]='替换'+label })
  async function send(action:string,subject?:string,version?:string,choice?:string) {
    if (busy) return
    setBusy(true)
    try {
      await evolveApi.learn(action,subject,version,choice)
      refresh()
    } catch(e) { setMessage(errorMessage(e,'未更新，请稍后再试。')) }
    finally { setBusy(false) }
  }
  return <View className='ev-claim'>
    <Button className='ev-fold' onClick={()=>setOpen(!open)}>从行为中学习<Text>{data.enabled?(open?'收起':'查看'):'已关闭'}</Text></Button>
    {open && <>
      {data.enabled && <>
        <Text className='ev-hint'>近 28 天内，取最近 6 次有效记录。只使用你采纳的发现，明确说过的偏好优先。</Text>
        {data.items.map(x=><View className='ev-claim' key={x.version}>
          <Text>{options[x.kind]} · {x.choice==='保留'?'倾向不调整':x.choice}</Text>
          <Text className='ev-hint'>{x.kind==='time'?'真实开始时间':['weekly','sets'].includes(x.kind)?'提案决定':'主动反馈'} · {x.n} 次中支持 {x.support.length} 次，反向 {x.against.length} 次 · {Math.round(x.confidence*100)}%</Text>
          {['weekly','sets'].includes(x.kind) && <Text className='ev-hint'>其中观察到后续执行 {x.executed} 次</Text>}
          {x.status==='explicit'?<Text className='ev-hint'>以你明确说过的偏好为准。</Text>:<>
            <Text className='ev-hint'>{x.status==='accept'?'已采纳':x.status==='correct'?'已停用。可在「记一笔」说出正确偏好。':x.status==='reject'?'已拒绝':'等你确认'}</Text>
            <View className='ev-switch'>
              <Button disabled={busy} onClick={()=>send('accept',x.kind,x.version)}>采纳</Button>
              <Button disabled={busy} onClick={()=>send('reject',x.kind,x.version)}>拒绝</Button>
              <Button disabled={busy} onClick={()=>send('correct',x.kind,x.version)}>纠正</Button>
            </View>
          </>}
        </View>)}
        <Button className='ev-link' onClick={()=>choose(kind?'':'pick')}>补充一次选择 {kind?'−':'+'}</Button>
        {kind==='pick' && ['morning','evening','order','duration','swap',...Object.keys(data.movements || {})].map(key=><Button className='ev-link' key={key} onClick={()=>choose(key)}>{options[key]}</Button>)}
        {options[kind] && <>
          <Text>{options[kind]} · 这次怎么选？</Text>
          <View className='ev-switch'>
            <Button disabled={busy} onClick={()=>send('observe',kind,undefined,'采纳')}>愿意</Button>
            <Button disabled={busy} onClick={()=>send('observe',kind,undefined,'保留')}>不愿意</Button>
          </View>
          <Text className='ev-hint'>临时情况或器械不可用时请跳过，不计入偏好。</Text>
          {kind.startsWith('swap') && <Text className='ev-hint'>只记录你主动选择的替换，未完成的动作不会被自动视为不喜欢。</Text>}
          <Button className='ev-link' onClick={()=>choose('')}>跳过</Button>
        </>}
        <Text className='ev-hint'>关闭将清除这里的选择及确认，保留训练和原始记忆。重新开启后从头学习。</Text>
      </>}
      <Button disabled={busy} className='ev-link' onClick={()=>send(data.enabled?'off':'on')}>{data.enabled?'关闭并清除学习反馈':'开启学习'}</Button>
      {message && <Text className='ev-hint'>{message}</Text>}
    </>}
  </View>
}
