import { useEffect, useState } from 'react'
import Taro from '@tarojs/taro'
import { Button, Text, View } from '@tarojs/components'
import { evolveApi, type AiPermission } from '../api'
import { readCacheSession } from '../../core/read-cache'

export function Permission() {
  const [state,setState]=useState<AiPermission>()
  const [busy,setBusy]=useState(false)
  const [message,setMessage]=useState('')
  async function load() {
    setMessage('')
    try {setState(await evolveApi.permission())}
    catch {setMessage('读不到授权状态，请重试。')}
  }
  useEffect(()=>{void load()},[])
  async function change(){
    if(!state || busy)return
    setBusy(true)
    const session=readCacheSession()
    try {
      if(!state.allowed){
        const r=await Taro.showModal({title:'允许 DeepSeek 参与训练规划？',content:'通过 CloseAI 发送候选调整类型、相对日期、可用与预计分钟数，或最近四周训练天数。第三方可能留存已发送数据。撤回只停止后续调用，不能收回已发数据。',confirmText:'同意开启',cancelText:'保持本地'})
        if(!r.confirm||session!==readCacheSession())return
      }
      const updated=await evolveApi.setPermission(!state.allowed,state)
      setState(updated)
      setMessage(updated.allowed?'已开启。自动调整仍由今日计划单独控制。':'已撤回，后续使用本地教练。')
    }catch{setMessage('未确认变更结果，请重新核对授权状态。')}
    finally{setBusy(false)}
  }
  return <View className='ev-item'>
    <Text className='ev-heading'>外部 AI · {state ? (state.allowed ? state.available?'已开启':'已授权，暂不可用':'未授权'):'正在核对'}</Text>
    <Text className='ev-hint'>默认使用本地教练。授权后，确认记录并允许自动调整时，DeepSeek 可根据脱敏候选建议调期或精简。三天及以上的重排仍需你确认。在成长页请求复盘时，可由它选择统计重点。</Text>
    <Text className='ev-hint'>发送给 CloseAI 的只有调整类型、相对日期、时长或四周训练天数。不发送录音、记忆原文、动作名称、聊天原文或账号。实际重量、次数和组数只在本地核对，普通问答留在本地。</Text>
    {state && !state.available && <Text className='ev-hint'>当前服务未开放个人 AI 调用。已授权的账号仍可撤回。</Text>}
    {state && (state.allowed || state.available) && <Button className='ev-link' disabled={busy} onClick={change}>{state.allowed?'撤回外部 AI 授权':'查看并授权'}</Button>}
    {!!message && <Text className='ev-hint'>{message}</Text>}
    <Button className='ev-link' disabled={busy} onClick={load}>重新核对授权状态</Button>
  </View>
}
