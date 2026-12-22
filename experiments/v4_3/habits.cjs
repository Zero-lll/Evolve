// Synthetic relative days. Run with an extracted package and compare before/after.
const {cloud,client}=require('../../tests/wechat/fixture')
const {date}=require('../../apps/wechat/logic')
const assert=require('node:assert/strict')
const fs=require('node:fs')
const task={title:'深蹲60公斤3组8次',minutes:35}
const history=[-5,-19,-33]
const cases=[
 ['stable',history,'今天只有15分钟',2],
 ['two',history.slice(0,2),'今天只有15分钟',1],
 ['duplicate',[-5,-5,-19],'今天只有15分钟',1],
 ['extra',history,'今天只有15分钟',1],
 ['reset',history,'今天只有15分钟',1],
 ['unavailable',history,'今天只有15分钟，后天没时间',1],
 ['current',history,'今天只有15分钟，明天有40分钟',1],
 ['fixed',history,'今天只有15分钟，别挪',0],
 ['partial',history,'今天只有15分钟',1],
 ['old',[-33,-40,-47],'今天只有15分钟',1],
 ['rest',history,'今天不想练',2],
 ['sore',history,'今天肩膀疼，只有15分钟',null],
 ['newer',[-4,-11,-18,-5,-12,-19,-26],'今天只有15分钟',2],
 ['refuse',history,'今天不想练，别改计划',null]
]
async function run(){
 const out=[]
 for(const [id,days,text,expected] of cases){
  const entries=days.map((i,n)=>({day:date(i),id:n+1,kind:0,extra:id==='extra'&&n===0,
    text:id==='partial'&&n===0?'深蹲60公斤1组8次':task.title}))
  const plan=Object.fromEntries([0,...days].map(i=>[date(i),task]))
  const journal={entries,plan}
  if(id==='reset')journal.learnFrom=date(-20)
  const db=cloud(journal),p=client(db)
  await p.load()
  const r=await db.send('plan',{text})
  const offset=r.changes?[0,1,2,3,4,5,6].find(i=>r.changes[date(i)]):null
  assert.equal(db.writes,0)
  out.push({id,expected,offset,ok:offset===expected,reason:r.reason,sources:r.basis?.length||0})
 }
 console.log(out.filter(x=>!x.ok))
 if(process.argv[2])fs.writeFileSync(process.argv[2],JSON.stringify(out,null,2)+'\n')
 assert.ok(out.every(x=>x.ok))
}
run().catch(e=>{console.error(e.message);process.exitCode=1})
