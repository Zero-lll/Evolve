const test=require('node:test')
const assert=require('node:assert/strict')
const voice=require('../../apps/wechat/voice')
const service=require('../../services/speech/index')
function setup(){
 let cb={},removed=[],requests=0,modal
 const recorder={
  onStart(fn){cb.start=fn},onStop(fn){cb.stop=fn},onError(fn){cb.error=fn},
  start(opts){assert.equal(opts.format,'mp3');cb.start()},
  stop(){cb.stop({tempFilePath:'synthetic.wav',duration:2500})}
 }
 global.wx={
   getRecorderManager:()=>recorder,authorize:o=>o.success(),hideKeyboard(){},
   getFileSystemManager:()=>({unlink({filePath}){removed.push(filePath)},readFile:o=>o.success({data:'sample'})}),
   showModal(o){modal=o},showToast(){},login:o=>o.success({code:'synthetic'}),
   request(o){requests++;o.success({statusCode:200,data:{text:'深蹲三组'}})}
 }
 const p={...voice,track:1,audio:{},stop(){this.audio=null},play(i){this.audio={track:i}},
   data:{page:'记一笔',draft:'今天'},setData(values){Object.assign(this.data,values)},
   draft(e){this.data.draft=e.detail.value}}
 return {p,removed,requests:()=>requests,modal:()=>modal}
}
test('record, pause music, decline upload, transcribe only on confirmation and discard clip',async()=>{
 const {p,removed,requests,modal}=setup()
 p.beginRecording()
 assert.equal(p.data.voiceState,'recording')
 assert.equal(p.audio,null)
 p.toggleVoice()
 assert.equal(p.audio.track,1)
 assert.equal(p.data.clipReady,true)
 assert.equal(requests(),0)
 p.convert()
 modal().success({confirm:false})
 assert.equal(requests(),0)
 p.convert()
 modal().success({confirm:true})
 await new Promise(r=>setImmediate(r))
 assert.equal(requests(),1)
 assert.equal(p.data.draft,'今天\n深蹲三组')
 assert.equal(p.data.converted,true)
 p.haltVoice(true)
 assert.deepEqual(removed,['synthetic.wav'])
})
test('background interruption never sends audio',()=>{
 const {p,removed,requests}=setup()
 p.beginRecording()
 p.hidden=true
 p.haltVoice()
 assert.equal(requests(),0)
 assert.deepEqual(removed,['synthetic.wav'])
})
test('voice endpoint rejects missing login and invalid file',async()=>{
 assert.equal((await service.main({})).statusCode,401)
 assert.throws(()=>require('../../services/speech/audio').wav(Buffer.alloc(20)),/wav/)
})

function home(){
 const mock=setup(),p=mock.p
 p.data.page='首页'
 p.data.guest=true
 p.j={entries:[]}
 p.classify=()=>0
 p.save=async journal=>{p.j=journal}
 p.holdStart({touches:[{clientY:200}]})
 return mock
}
const tick=()=>new Promise(resolve=>setImmediate(resolve))
test('hold to speak, release once, commit once, edit same id',async()=>{
 const {p,requests,removed}=home()
 assert.equal(p.data.voiceState,'recording')
 assert.equal(requests(),0)
 p.holdEnd();p.holdEnd()
 await tick()
 assert.equal(p.j.entries.length,1)
 assert.equal(p.data.savedNote.text,'深蹲三组')
 assert.equal(requests(),1)
 assert.equal(removed.length,1)
 p.write=e=>assert.equal(e.currentTarget.dataset.id,p.j.entries[0].id)
 p.editQuick()
})
test('slide away cancels before any upload',async()=>{
 const {p,requests}=home()
 p.holdMove({touches:[{clientY:80}]})
 p.holdEnd()
 await tick()
 assert.equal(requests(),0)
 assert.equal(p.j.entries.length,0)
})
test('lost cloud acknowledgement is reconciled without duplicate transcription or write',async()=>{
 const {p,requests}=home()
 p.data.guest=false
 let writes=0,server
 p.save=async journal=>{++writes;server=journal;throw 0}
 p.load=async()=>{p.j=server}
 p.holdEnd()
 await tick()
 assert(!p.data.savedNote)
 assert(p.data.unsaved)
 await p.retryQuick()
 assert.equal(requests(),1)
 assert.equal(writes,1)
 assert.equal(p.j.entries.length,1)
 assert.equal(p.data.savedNote.id,p.j.entries[0].id)
})
test('failed transcription keeps recording, no success receipt or journal entry',async()=>{
 const {p}=home()
 global.wx.request=o=>o.success({statusCode:422})
 p.holdEnd()
 await tick()
 assert(p.data.voiceError)
 assert(p.clip)
 assert(!p.data.savedNote)
 assert.equal(p.j.entries.length,0)
})
test('44.1 kHz stereo PCM is downmixed to one second of 16 kHz',()=>{
 const b=Buffer.alloc(44+44100*4)
 b.write('RIFF');b.write('WAVEfmt ',8);b.writeUInt32LE(16,16)
 b.writeUInt16LE(1,20);b.writeUInt16LE(2,22);b.writeUInt32LE(44100,24)
 b.writeUInt16LE(16,34);b.write('data',36);b.writeUInt32LE(44100*4,40)
 b.writeInt16LE(16384,44)
 const out=require('../../services/speech/audio').wav(b)
 assert.equal(out.length,16000)
 assert.equal(out[0],0.25)
})

test('late authorization after release never starts capture',()=>{
 const {p}=setup()
 p.data.page='首页'
 let grant
 wx.authorize=o=>{grant=o.success}
 p.holdStart({touches:[{clientY:100}]})
 p.holdEnd()
 grant()
 assert(!p.micActive)
 assert(!p.mic)
})
test('short clips and repeated stop callbacks never upload',async()=>{
 const {p,requests}=home()
 let stop
 p.mic.onStop=fn=>{stop=fn}
 p.mic=null
 p.bindMic()
 stop({tempFilePath:'short.mp3',duration:300})
 stop({tempFilePath:'short.mp3',duration:1300})
 await tick()
 assert.equal(requests(),0)
 assert(!p.data.voiceState)
})

test('speech terminology changes no weight, date or unqualified everyday phrase',()=>{
 for(const s of ['我推车走了','我推十公斤','今天卧推十六公斤三组八次','昨天我推了朋友一下','我退了两组']){
  assert.deepEqual(service.transcript(s),{text:s})
 }
 const s='昨天我推十六公斤圆丁三组只做两组每组八次'
 assert.deepEqual(service.transcript(s),{text:'昨天卧推十六公斤原定三组只做两组每组八次',original:s})
})

test('speech repairs action and units only in a bounded phrase, preserving numbers and the original',()=>{
 const s='今天深顿82.5公金，五足6次。'
 assert.deepEqual(service.transcript(s),{original:s,text:'今天深蹲82.5公斤，五组6次。'})
 for(const x of ['明天我推45公斤三组8次','今天我推车去了','昨天应拉70公斤两组次','今天我推45公斤三组','今天我推16公斤吗？','今天卧推60公斤3组8次。']){
  assert.deepEqual(service.transcript(x),{text:x})
 }
 assert.equal(service.transcript('今天我推16公斤，不对，是60公斤三组八次').text,'今天卧推16公斤，不对，是60公斤三组八次')
})
