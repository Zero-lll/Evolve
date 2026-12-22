// Synthetic only. Capture the production request after all scope and menu checks.
const {client,cloud}=require('../../tests/wechat/fixture')
const {date}=require('../../apps/wechat/logic')
const assert=require('node:assert/strict')
const fs=require('node:fs')
const cases=[
 // duration, available, destination gap, three partial sessions
 [38,14,1,false],[41,19,2,false],[52,22,1,false],
 [38,14,1,true],[41,19,2,true],[52,22,1,true]
]
async function run(onTrial){
 const out=[]
 for(const [minutes,free,gap,partial] of cases){
  const task={title:'深蹲60公斤3组8次',minutes}
  const plan={[date()]:task},entries=[]
  if(partial)for(let n=1;n<=3;n++){
   plan[date(-n)]=task
   entries.push({id:n,day:date(-n),kind:0,text:'深蹲60公斤2组8次'})
  }
  const db=cloud({plan,entries})
  db.row.enabled=true
  const text='今天只有'+free+'分钟'+(gap===2?'，明天没时间':'')
  const expected=partial?'SHORTEN':'RESCHEDULE'
  const p=client(db);await p.load()
  const rule=await db.send('plan',{text})
  assert.equal(rule.kind,expected)
  const body=db.calls[0],menu=JSON.parse(body.messages[1].content)
  assert.equal(Object.keys(menu).length,2)
  assert.ok(Object.values(menu).some(([action,rows])=>action==='RESCHEDULE'&&rows.some(r=>r[0]===gap&&r[3]===minutes)))
  if(onTrial)await onTrial({db,menu,text,expected,id:out.length/2})
  for(const reversed of [false,true]){
   const items=Object.entries(menu)
   const ordered=Object.fromEntries(reversed?items.reverse():items)
   const payload=structuredClone(body)
   payload.messages[1].content=JSON.stringify(ordered)
   out.push({id:cases.findIndex(x=>x[0]===minutes&&x[3]===partial),expected,reversed,payload})
  }
  assert.equal(db.writes,0)
 }
 if(!onTrial)fs.writeFileSync(process.argv[2],JSON.stringify(out,null,2)+'\n')
}
module.exports=run
if(require.main===module)run().catch(e=>{console.error(e);process.exitCode=1})
