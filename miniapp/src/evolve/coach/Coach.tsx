import { useRef, useState } from 'react'
import { Button, Input, Text, View } from '@tarojs/components'
import { errorMessage } from '../../core/request'
import { evolveApi, type Advice, type Dashboard } from '../api'
import { Permission } from './Permission'
import { reviewProposal, tab } from '../navigation'

export function Coach({state, refresh}: {state: Dashboard; refresh: () => Promise<void>}) {
  const [input, setInput] = useState('')
  const [question, setQuestion] = useState('')
  const [advice, setAdvice] = useState<Advice>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [privacy,showPrivacy]=useState(false)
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
        await reviewProposal(result.proposal.id)
      }
    } catch (e) { setError(errorMessage(e,'无法获取回答，请稍后再试。')) }
    finally { lock.current = false; setBusy(false) }
  }
  return <>
    {state.pending && <Button className='ev-item' onClick={() => reviewProposal(state.pending!)}>查看待确认调整 ›</Button>}
    {advice && <View className='ev-item'>
      <Text className='ev-heading'>{question}</Text>
      <Text>{advice.reply}</Text>
      <Text className='ev-hint'>{advice.assistant?.output?'DeepSeek · 只读建议':'本地规则'}</Text>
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
    {(advice ? ['下一练怎么安排？'] : ['上次训练表现怎么样？','下一练怎么安排？','还记得我的习惯吗？','过去四周训练完成率？']).map(q =>
      <Button key={q} disabled={busy} className='ev-link' onClick={() => ask(q)}>{q}</Button>)}
    <Button className='ev-link' onClick={()=>showPrivacy(!privacy)}>外部 AI 与隐私 {privacy?'−':'+'}</Button>
    {privacy && <Permission />}
    <Button className='ev-link' onClick={() => tab('agent')}>完整 Agent 与会话历史 ›</Button>
  </>
}
