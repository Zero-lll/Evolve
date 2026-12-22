const crypto=require('node:crypto')
const run=require('./bridge')
const {safeMenu,parseChoice}=require('./menu')
const env=process.env
const sha=x=>crypto.createHash('sha256').update(x).digest('hex')
const sign=x=>crypto.createHmac('sha256',env.EV_SIGN).update(x).digest('hex')
const reply=(statusCode,value={})=>({isBase64Encoded:false,statusCode,headers:{'Content-Type':'application/json','Cache-Control':'no-store'},body:JSON.stringify(value)})
async function sync(who,op,version_num,patch){
 const res=await fetch('https://'+env.PHONE_ENV+'.api.tcloudbasegateway.com/v1/rdb/rest/rpc/evolve_vfour',{
  method:'POST',headers:{Authorization:'Bearer '+env.DB_PUBLIC,apikey:env.DB_PUBLIC,'X-Db-Instance':'cloudbase-pg','Content-Type':'application/json'},
  body:JSON.stringify({ticket:env.DB_PASS,who,op,version_num,patch}),signal:AbortSignal.timeout(6500)})
 if(!res.ok)throw Error('storage')
 return res.json()
}
function validDay(s){return typeof s==='string'&&/^20\d\d-\d\d-\d\d$/.test(s)&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString().startsWith(s)}
function valid(j){
 if(!j||!Array.isArray(j.entries)||Buffer.byteLength(JSON.stringify(j))>450000)return false
 if(!j.entries.every(e=>e&&validDay(e.day)&&[0,1,2].includes(e.kind)&&Number.isSafeInteger(e.id)&&typeof e.text==='string'&&e.text.length<=600))return false
 if(j.learnFrom!==undefined&&!validDay(j.learnFrom))return false
 if(j.adjustments!==undefined&&(!Array.isArray(j.adjustments)||j.adjustments.length>60||!j.adjustments.every(a=>
  a&&['RESCHEDULE','SHORTEN','SWAP'].includes(a.kind)&&Array.isArray(a.targets)&&a.targets.length>=1&&a.targets.length<=7&&a.targets.every(validDay))))return false
 if(j.acks!==undefined&&(!Array.isArray(j.acks)||j.acks.length>512||!j.acks.every(k=>typeof k==='string'&&/^\d{10,16}-[a-z0-9]{1,20}$/.test(k))))return false
 if(j.entries.some(e=>e.extra!==undefined&&typeof e.extra!=='boolean'))return false
 if(new Set(j.entries.map(e=>e.id)).size!==j.entries.length)return false
 return [j.plan,j.undo].every(p=>p==null||typeof p==='object'&&!Array.isArray(p)&&Object.entries(p).every(([k,v])=>validDay(k)&&v&&typeof v.title==='string'&&v.title.length<=45&&Number.isInteger(v.minutes)&&v.minutes>=1&&v.minutes<=180))
}
function issue(id){
 const s=id+'.'+(Date.now()+86400000)
 return s+'.'+sign('session:'+s)
}
function identity(req){
 if(typeof req.code==='string'&&sha(req.code)===env.PHONE_HASH)return 'owner'
 const [id,exp,mac]=String(req.token||'').split('.')
 if(/^wx_[a-f0-9]{64}$/.test(id)&&Number(exp)>Date.now()&&sign('session:'+id+'.'+exp)===mac)return id
}
async function login(ticket){
 if(typeof ticket!=='string'||!/^[\w-]{8,160}$/.test(ticket))return reply(401)
 const query=new URLSearchParams({appid:env.EV_APPID,secret:env.EV_SECRET,js_code:ticket,grant_type:'authorization_code'})
 const r=await fetch('https://api.weixin.qq.com/sns/jscode2session?'+query,{redirect:'error',signal:AbortSignal.timeout(7000)})
 const data=await r.json()
 if(!r.ok||!data.openid||data.errcode)return reply(401,{error:'wechat',errcode:data.errcode})
 return reply(200,{token:issue('wx_'+sign('wechat:'+data.openid))})
}
async function model(who,row,action,input){
 const weekly=action==='weekly'
 const options=weekly?['TOTAL','RANGE','RECENT','KEEP']:[...Object.keys(input),'KEEP']
 const rule=weekly?'根据四周训练天数，选择 TOTAL、RANGE、RECENT 或 KEEP。':'选择一个菜单编号。每行是[距今天数,分钟上限,原时长,新时长]。优先完整调期 RESCHEDULE 或互换 SWAP，其次精简 SHORTEN，不能超限。无解选 KEEP。'
 const body=JSON.stringify({model:'deepseek-v4.1-flash-1214',messages:[{role:'system',content:'只输出 JSON 对象，唯一键 choice。'+rule},{role:'user',content:JSON.stringify(input)}],max_tokens:32,response_format:{type:'json_object'},thinking:{type:'disabled'}})
 if(!env.MODEL_KEY||!row.enabled||Buffer.byteLength(body)>1500)return {error:'disabled'}
 try{
  if(!await sync(who,'charge',row.rev))return {error:'limit'}
  const r=await fetch('https://api.openai-proxy.org/v1/chat/completions',{method:'POST',redirect:'error',headers:{Authorization:'Bearer '+env.MODEL_KEY,'Content-Type':'application/json'},body,signal:AbortSignal.timeout(15500)})
  if(!r.ok)return {error:'upstream',status:r.status}
  const result=await r.json()
  const choice=parseChoice(result)
  return options.includes(choice)?{choice}:{error:'invalid'}
 }catch(e){return {error:'model',type:e.name,code:e.cause?.code}}
}
async function handle(req){
 if(req.action==='wechat')return login(req.ticket)
 const modelAvailable=env.EV_MODEL_DISABLED!=='1'&&!!env.MODEL_KEY
 const who=identity(req)
 if(!who)return reply(401)
 if(req.action==='link'){
   if(!modelAvailable)return reply(403)
   if(who==='owner'||typeof req.access!=='string'||sha(req.access)!==env.PHONE_HASH)return reply(400,{error:'access'})
   const result=await sync(who,'link')
   return result.entitled?reply(200,result):reply(409,{error:'linked'})
 }
 const row=await sync(who,'load')
 const owner=row.entitled===true
 const today=new Date(Date.now()+28800000).toISOString().slice(0,10)
 const action=req.action
 if(action==='load')return reply(200,{scope:sign('outbox:'+who).slice(0,32),journal:row.journal,enabled:row.enabled&&modelAvailable,rev:row.rev,owner,modelAvailable})
 if(req.rev!==row.rev)return reply(409)
 if(action==='eraseDiary'){
   if(req.confirm!==true)return reply(400)
   let rev=row.rev
   if(row.enabled){
     const off=await sync(who,'consent',rev,false)
     if(!off)return reply(409)
     rev=off.rev
   }
   const empty={entries:[],plan:{},generation:crypto.randomBytes(16).toString('hex')}
   const cleared=await sync(who,'save',rev,empty)
   return cleared?reply(200,{cleared:true,rev:cleared.rev}):reply(409)
 }
 if(action==='save'){
   const generation=row.journal?.generation||''
   if((req.generation??'')!==generation||(req.journal?.generation??'')!==generation)return reply(409)
 }
 if(action==='consent'&&req.enabled&&!modelAvailable)return reply(403)
 if(action==='save'||action==='consent'){
   if(action==='consent'&&(!owner||typeof req.enabled!=='boolean'))return reply(403)
   if(action==='save'&&Buffer.byteLength(JSON.stringify(req.journal||{}))>450000)return reply(413)
   if(action==='save'&&!valid(req.journal))return reply(400)
   const updated=await sync(who,action,row.rev,action==='save'?req.journal:req.enabled)
   return updated?reply(200,{rev:updated.rev}):reply(409)
 }
 if(!['ask','weekly','plan','summary'].includes(action)||typeof (req.text??'')!=='string'||(req.text||'').length>240)return reply(400)
 const journal={entries:[],plan:{},...row.journal}
 if(!valid(journal))return reply(422)
 const result=await run({journal,today,action,text:req.text||''})
 if(action==='summary')return reply(200,result)
 if(action==='ask')return reply(200,{answer:result.answer})
 const weekly=action==='weekly'
 if(!weekly&&!result.preferred)return reply(200,{reason:result.reason})
 if(!weekly&&!safeMenu(result,journal,today))return reply(200,{reason:'候选校验未通过，保留原计划。'})
 let choice=weekly?'TOTAL':result.preferred
 let source='规则'
 if(row.enabled===true&&owner&&modelAvailable){
   const selected=await model(who,row,action,weekly?result.weeks:result.menu)
   if(!selected.choice){
     source='模型未返回可用结果，使用规则'
   }else{
     choice=selected.choice
     source='DeepSeek'
   }
   if(!weekly&&choice!=='KEEP'&&choice!==result.preferred&&
      (result.strategy||result.partial>=3||result.menu[choice][0]==='SHORTEN')){
     choice=result.preferred
     source='DeepSeek + 完成度校正'
   }
 }
 if(!weekly&&choice==='KEEP')return reply(200,{source,reason:'建议保留原计划。'})
 return weekly?reply(200,{choice,days:result.weeks,source}):reply(200,{today,source,basis:result.basis,kind:result.menu[choice][0],reason:result.reason,...result.options[choice]})
}
exports.main=async event=>{
 try{
  const req=event.body?JSON.parse(event.isBase64Encoded?Buffer.from(event.body,'base64').toString():event.body):event
  return await handle(req)
 }catch{return reply(503,{error:'unavailable'})}
}
