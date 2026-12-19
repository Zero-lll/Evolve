import { Review } from '../growth/Review'
import { useEffect, useRef, useState } from 'react'
import { Button, Input, Text, View } from '@tarojs/components'
import Taro from '@tarojs/taro'
import { readCacheSession } from '../../core/read-cache'
import { errorMessage } from '../../core/request'
import { evolveApi, type Memory } from '../api'
import { detail, labels } from '../format'

export function MemoryList({edit,refresh}: {edit: (m?: Memory) => void; refresh: () => Promise<void>}) {
  const [rows,setRows] = useState<Memory[]>([])
  const [query,setQuery]=useState('')
  const [keyword,setKeyword]=useState('')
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
      const batch = keyword ? await evolveApi.searchMemories(keyword,offset,expired) : await evolveApi.memories(offset, expired)
      if (request.current !== id) return
      setRows(old => offset ? [...old,...batch] : batch)
      setMore(batch.length === 50)
    } catch (e) { setError(errorMessage(e,'暂时读不到记忆。')) }
    finally { if (request.current === id) setBusy(false) }
  }
  useEffect(() => { setRows([]); setMore(false); void load() },[expired,keyword])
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
      <Input className='ev-field' value={query} maxlength={80} placeholder='搜索记忆原文' confirmType='search'
        onInput={e=>setQuery(e.detail.value)} onConfirm={e=>setKeyword(e.detail.value.trim())} />
      <Button disabled={busy} onClick={()=>setKeyword(query.trim())}>搜索</Button>
      {!!keyword && <Button onClick={()=>{setQuery('');setKeyword('')}}>清除</Button>}
    </View>
    {!keyword && <Review about />}
    <View className='ev-row'>
      <Button disabled={busy} onClick={() => setExpired(!expired)}>{expired ? '仅看有效记忆' : '包含过期记忆'}</Button>
      <Button disabled={busy} onClick={exportRecords}>导出记忆</Button>
    </View>
    {error && <Button onClick={() => load()}>{error} · 重试</Button>}
    {!busy && !error && !rows.length && <Text className='ev-hint'>{keyword?'没有匹配的记忆，试试更短的词。':'还没有记忆，想记的时候再来。'}</Text>}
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
