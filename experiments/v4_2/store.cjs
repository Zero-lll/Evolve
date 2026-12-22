// Feed real or replayed transcripts at the WeChat recognition response boundary.
const fs=require('node:fs')
const assert=require('node:assert/strict')
const {client,cloud}=require('../../tests/wechat/fixture')
const {date}=require('../../apps/wechat/logic')
const observations=JSON.parse(fs.readFileSync(process.argv[2]))
const idle=async p=>{while(p.data.busy)await new Promise(resolve=>setImmediate(resolve))}
async function capture(key,target,expected){
 const o=observations[key],db=cloud(),p=client(db)
 await p.load()
 p.audioConsent=true
 const response=process.argv[4]==='raw'?{text:o.text}:require('../../services/speech').transcript(o.text||'')
 const cb={}
 let uploads=0
 Object.assign(p.ui,{
  getRecorderManager:()=>({onStart:f=>cb.start=f,onStop:f=>cb.stop=f,onError(){},
   start(){cb.start()},stop(){for(let i=0;i<2;i++)cb.stop({duration:2300,tempFilePath:'sample.wav'})}}),
  authorize:r=>r.success(),login:r=>r.success({code:'test'}),
  getFileSystemManager:()=>({unlink(){},readFile:o=>o.success({data:'fixture'})}),
  request:r=>{uploads++;r.success({statusCode:200,data:response})}
 })
 const start=performance.now()
 p.holdStart({touches:[{clientY:180}]})
 if(key==='cancel')p.holdMove({touches:[{clientY:30}]})
 if(key==='offline')p.offline=true
 p.holdEnd();await idle(p)
 if(key==='cancel'){
  assert.equal(uploads+db.writes,0)
  return {cancel:true,uploads,writes:db.writes}
 }
 if(p.offline){
  assert.equal(p.queue.length,1)
  p.offline=false
  await p.retryQuick()
 }
 const initial=db.row.journal.entries[0]
 const saved=uploads===1&&db.writes===1&&initial?.text===response.text&&(response.original??response.text)===o.text
 const save_ms=performance.now()-start
 if(!initial)throw Error('missing record: '+key)
 const correction=initial.text!==target||initial.day!==date(expected[3])||initial.kind!==0
 const edit=performance.now()
 if(correction){
  p.editQuick()
  if(response.original)p.ui.modal.success({confirm:true})
  p.draft({detail:{value:target}})
  p.day({detail:{value:date(expected[3])}})
  p.selectType({currentTarget:{dataset:{kind:0}}})
  p.saveEntry();await idle(p)
 }
 assert.equal(db.row.journal.entries.length,1)
 const final=db.row.journal.entries[0]
 assert.equal(initial.id,final.id)
 const clean=({day,text,kind})=>({day,text,kind})
 return {...o,uploads,today:date(),initial:clean(initial),final:clean(final),saved,
  save_ms:+save_ms.toFixed(2),corrections:Number(correction),edit_ms:correction?+(performance.now()-edit).toFixed(2):0}
}
;(async()=>{
 const rows={}
 for(const args of require(process.argv[3]||'./speech.json'))rows[args[0]]=await capture(...args)
 process.stdout.write(JSON.stringify(rows))
})().catch(e=>{console.error(e);process.exitCode=1})
