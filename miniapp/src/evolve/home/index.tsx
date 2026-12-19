import { useRef, useState } from 'react'
import { Button, Image, Text, View } from '@tarojs/components'
import Taro, { useDidHide, useDidShow } from '@tarojs/taro'
import { CAPTURE_SESSION, isAuthenticated } from '../../core/storage'
import { errorMessage } from '../../core/request'
import { evolveApi, type Dashboard, type Memory, type Roll } from '../api'
import { icon, paintings, tracks } from './assets'
import { media, nextPainting, useAmbience } from './ambience'
import { journal } from '../capture/recovery'
import Capture from '../capture/Capture'
import { Coach } from '../coach/Coach'
import { Growth } from '../growth/Growth'
import { MemoryList } from '../memory/MemoryList'
import { focusDay } from '../plans/flow'
import { Rolling } from '../plans/Rolling'
import { Plan } from '../plans/Plan'
import { day, tab } from '../navigation'
import './index.scss'

const titles = {
  home: 'Evolve', today: '今日计划', overview: '总计划', coach: '教练',
  growth: '成长', memory: '记忆', music: '听一会儿', art: '画廊', menu: 'Evolve'
}
const nav = ['coach','growth','memory'] as const

export default function EvolveHome() {
  const [page,setPage] = useState<keyof typeof titles>('home')
  const [art,setArt] = useState(nextPainting)
  const [visible,setVisible] = useState(false)
  const [state,setState] = useState<Dashboard>()
  const [error,setError] = useState('')
  const [hasDraft,setHasDraft]=useState(false)
  const [capture,setCapture] = useState<{voice:boolean; old?: Memory; initial?:string}>()
  const [roll,setRoll]=useState<Roll>()
  const [targetDate,setTargetDate]=useState<string>()
  const initialDay=roll?focusDay(roll.week,targetDate):0
  const autoEnabled=!!state?.plan && !!roll && (roll.auto_enabled ?? (Taro.getStorageSync('evolve.autoPlan')!=='off'))
  const [revision,setRevision] = useState(0)
  const seq = useRef(0)
  const owner = useRef(Taro.getStorageSync(CAPTURE_SESSION))
  const music = useAmbience(visible && !capture)
  const painting = paintings[art]
  async function refresh() {
    const id = ++seq.current
    try {
      const [data,week] = await Promise.all([evolveApi.dashboard(),evolveApi.rolling().catch(()=>undefined)])
      if (id === seq.current) {
        setState(data)
        setRoll(week)
        setError(week || !data.plan?'':'短期计划暂时读不到，训练前请重试。')
      }
    } catch (e) {
      if (id === seq.current) setError(errorMessage(e,'暂时连不上，请稍后重试。'))
    }
  }
  useDidShow(() => {
    if (!isAuthenticated()) {
      void Taro.reLaunch({url:'/pages/login/index'})
      return
    }
    if(owner.current!==Taro.getStorageSync(CAPTURE_SESSION)){
      setCapture(undefined)
      setState(undefined)
      setRoll(undefined)
      setPage('home')
      setTargetDate(undefined)
      owner.current=Taro.getStorageSync(CAPTURE_SESSION)
    }
    setHasDraft(!!journal().read())
    setVisible(true)
    setRevision(n => n+1)
    void refresh()
  })
  useDidHide(() => { seq.current++; setVisible(false) })

  const date = state ? state.today.slice(5).replace('-', '/') + ' · ' + day[state.weekday] : ''
  const enter = (target: keyof typeof titles) => {
    setTargetDate(undefined)
    setPage(target)
    void Taro.pageScrollTo({scrollTop:0,duration:0})
  }
  const safe = process.env.TARO_ENV === 'weapp' ? Taro.getMenuButtonBoundingClientRect().bottom + 6 : 0
  const safeStyle = safe ? {paddingTop: safe + 'px'} : {}
  if (page === 'home' && !capture) return (
    <View className='ev ev-home' style={safeStyle}>
      <View className='ev-art' style={{backgroundImage: 'url(' + media + painting.file + '.jpg)', backgroundPosition:painting.focus}} />
      <View className='ev-top'>
        <Button className='ev-logo' aria-label='Evolve 功能菜单' onClick={() => enter('menu')}>Evolve<Text>.</Text></Button>
        <Button className='ev-round' aria-label='画廊' onClick={() => enter('art')}><Image src={icon('art')} /></Button>
        <Button className={'ev-round' + (music.playing ? ' ev-on' : '')} aria-label='音乐' onClick={() => enter('music')}><Image src={icon('wave')} /></Button>
      </View>
      {error && <Button className='ev-alert' onClick={refresh}>{error} · 重试</Button>}
      <View className='ev-center'>
        <Button className='ev-mic' aria-label='记一笔' onClick={() => setCapture({voice:true})}>
          <Image src={icon('mic')} /><Text>记一笔</Text><Text className='ev-date'>{date}</Text>
        </Button>
        <Button className='ev-type' onClick={() => setCapture({voice:false})}><Image src={icon('edit')} />{hasDraft?'继续草稿':'打字记录'}</Button>
      </View>
      <View className='ev-pair'>
        {(['today','overview'] as const).map(key => <Button key={key} onClick={() => enter(key)}>
          <View><Text>{titles[key]}</Text><Text className='ev-tag'>{!state ? '…' : key === 'today'
            ? roll && state.plan ? (roll.active_session?'继续训练':roll.week[0].done?'已记录':roll.week[0].items.length?roll.week[0].items[0].name+' · '+roll.week[0].minutes+'分'+(roll.week[0].override?' 已调':''):'休息日') : !state.plan ? '自由安排' : '请重试'
            : state.plan ? state.duration_weeks + ' 周 · 每周 ' + state.days_per_week + ' 练' : '暂无计划'}</Text></View>
          <Image src={icon('right')} />
        </Button>)}
      </View>
      <View className='ev-nav'>{nav.map(key => <Button key={key} onClick={() => enter(key)}>
        <Image src={icon(key)} />{titles[key]}
      </Button>)}</View>
    </View>
  )
  return <View className='ev ev-panel' style={safeStyle}>
    {capture ? <Capture initial={capture.initial} voice={capture.voice} old={capture.old} allowAuto={autoEnabled} close={(saved,feedback,date) => {
      setCapture(undefined)
      setHasDraft(!!journal().read())
      if (saved) {
        if(!capture.old && date && state?.plan) {
          setPage('today')
          setTargetDate(date)
          setRoll(undefined)
        }
        setRevision(n=>n+1)
        void refresh()
        Taro.showToast({title:feedback || '已记下',icon:'none',duration:2100})
      }
    }} /> : <View className='ev-content'>
      <View className='ev-row ev-head'>
        <Button onClick={() => enter('home')}>‹ 首页</Button>
        <Text className='ev-title'>{titles[page]}</Text>
        <Button onClick={() => setCapture({voice:false})}>记一笔</Button>
      </View>
      {error && <Button onClick={refresh}>{error} · 重试</Button>}
      {page==='today' && state?.plan && roll && <Rolling autoEnabled={autoEnabled} key={revision+'-'+initialDay} data={roll} initial={initialDay} update={setRoll}
        growth={()=>enter('growth')} record={initial=>setCapture({voice:false,initial})} />}
      {state && (page === 'today' && !state.plan || page === 'overview') && <Plan state={state} today={page === 'today'} />}
      {!error && page==='today' && (!state || (state.plan && !roll)) && <Text className='ev-hint'>正在读取短期计划…</Text>}
      {state && page === 'coach' && <Coach key={revision} state={state} refresh={refresh} />}
      {page === 'growth' && <Growth key={revision} />}
      {page === 'memory' && <MemoryList key={revision} edit={old => setCapture({voice:false,old})} refresh={refresh} />}
      {page === 'menu' && <>
        {process.env.TARO_ENV === 'h5' && ['http://127.0.0.1:18128','http://127.0.0.1:18130'].includes(window.location.origin) &&
          <Button className='ev-link' onClick={() => {
            Taro.showActionSheet({
              itemList: ['最近有点忙', '喜欢在清晨训练', '第一次打开', '刚开始运动', '连续三周加班'],
              success: ({ tapIndex }) => {
                const profile = ['steady', 'early', 'empty', 'start', 'rhythm'][tapIndex]
                if (profile) window.location.replace('/try?profile=' + profile)
              }
            })
          }}>重置体验 · 切换模拟账号 ›</Button>}
        {process.env.TARO_ENV === 'h5' && window.location.origin === 'http://127.0.0.1:18130' &&
          <Button className='ev-link' onClick={() => window.location.assign('/week')}>七天动态回放 ›</Button>}
        {['训练与计划', '饮食与营养','完整 Agent','个人档案'].map((label,i) =>
          <Button className='ev-link' key={label} onClick={() => tab(['workouts','nutrition','agent','me'][i])}>{label} ›</Button>)}
      </>}
      {page === 'art' && <>
        <Image className='ev-print' mode='widthFix' src={media + painting.file + '.jpg'} />
        <Text className='ev-heading'>{painting.title}</Text>
        <Text className='ev-hint'>{painting.author} {painting.year || ''}</Text>
        <Button className='ev-primary' onClick={() => setArt(nextPainting())}>换一幅</Button>
      </>}
      {page === 'music' && <>
        <View className='ev-row'>
          <Button onClick={() => music.toggle(!music.playing)}>{music.playing ? '暂停' : '播放'}</Button>
          <Button onClick={() => music.setLoop(!music.loop)}>{music.loop ? '单曲循环' : '每 5 分钟换一首'}</Button>
        </View>
        {tracks.map((x,i) => <Button className='ev-link' key={x.file} onClick={() => music.select(i)}>
          {music.track === i ? '♪ ' : ''}{x.title}<Text className='ev-hint'>{x.sound}</Text>
        </Button>)}
      </>}
    </View>}
  </View>
}
