const test=require('node:test')
const assert=require('node:assert/strict')
const {cloud,client}=require('./fixture')
const {date}=require('../../apps/wechat/logic')
const {validRows,safeMenu}=require('../../.venv/verify41/evolve-v4/menu')
const cases=require('../../experiments/v4_2/cases.json')
const day=date()
const base={minutes:35,title:'私有标记卧推60公斤3组8次'}
const journal={plan:{[day]:base},entries:[{id:88,kind:2,text:'不可外发的内容',day}]}
const text='今天只有15分钟'
const idle=async p=>{while(p.data.busy)await new Promise(resolve=>setImmediate(resolve))}

test('native review, reject, edit limits, confirm and undo via packaged handler',async()=>{
 const db=cloud(journal),p=client(db)
 await p.load()
 p.schedule({detail:{value:text}})
 p.suggest();await idle(p)
 assert.equal(p.data.diff.length,2)
 assert.equal(db.writes,0)
 p.decline();p.accept();await idle(p)
 assert.equal(db.writes,0)
 p.schedule({detail:{value:text+'，别挪'}})
 p.suggest();await idle(p)
 assert.match(p.data.diff[0].after,/15 分钟/)
 p.accept();await idle(p)
 assert.equal(db.row.journal.plan[day].minutes,15)
 assert.equal(db.row.journal.adjustments.length,1)
 p.revert();await idle(p)
 assert.deepEqual(db.row.journal.plan,journal.plan)
 assert.equal(db.row.journal.adjustments.length,0)
})
test('evidence opens original source, editing or rejecting never applies an old proposal',async()=>{
 const db=cloud({plan:journal.plan,entries:[1,2,3].map(i=>({id:i,text:'加班没练',day:date(-7*i),kind:1}))})
 const p=client(db);await p.load()
 p.suggest();await idle(p)
 assert.equal(p.data.basis.length,3)
 p.write({currentTarget:{dataset:{id:p.data.basis[0].id}}})
 assert.equal(p.data.draft,'加班没练')
 p.draft({detail:{value:'完成了训练'}});p.selectType({currentTarget:{dataset:{kind:0}}})
 p.saveEntry();await idle(p)
 p.suggest();await idle(p)
 assert.equal(p.data.proposal,null)
 assert.deepEqual(db.row.journal.plan,journal.plan)
})
test('model opt-in, revocation, budget, kill switch, no user data or model writes',async()=>{
 const db=cloud(journal)
 const plan=()=>db.send('plan',{text})
 await plan()
 db.row.entitled=false
 await assert.rejects(db.send('consent',{enabled:true}),e=>e===403)
 db.row.entitled=true
 await db.send('consent',{enabled:true})
 db.charge=false;await plan()
 db.charge=true;process.env.EV_MODEL_DISABLED='1'
 try{await plan()}finally{process.env.EV_MODEL_DISABLED='0'}
 assert.equal(db.calls.length,0)
 assert.equal((await plan()).source,'DeepSeek')
 const input=JSON.parse(db.calls[0].messages[1].content)
 assert.deepEqual(Object.keys(input),['C1','C2'])
 for(const [kind,rows] of Object.values(input)){
  assert.ok(['RESCHEDULE','SHORTEN'].includes(kind));assert.ok(validRows(rows))
 }
 db.model=()=>'{"choice":"TOTAL"}'
 await db.send('weekly')
 assert.deepEqual(JSON.parse(db.calls[1].messages[1].content),[0,0,0,0])
 assert.doesNotMatch(JSON.stringify(db.calls),/私有标记|不可外发|合成原声|synthetic-only|今天只有|20\d\d-\d\d-|audio|openid|ticket/)
 await db.send('consent',{enabled:false});await plan()
 assert.equal(db.calls.length,2)
 assert.equal(db.writes,0)
})
test('timeout, unknown ID, duplicated key or extra fields all fall back without writing',async()=>{
 const db=cloud(journal);db.row.enabled=true
 for(const answer of [null,'{"choice":"C1","choice":"C2"}','{"choice":"C1","text":"x"}','{"choice":"C99"}','{"choice":["C1"]}','not-json']){
  db.model=()=>{if(answer===null)throw new DOMException('timeout','TimeoutError');return answer}
  const result=await db.send('plan',{text})
  assert.match(result.source,/使用规则/)
  assert.equal(result.kind,'RESCHEDULE')
 }
 db.model=()=>'{"choice":"KEEP"}'
 assert.equal((await db.send('plan',{text})).changes,undefined)
 assert.equal(db.writes,0)
})
test('offline pressure tests never reach a model or database',()=>{
 for(const [,rows] of cases.stress)assert.equal(validRows(rows),false)
 for(const rows of [[],[[7,5,10,5]],[[0,null,1,0],[0,3,3,1]],[[0,30,'x',1]],[[0,30,15,10,99]]])assert.equal(validRows(rows),false)
 const dirty={preferred:'C1',menu:{C1:['SHORTEN',[[0,15,35,15]]]},options:{C1:{changes:{[day]:base}}}}
 assert.equal(safeMenu(dirty,journal,day),false)
})
test('explicit refusal or pain never causes a call; stale confirmation cannot override another device',async()=>{
 const db=cloud(journal);db.row.enabled=true
 for(const s of ['今天没时间，不要改','今天膝盖疼，只有15分钟','今天身体不舒服，只有10分钟']){
  assert.equal((await db.send('plan',{text:s})).changes,undefined)
 }
 assert.equal(db.calls.length,0)
 const p=client(db);await p.load()
 p.schedule({detail:{value:text}});p.suggest();await idle(p)
 await db.send('save',{journal:{...journal,plan:{}}})
 p.accept();await idle(p)
 assert.equal(p.data.proposal,null)
 assert.deepEqual(db.row.journal.plan,{})
})
test('no microphone permission still allows typing and saving',async()=>{
 const db=cloud(),p=client(db);await p.load()
 p.audioConsent=true
 p.ui.authorize=o=>o.fail()
 p.holdStart({touches:[{clientY:150}]})
 p.ui.modal.success({confirm:false})
 p.draft({detail:{value:'今天完成深蹲三组'}})
 p.saveEntry();await idle(p)
 assert.equal(db.row.journal.entries.length,1)
 assert.equal(db.calls.length,0)
})

test('injected ASR weight error 60 to 16: correcting the receipt recalculates the next proposal',async()=>{
 const plan=Object.fromEntries([-3,-2,-1,0,1].map(i=>[date(i),{title:'深蹲60公斤3组8次',minutes:35}]))
 const missed=i=>({id:i,day:date(-i),text:'深蹲16公斤3组8次',kind:0})
 const db=cloud({plan,entries:[missed(2),missed(3)]})
 const p=client(db);await p.load()
 p.pendingNote=missed(1)
 await p.saveQuick()
 assert.equal((await db.send('plan',{text})).kind,'SHORTEN')
 p.editQuick();p.draft({detail:{value:'深蹲60公斤3组8次'}})
 p.saveEntry();await idle(p)
 assert.equal(db.row.journal.entries.length,3)
 assert.equal((await db.send('plan',{text})).kind,'RESCHEDULE')
 assert.deepEqual(db.row.journal.plan,plan)
})

test('recorded rest triggers a suggestion; correcting past results changes the day without auto-writing',async()=>{
 const task={title:'深蹲60公斤3组8次',minutes:35}
 const plan=Object.fromEntries([0,-5,-19,-33].map(i=>[date(i),task]))
 const entries=[-5,-19,-33].map(i=>({id:-i,text:task.title,day:date(i),kind:0}))
 const db=cloud({entries,plan}),p=client(db)
 await p.load()
 await p.commitEntry({id:88,kind:2,text:'今天不想练',day:date()})
 const summary=await db.send('summary')
 assert.match(summary.proactive,/达标/)
 assert.match((await db.send('ask',{text:'哪天练得稳？'})).answer,/达标 3 天/)
 p.suggest();await idle(p)
 assert.ok(p.data.proposal[date(2)])
 assert.equal(p.data.basis.filter(x=>x.label.includes('目标')).length,3)
 const old=entries[0]
 await p.commitEntry({...old,text:'深蹲60公斤1组8次'},old)
 p.suggest();await idle(p)
 assert.ok(p.data.proposal[date(1)])
 assert.equal(db.writes,2)
 assert.deepEqual(db.row.journal.plan,plan)
 p.accept();await idle(p)
 assert.ok(db.row.journal.plan[date(1)])
 p.revert();await idle(p)
 assert.deepEqual(db.row.journal.plan,plan)
})
test('original speech wording is recoverable from the receipt, with no automatic new entry',async()=>{
 const db=cloud(),p=client(db)
 await p.load()
 assert.equal(p.voiceKind('今天深顿八十公经四组六次'),2)
 assert.equal(p.voiceKind('今天深蹲八十公斤四组六次'),0)
 assert.equal(p.voiceKind('今天没练'),1)
 p.voiceOriginal='今天我推六十公斤三组八次'
 p.pendingNote={id:11,kind:0,day,text:'今天卧推六十公斤三组八次'}
 await p.saveQuick()
 assert.equal(p.data.voiceAdjusted,true)
 p.editQuick()
 p.ui.modal.success({cancel:true})
 assert.equal(p.data.draft,'今天我推六十公斤三组八次')
 assert.equal(db.writes,1)
 assert.equal(db.row.journal.entries.length,1)
})
