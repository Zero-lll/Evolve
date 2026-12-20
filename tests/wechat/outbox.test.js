const test=require('node:test')
const assert=require('node:assert/strict')
const {methods,nextId}=require('../../apps/wechat/outbox')
const a='a'.repeat(32),b='b'.repeat(32)
const note={id:nextId(),text:'深蹲',kind:0,day:'2026-12-20'}
function setup(){
 const cache=new Map()
 global.wx={setStorageSync:(k,v)=>cache.set(k,JSON.stringify(v)),getStorageSync:k=>JSON.parse(cache.get(k)||'null'),removeStorageSync:k=>cache.delete(k)}
 let cloud={entries:[]}
 function page(scope=a){
  const p={...methods,data:{},setData(x){Object.assign(this.data,x)},j:cloud,
   async load(){this.j=cloud;this.bindBox(scope)},
   async save(patch){if(this.j!==cloud)throw 409;cloud=this.j={...cloud,...patch}}}
  p.bindBox(scope)
  return p
 }
 return page
}
test('offline restart isolates accounts and merges concurrent independent additions',async()=>{
 const page=setup(),p=page()
 p.save=async()=>{throw 0}
 await assert.rejects(p.commitEntry(note))
 assert.equal(page(b).queue.length,0)
 const again=page()
 await page().commitEntry({...note,id:nextId()+2000})
 await again.flush()
 assert.equal(page().j.entries.length,2)
 assert.equal(page().queue.length,0)
})
test('stale edit and delete never overwrite a new remote value',async()=>{
 const page=setup()
 await page().commitEntry(note)
 const stale=page()
 await page().commitEntry({...note,text:'更正'},note)
 await assert.rejects(stale.commitEntry(undefined,note))
 await assert.rejects(page().flush())
 assert.equal(page().j.entries[0].text,'更正')
 assert.equal(page().queue.length,1)
})
test('ack lost then deletion on other device does not resurrect a note',async()=>{
 const page=setup(),p=page(),save=p.save.bind(p)
 p.save=async x=>{await save(x);throw 0}
 p.load=async()=>{throw 0}
 await assert.rejects(p.commitEntry(note))
 const other=page()
 await other.save({entries:[]})
 await page().flush()
 assert.equal(page().j.entries.length,0)
 assert.equal(page().queue.length,0)
})
test('storage failure prevents submission and leaves editor recoverable',async()=>{
 const p=setup()()
 wx.setStorageSync=()=>{throw Error()}
 await assert.rejects(p.commitEntry(note),x=>x===507)
 assert.equal(p.j.entries.length,0)
})
test('guest never stores data and account switching fails closed',async()=>{
 const p=setup()()
 assert.throws(()=>p.bindBox(b))
 p.data.guest=true
 wx.setStorageSync=()=>assert.fail()
 await p.commitEntry(note)
 assert.equal(p.queue.length,0)
})
test('home resumes pending speech on reconnect and classifies completed versus planned sets',()=>{
 let listener,definition,retries=0
 global.Page=p=>{definition=p}
 global.wx={getMenuButtonBoundingClientRect:()=>({bottom:10}),removeStorageSync(){},onNetworkStatusChange:f=>{listener=f}}
 require('../../apps/wechat/home')
 delete global.Page
 const p={...definition,data:{guest:false,queued:1,voiceError:'重试'},demo(){},picture(){},setData(){},pendingNote:note,retryQuick(){retries++}}
 p.onLoad()
 listener({isConnected:false})
 assert.equal(retries,0)
 listener({isConnected:true})
 assert.equal(retries,1)
 assert.equal(p.classify('今天深蹲四十公斤三组，每组八次'),0)
 assert.equal(p.classify('计划明天做深蹲三组'),2)
 assert.equal(p.classify('今天加班没练'),1)
})
