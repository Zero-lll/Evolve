// Run after extracting bundle.zip to .venv/verify41/evolve-v4.
// Synthetic fixtures only. No network calls or real credentials.
const test=require('node:test')
const assert=require('node:assert/strict')
const crypto=require('node:crypto')
const exists=require('node:fs').existsSync(require('node:path').join(__dirname,'../../.venv/verify41/evolve-v4/index.js'))
const today=new Date(Date.now()+28800000).toISOString().slice(0,10)
const originalFetch=global.fetch
const code='synthetic-only'
process.env.PHONE_HASH=crypto.createHash('sha256').update(code).digest('hex')
process.env.MODEL_KEY='test'
process.env.EV_SIGN='test'
test('packaged Pyodide passes anonymous menu only and falls back when budget is unavailable',{skip:!exists},async t=>{
 const {main}=require('../../.venv/verify41/evolve-v4/index')
 t.after(()=>{global.fetch=originalFetch})
 const row={rev:2,enabled:true,entitled:true,journal:{entries:[],plan:{[today]:{minutes:35,title:'私人深蹲40公斤3组8次'}}}}
 let calls=0,charge=true
 global.fetch=async(url,{body})=>{
  const data=JSON.parse(body)
  if(data.op==='load')return {ok:true,json:async()=>row}
  if(data.op==='charge')return {ok:true,json:async()=>charge}
  assert.equal(data.messages.length,2)
  assert.doesNotMatch(body,/深蹲|私人|加班|公斤|synthetic-only/)
  calls++
  return {ok:true,json:async()=>({choices:[{message:{content:'{"choice":"C1"}'}}]})}
 }
 const request=async()=>{
  const r=await main({code,rev:2,action:'plan',text:'今天加班没时间'})
  assert.equal(r.statusCode,200)
  return JSON.parse(r.body)
 }
 assert.equal((await request()).source,'DeepSeek')
 charge=false
 const fallback=await request()
 assert.match(fallback.source,/规则/)
 assert.equal(fallback.kind,'RESCHEDULE')
 row.enabled=false
 assert.equal((await request()).source,'规则')
 assert.equal(calls,1)
})