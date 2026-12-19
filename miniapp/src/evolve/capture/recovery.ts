import Taro from '@tarojs/taro'
import { readCacheSession } from '../../core/read-cache'
import { getAccessToken, CAPTURE_DRAFT, CAPTURE_SESSION } from '../../core/storage'

export type Pending = {id:string; version:number; auto:boolean; date?:string}
type Draft = {text:string; at:number; replaceId?:string; pending?:Pending; note?:boolean}
const ttl = 24*60*60*1000

export function journal(replaceId?:string) {
  const session=readCacheSession()
  const owner=Taro.getStorageSync(CAPTURE_SESSION)
  const active=()=>session===readCacheSession() && owner===Taro.getStorageSync(CAPTURE_SESSION) && !!getAccessToken()
  function read():Draft|undefined {
    if(!active())return
    try{
      const d=Taro.getStorageSync<Draft>(CAPTURE_DRAFT)
      if(!d)return
      if(typeof d.text!=='string'||!Number.isFinite(d.at)||Date.now()-d.at>=ttl){
        Taro.removeStorageSync(CAPTURE_DRAFT)
        return
      }
      return d
    }catch{return}
  }
  function store(text:string,pending?:Pending,note=false){
    if(!active())return false
    try{
      if(!text && !pending)Taro.removeStorageSync(CAPTURE_DRAFT)
      else Taro.setStorageSync(CAPTURE_DRAFT,{text,at:Date.now(),replaceId,pending,note})
      return true
    }catch{return false}
  }
  return {active,read,store}
}
