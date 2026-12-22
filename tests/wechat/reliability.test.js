const test=require('node:test')
const assert=require('node:assert/strict')
const {cloud,client}=require('./fixture')
const {date}=require('../../apps/wechat/logic')
const note={id:111,text:'深蹲三组',day:date(),kind:0}
const idle=async p=>{while(p.data.busy)await new Promise(r=>setImmediate(r))}
async function open(db,cache){
 const p=client(db,cache)
 await p.load()
 return p
}
test('two devices: offline create, lost receipt, restart, concurrent edit, stale update, clear',async()=>{
 const db=cloud(),disk=new Map(),a=await open(db,disk)
 a.offline=true
 await assert.rejects(a.commitEntry(note))
 assert.equal(a.queue.length,1)
 const r=await open(db,disk)
 r.loseAck=true
 await r.flush();await r.flush()
 assert.equal(db.row.journal.entries.length,1)
 assert.equal(db.writes,1)
 const b=await open(db)
 await b.commitEntry({...note,text:'卧推两组'},note)
 r.activate()
 await assert.rejects(r.commitEntry({...note,text:'旧端更正'},note),e=>e===409)
 assert.equal(db.row.journal.entries[0].text,'卧推两组')
 assert.equal(r.queue.length,1)
 await db.send('eraseDiary',{confirm:true})
 const reconnect=await open(db,disk)
 await assert.rejects(reconnect.flush(),e=>e===409)
 assert.equal(reconnect.queue.length,1)
 assert.deepEqual(db.row.journal.entries,[])
})
test('a draft opened before another device erased the journal cannot be rebased',async()=>{
 const db=cloud(),a=await open(db)
 a.write({currentTarget:{dataset:{}}})
 a.draft({detail:{value:'旧草稿'}})
 await db.send('eraseDiary',{confirm:true})
 await a.load()
 a.saveEntry();await idle(a)
 assert.equal(db.row.journal.entries.length,0)
 assert.equal(a.data.draft,'旧草稿')
 assert.ok(a.ui.messages.some(x=>/清空/.test(x)))
})
test('delayed delete confirmation cannot cross a login boundary',async()=>{
 const db=cloud({plan:{},entries:[note]}),a=await open(db)
 a.remove({currentTarget:{dataset:{id:note.id}}})
 a.box='evolve.pending.'+'b'.repeat(32)
 a.ui.modal.success({confirm:true});await idle(a)
 assert.equal(db.writes,0)
})
test('partial flush, process restart and stale backup are safe',async()=>{
 const db=cloud(),disk=new Map(),a=await open(db,disk)
 a.offline=true
 for(const id of [1,2])await assert.rejects(a.commitEntry({...note,id}))
 const backup=structuredClone(disk)
 a.offline=false
 const send=a.request.bind(a)
 a.request=(op,data)=>db.writes===1?Promise.reject(503):send(op,data)
 await assert.rejects(a.flush())
 const restart=await open(db,disk)
 assert.equal(restart.queue.length,1)
 await restart.flush()
 await (await open(db,structuredClone(backup))).flush()
 assert.equal(db.writes,2)
 assert.equal(db.row.journal.entries.length,2)
 await db.send('eraseDiary',{confirm:true})
 await assert.rejects((await open(db,structuredClone(backup))).flush(),e=>e===409)
})
test('storage quota: no false receipt, cloud cap keeps local copy',async()=>{
 const db=cloud(),p=await open(db)
 const set=p.ui.setStorageSync
 p.ui.setStorageSync=()=>{throw Error('capacity')}
 await assert.rejects(p.commitEntry(note),e=>e===507)
 assert.equal(db.writes,0)
 p.ui.setStorageSync=set
 p.j.entries=Array.from({length:260},(_,i)=>({...note,id:i+500,text:'测'.repeat(600)}))
 await assert.rejects(p.commitEntry(note),e=>e===413)
 assert.equal(p.queue[0].after.text,note.text)
})
test('malformed storage cannot be replayed',async()=>{
 const db=cloud(),disk=new Map(),p=await open(db,disk)
 disk.set(p.box,[{id:9,after:note}])
 await assert.rejects(open(db,disk),e=>e===507)
})

test('two logins use disjoint queues and a delayed save cannot change the next journal',async()=>{
 const db=cloud(),disk=new Map(),a=await open(db,disk)
 a.offline=true
 await assert.rejects(a.commitEntry(note))
 const rpc=global.fetch
 global.fetch=(url,opts)=>url.startsWith('https://api.weixin.qq.com/')?
  {ok:true,json:async()=>({openid:'synthetic-user-b'})}:rpc(url,opts)
 const b=require('./fixture').nativeClient(db,disk)
 await assert.rejects(b.request('load'),e=>e===403)
 b.token=(await b.request('wechat',{ticket:'synthetic-login-b'})).token
 await b.load()
 assert.notEqual(b.box,a.box)
 assert.equal(b.queue.length,0)
 assert.throws(()=>b.bindBox(a.box.split('.').pop()),e=>e===401)
 b.offline=true
 await assert.rejects(b.commitEntry({...note,text:'另一账号'}))
 assert.equal(disk.get(b.box)[0].after.text,'另一账号')
 assert.equal(disk.get(a.box)[0].after.text,note.text)
 global.fetch=rpc
 const r=await open(db,disk)
 assert.equal(r.queue.length,1)
 let reply
 r.request=()=>new Promise(ok=>{reply=ok})
 const saving=r.flush()
 r.box=b.box;r.session=1;r.j={entries:[],plan:{}}
 reply({rev:2})
 await assert.rejects(saving,e=>e===401)
 assert.deepEqual(r.j.entries,[])
 assert.equal(disk.get(a.box).length,1)
})
test('stale voice and operations beyond the acknowledgement window require review',async()=>{
 const db=cloud(),p=await open(db)
 p.pendingNote=note;p.voiceGeneration=''
 await db.send('eraseDiary',{confirm:true})
 await p.load()
 await assert.rejects(p.saveQuick(),e=>e===409)
 p.offline=true
 await assert.rejects(p.commitEntry(note))
 db.row.rev+=513
 const old=p.queue[0]
 p.offline=false;await p.load()
 await assert.rejects(p.deliver(old),e=>e===409)
 assert.deepEqual(db.row.journal.entries,[])
})
test('every native event binding resolves on the page',()=>{
 const p=client(cloud())
 const wxml=require('node:fs').readFileSync(require.resolve('../../apps/wechat/home.wxml'),'utf8')
 const handlers=[...wxml.matchAll(/(?:bind|catch):?\w+="(\w+)"/g)]
 assert.ok(handlers.length>30)
 for(const [,name] of handlers)assert.equal(typeof p[name],'function',name)
})
