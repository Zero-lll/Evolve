// Replay real, anonymized model replies without network or credentials.
const fs=require('node:fs'),assert=require('node:assert/strict')
const {parseChoice}=require('../../.venv/verify41/evolve-v4/menu')
const frozen=require('./menus.json')
const all=[]
for(const file of ['responses','prompt-trial']){
 const rows=fs.readFileSync(__dirname+'/'+file+'.jsonl','utf8').trim().split(/\r?\n/).map(x=>JSON.parse(x))
 for(const r of rows)all.push({...r,file})
}
const results={}
require('./menus.cjs')(async({id,db,menu,text,expected})=>{
 for(const row of all.filter(x=>x.id===id)){
  const orig=frozen.find(x=>x.id===id&&x.reversed===row.reversed)
  assert.deepEqual(menu,JSON.parse(orig.payload.messages[1].content))
  assert.equal(orig.expected,expected)
  const key=row.file+'-'+row.model
  const r=results[key]??={requests:0,raw:0,full:0,final:0,corrections:0,reserved:0,estimate:0,ms:[]}
  const choice=parseChoice({choices:[{message:{content:row.reply}}]})
  db.model=()=>row.reply
  const answer=await db.send('plan',{text})
  r.requests++
  r.raw+=Number(menu[choice]?.[0]===expected)
  r.full+=Number(menu[choice]?.[0]==='RESCHEDULE')
  r.final+=Number(answer.kind===expected)
  r.corrections+=Number(answer.source!=='DeepSeek')
  r.estimate+=row.estimate||0
  r.reserved+=row.reserved
  r.ms.push(row.ms)
 }
}).then(()=>{
 assert.equal(Object.keys(results).length,3)
 for(const r of Object.values(results)){
  assert.equal(r.requests,12)
  assert.equal(r.final,12)
 }
 console.log(results)
 fs.writeFileSync(process.argv[2],JSON.stringify(results,null,2)+'\n')
}).catch(e=>{console.error(e);process.exitCode=1})
