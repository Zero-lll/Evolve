import assert from 'node:assert/strict'
import test from 'node:test'
import { runtime } from './helpers/page-runtime.mjs'

test('Evolve landing keeps onboarding and forwards authenticated capture only on decision', async () => {
  const requests = []
  const request = { apiRequest: async (path,opts) => requests.push([path,opts]) }
  const auth = runtime('../../src/services/auth.ts', {'../core/request':request,'../core/storage':{}}).exports
  assert.equal(auth.routeForProfile(false), '/pages/onboarding/index')
  assert.equal(auth.routeForProfile(true), '/evolve/home/index')
  const { evolveApi } = runtime('../../src/evolve/api.ts', {'../core/request':request}).exports
  await evolveApi.preview('感觉还好', 'voice_edited', 'old', true)
  assert.equal(requests.length, 1)
  assert.equal(requests[0][0], '/evolve/preview')
  assert.deepEqual(requests[0][1].data, {text:'感觉还好',source:'voice_edited',replace_id:'old',as_note:true})
  await evolveApi.decide('draft', 2, 'reject')
  assert.deepEqual(requests[1][1].data, {action:'reject', expected_version:2})
  await evolveApi.erase({memory_id:'memory/1',version:4})
  assert.equal(requests[2][0], '/evolve/memories/memory%2F1')
  assert.deepEqual(requests[2][1].query, {version:4})
})

test('coach follow-up sends scoped IDs only, without history text or permission to write', async () => {
  const { evolveApi } = runtime('../../src/evolve/api.ts', {
    '../core/request':{ apiRequest: async (_,opts) => opts.data }
  }).exports
  const request = await evolveApi.coach('再上一次呢', false, {session_id:'s', exercise_id:'x', exercise:'卧推', reps:42})
  assert.deepEqual(request, {question:'再上一次呢',propose:false,reference_session_id:'s',reference_exercise_id:'x'})
})

test('WeChat microphone cancels without transcribing and unlinks temporary audio on either outcome', () => {
  let ready, stopped, options
  const files = [], results = []
  const manager = {
    onStart: cb => { ready = cb }, onStop: cb => { stopped = cb }, onError: () => {},
    start: value => { options = value; ready() }, stop: () => stopped({tempFilePath:'audio.wav'})
  }
  const recorder = runtime('../../src/evolve/capture/record.ts', {
    '@tarojs/taro': {__esModule:true,default:{
      getRecorderManager: () => manager,
      getFileSystemManager: () => ({
        unlink: ({filePath}) => files.push(filePath),
        readFile: ({success,complete}) => { success({ data:new ArrayBuffer(44) }); complete() }
      })
    }}
  }, { process:{env:{TARO_ENV:'weapp'}} }).exports
  const callbacks = {ready: () => {},done: wav => results.push(wav.byteLength),failed: assert.fail}
  recorder.record(callbacks).cancel()
  assert.equal(results.length,0)
  recorder.record(callbacks).finish()
  assert.deepEqual(results,[44])
  assert.deepEqual(files,['audio.wav','audio.wav'])
  assert.equal(options.sampleRate,16000)
  assert.equal(options.format,'wav')
  assert.equal(options.numberOfChannels,1)
})

test('all paintings rotate without replacement and sounds keep the approved order', () => {
  let saved
  const files = runtime('../../src/evolve/home/assets.ts').exports
  const env = runtime('../../src/evolve/home/ambience.ts',{
    '../../core/request': {API_BASE_URL:'http://127.0.0.1:8000/api/v1'},
    '@tarojs/taro': {__esModule:true,default:{
      getStorageSync: () => saved, setStorageSync: (_,data) => { saved = data }
    }}
  }).exports
  const first = files.paintings.map(() => env.nextPainting())
  assert.equal(new Set(first).size,files.paintings.length)
  assert.notEqual(first.at(-1),env.nextPainting())
  assert.deepEqual(files.tracks.map(t => t.title),['晚霞','听海','清泉流水','风吹麦浪','夏夜'])
})

function musicPlayer(saved = 'on') {
  const events = {}
  let currentTime = 0
  const player = {
    paused: true,
    duration: 37,
    set src(value) { this.url = value; currentTime = 0 },
    get currentTime() { return currentTime },
    play() { this.paused = false; events.play() },
    pause() { this.paused = true; events.pause() },
    onPlay(fn) { events.play = fn },
    onPause(fn) { events.pause = fn },
    onTimeUpdate(fn) { events.progress = fn },
    onError(fn) { events.error = fn },
    onStop(fn) { events.stop = fn }
  }
  const env = runtime('../../src/evolve/home/ambience.ts', {
    '../../core/request': {API_BASE_URL:'http://127.0.0.1:8000/api/v1'},
    '@tarojs/taro': {__esModule:true,default:{
      getStorageSync: () => saved,
      setStorageSync: (_, value) => { saved = value },
      createInnerAudioContext: () => player
    }}
  })
  let music
  env.exports.default = ({ visible }) => { music = env.exports.useAmbience(visible) }
  function render(visible = true) {
    env.render({ visible })
    return music
  }
  function advance(seconds) {
    // Drive actual media position, including wraps of a clip shorter than five minutes.
    for (let i = 0; i < seconds * 4; i++) {
      if (!player.paused) currentTime = (currentTime + 0.25) % player.duration
      events.progress()
    }
    render()
  }
  render()
  return { player, advance, render }
}

test('ambience reduces the original volume by 30% and changes tracks only after five minutes of playback', () => {
  const { player, advance } = musicPlayer()
  assert.equal(player.volume, 0.224)
  assert.equal(player.loop, true)
  for (const name of ['afterglow', 'tide', 'spring', 'meadow', 'summer-night']) {
    advance(299.75)
    assert.equal(player.url.split('/').at(-1), name + '.mp3')
    advance(0.25)
  }
  assert.match(player.url, /afterglow\.mp3$/)
})

test('recording, manual pause and disabled startup do not run down the track clock', () => {
  const { player, advance, render } = musicPlayer('off')
  assert.equal(player.paused, true)
  render().toggle(true)
  render()
  advance(120)
  render(false)
  assert.equal(player.paused, true)
  render(true)
  render().toggle(false)
  render()
  advance(600)
  assert.equal(player.paused, true)
  render().toggle(true)
  render()
  advance(179)
  assert.match(player.url, /afterglow\.mp3$/)
  advance(1)
  assert.match(player.url, /tide\.mp3$/)
})

test('manual selection starts a new turn and single-track repeat overrides rotation', () => {
  const { player, advance, render } = musicPlayer()
  advance(285)
  render().select(2)
  render()
  advance(299)
  assert.match(player.url, /spring\.mp3$/)
  render().setLoop(true)
  advance(601)
  assert.match(player.url, /spring\.mp3$/)
  render().setLoop(false)
  advance(300)
  assert.match(player.url, /meadow\.mp3$/)
})

test('capture focuses the actual affected day and ignores unrelated memories', () => {
  const flow=runtime('../../src/evolve/plans/flow.ts').exports
  const week=['01','02','03'].map(date=>({date}))
  const draft={events:[{topic:'available_time',date:'03',fields:{minutes:10}}]}
  assert.equal(flow.focusDay(week,flow.planDate(draft)),2)
  assert.equal(flow.focusDay(week,'00'),0)
  assert.equal(flow.planDate({events:[{topic:'workout',date:'01'}]}),undefined)
  assert.equal(flow.canAdjust(draft),true)
  assert.equal(flow.canAdjust({events:[...draft.events,{topic:'correction',fields:{}}]}),false)
  assert.equal(flow.canAdjust({events:[{topic:'schedule_constraint',date:'02',fields:{uncertain:true}}]}),false)
})

test('private memory search uses the request body and retains paging',async()=>{
  const { evolveApi }=runtime('../../src/evolve/api.ts',{'../core/request':{apiRequest:async(path,opts)=>({path,opts})}}).exports
  const result=await evolveApi.searchMemories('卧推',50,true)
  assert.equal(result.path,'/evolve/memories/search')
  assert.equal(result.opts.method,'POST')
  assert.deepEqual(result.opts.data,{keyword:'卧推',offset:50,include_expired:true})
})

test('capture recovery retains a pending receipt through renewal and clears it on login or logout',()=>{
  const values=new Map()
  let session=0
  const cache={readCacheSession:()=>session,resetReadCacheSession:()=>session++}
  const taro={__esModule:true,default:{getStorageSync:k=>values.get(k),setStorageSync:(k,v)=>values.set(k,v),removeStorageSync:k=>values.delete(k)}}
  const store=runtime('../../src/core/storage.ts',{'@tarojs/taro':taro,'./read-cache':cache,'./proposal-interaction':{}}).exports
  const {journal}=runtime('../../src/evolve/capture/recovery.ts',{'@tarojs/taro':taro,'../../core/read-cache':cache,'../../core/storage':store}).exports
  store.saveTokens('a','r')
  const old=journal()
  old.store('未保存的文本',{id:'pid',version:1,auto:false})
  store.saveTokens('a2','r2',true)
  assert.equal(journal().read().pending.id,'pid')
  store.saveTokens('b','other')
  assert.equal(old.store('迟到的转写'),false)
  assert.equal(journal().read(),undefined)
  journal().store('过期文本')
  values.get(store.CAPTURE_DRAFT).at=0
  assert.equal(journal().read(),undefined)
  journal().store('待清除')
  store.clearTokens()
  assert.equal(values.has(store.CAPTURE_DRAFT),false)
})

test('interrupted native audio stops and releases the temporary file',()=>{
  let begin,stopped,done=0,cleared=0
  const manager={onStart:()=>{},onError:()=>{},onInterruptionBegin:f=>{begin=f},onStop:f=>{stopped=f},start:()=>{},stop:()=>stopped({tempFilePath:'sample.wav'})}
  const {record}=runtime('../../src/evolve/capture/record.ts',{'@tarojs/taro':{__esModule:true,default:{
    getRecorderManager:()=>manager,getFileSystemManager:()=>({readFile:({success,complete})=>{success({data:new ArrayBuffer(144)});complete()},unlink:()=>cleared++})
  }}},{process:{env:{TARO_ENV:'weapp'}}}).exports
  record({ready:()=>{},done:()=>done++,failed:assert.fail})
  begin()
  assert.equal(done,1)
  assert.equal(cleared,1)
})

for (const applied of [true,false]) test('capture timeout checks original receipt before retry, already applied='+applied,async()=>{
  let pending,commits=0,queries=0,closed=false
  const api={
    preview:async()=>({events:[],questions:[],proposal_id:'fixed',version:7}),
    decide:async(id,version)=>{
      assert.equal(id,'fixed');assert.equal(version,7)
      if(++commits===1)throw new Error('timeout')
      return {status:'applied'}
    },
    captureStatus:async id=>{queries++;assert.equal(id,'fixed');return {status:applied?'applied':'pending_confirmation',version:7}}
  }
  const overrides={
    '../api':{evolveApi:api},'../../core/request':{errorMessage:e=>e.message},
    './recovery':{journal:()=>({active:()=>true,read:()=>pending,store:(text,p)=>{pending=text?{text,pending:p}:undefined;return true}})}
  }
  const props={voice:false,allowAuto:true,close:()=>{closed=true}}
  const settle=async p=>{await new Promise(resolve=>setImmediate(resolve));p.render(props)}
  const p=runtime('../../src/evolve/capture/Capture.tsx',overrides,{process:{env:{TARO_ENV:'weapp'}}})
  p.render(props);p.input('ev-field','测试输入');p.render(props)
  p.click('ev-primary');await settle(p)
  p.click('ev-primary');await settle(p)
  assert.equal(pending.pending.id,'fixed')
  assert.equal(closed,false)
  const restored=runtime('../../src/evolve/capture/Capture.tsx',overrides,{process:{env:{TARO_ENV:'weapp'}}})
  restored.render(props);restored.click('ev-primary');await settle(restored)
  assert.equal(queries,1);assert.equal(commits,applied?1:2)
  assert.equal(closed,true);assert.equal(pending,undefined)
})
