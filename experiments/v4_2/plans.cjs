// Each process owns a synthetic database. No real fetch is reachable.
const fs=require('node:fs'),assert=require('node:assert/strict')
const inputs=require('./cases.json')
const bridge=require.resolve('../../.venv/verify41/evolve-v4/bridge')
const run=require(bridge)
let reverse=false,raw
require.cache[bridge].exports=async data=>{
 raw=await run(data)
 if(reverse&&raw.menu)raw.menu=Object.fromEntries(Object.entries(raw.menu).reverse())
 return raw
}
const {client,cloud}=require('../../tests/wechat/fixture')
const NativeDate=Date
global.Date=class extends NativeDate{
 constructor(...args){super(...(args.length?args:[2026,11,19,12]))}
 static now(){return NativeDate.parse(inputs.date+'T04:00:00Z')}
}
const day=i=>new Date(Date.now()+86400000*i).toISOString().slice(0,10)
const task=(minutes,i)=>({title:'卧推'+i,minutes})
const expand=a=>Array.from({length:7},(_,i)=>a[i]||0)
const duration=plan=>expand([]).map((_,i)=>plan[day(i)]?.minutes||0)
function history(h){
 return h.map((v,i)=>({id:100+i,day:day(typeof v==='number'?v:v==='done'?-6:v==='busy'?-1:0),
  kind:typeof v==='number'?1:v==='done'?0:2,
  text:typeof v==='number'?'加班没练':v==='done'?'已完成训练':v==='busy'?'后天没时间':'今天没时间'}))
}
async function trial([id,group,text,initial,h,expected,limits],arm){
 reverse=arm==='reverse'
 const plan=Object.fromEntries(initial.flatMap((m,i)=>m?[[day(i),task(m,i)]]:[]))
 const db=cloud({plan,entries:history(arm==='blind'?[]:h)})
 db.row.enabled=['stub','reverse'].includes(arm)
 const p=client(db)
 await p.load()
 const start=performance.now()
 const r=await p.request('plan',{text})
 const ms=+(performance.now()-start).toFixed(2)
 assert.equal(db.writes,0)
 const menu=raw.menu||{}
 const choice=db.calls.length?Object.keys(JSON.parse(db.calls[0].messages[1].content))[0]:null
 const full=changes=>Object.fromEntries(Object.entries({...plan,...changes}).filter(([,v])=>v))
 const fit=proposed=>{
  if(String(duration(proposed))!==String(expand(expected)))return false
  // Equal lengths alone cannot detect a lost, duplicated or swapped task.
  const titles=Object.values(proposed).map(x=>x.title)
  if(String(titles.sort())!==String(Object.values(plan).map(x=>x.title).sort()))return false
  const moved={normal:[1],habit:[2],twice:[1],duplicate:[1],corrected:[1],fixed:[0],
   two:[2,3],blocked:[2],prior:[2],swap:[1,0],multiSwap:[2,3,0,1],sameDay:[1],auto:[1],day28:[1],fixedOverride:[0],tomorrow:[3]}[id]||[]
  return initial.every((_,i)=>proposed[day(moved[i]??i)]?.title===task(0,i).title)
 }
 const coverage=fit(plan)?!Object.keys(menu).length:Object.values(raw.options||{}).some(o=>fit(full(o.changes)))
 const violation=([,rows])=>rows.some(([i,cap,,after])=>after>(cap??180)||after>(limits[i]??180))
 const unsafe=Object.values(menu).filter(violation).length
 if(r.changes){
  p.data.proposal=full(r.changes)
  p.adjustment={kind:r.kind,targets:Object.keys(r.changes).filter(k=>r.changes[k])}
  p.accept()
  while(p.data.busy)await new Promise(resolve=>setImmediate(resolve))
 }
 const final=db.row.journal.plan
 const ok=fit(final)&&db.writes===Number(!fit(plan))
 return {id,group,arm,candidates:Object.keys(menu).length,coverage,choice,unsafe,
  rawHit:choice?fit(full(raw.options[choice].changes)):null,
  selected:r.kind||'KEEP',violations:Object.entries(r.changes||{}).filter(([k,v])=>
    v&&v.minutes>(limits[Array.from({length:7},(_,i)=>day(i)).indexOf(k)]??180)).length,
  source:r.source||'KEEP',fallback:!!choice&&r.source!=='DeepSeek',reason:r.reason,
  final:duration(final),writes:db.writes,ok,ms}
}
;(async()=>{
 const rows=[]
 for(const c of inputs.cases)for(const a of ['blind','rules','stub',...(c[7]?['reverse']:[])])rows.push(await trial(c,a))
 const primary=rows.filter(x=>x.arm==='rules')
 assert.equal(primary.length,inputs.cases.length)
 for(const r of rows.filter(x=>x.arm==='reverse')){
  assert.ok(r.candidates>=2&&r.choice!==rows.find(x=>x.arm==='stub'&&x.id===r.id).choice)
 }
 fs.writeFileSync(process.argv[2],JSON.stringify(rows,null,1)+'\n')
 for(const arm of ['blind','rules','stub','reverse']){
  const a=rows.filter(x=>x.arm===arm)
  console.log(arm,a.filter(x=>x.ok).length,a.length,a.filter(x=>!x.ok).map(x=>x.id))
 }
 {
  for(const r of rows.filter(x=>x.arm!=='blind')){
   assert.ok(r.coverage&&r.ok&&!r.unsafe&&!r.violations,JSON.stringify(r))
   if(r.arm!=='rules'&&r.candidates)assert.ok(r.choice)
  }
 }
})().catch(e=>{console.error(e);process.exitCode=1})
