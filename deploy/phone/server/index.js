const crypto = require('node:crypto')
const sha = x => crypto.createHash('sha256').update(x).digest('hex')
function reply(statusCode, value) {
  return {isBase64Encoded:false,statusCode,headers:{'Content-Type':'application/json','Cache-Control':'no-store'},body:JSON.stringify(value)}
}
async function choose(row, req) {
  if (!row.enabled || !process.env.MODEL_KEY || row.calls >= 40) return reply(403,{error:'disabled'})
  let data, rule, options
  if(req.action==='weekly' && Array.isArray(req.days) && req.days.length===4 && req.days.every(n=>Number.isInteger(n)&&n>=0&&n<=7)){
    data=req.days
    rule='数据为最近四个完整周每周训练天数。选择复盘重点：TOTAL总量、RECENT最近一周、RANGE每周分布。不确定选KEEP。'
    options=['TOTAL','RECENT','RANGE','KEEP']
  } else if(req.action==='plan' && [0,1,2,3,4,5,6].includes(req.move) && [0,10,15,20,25,30].includes(req.minutes) && (req.move||req.minutes)){
    data={}
    options=['K','Q']
    if(req.move){data.C1=['POSTPONE',[[0,0,35,0],[req.move,null,0,35]]]; options.push('P')}
    if(req.minutes){data.C2=['SHORTEN',[[0,req.minutes,35,req.minutes]]]; options.push('T')}
    rule='合规菜单有 POSTPONE 则选 P 完整调期，只有 SHORTEN 则选 T 精简。无法判定选 Q。'
  } else return reply(400,{error:'menu'})
  const body=JSON.stringify({model:'deepseek-v4.1-flash-1214',messages:[
    {role:'system',content:'只输出 JSON 对象，唯一键 choice。'+rule},
    {role:'user',content:JSON.stringify(data)}],max_tokens:32,response_format:{type:'json_object'},thinking:{type:'disabled'}})
  if(Buffer.byteLength(body)>1500) return reply(400,{})
  const locked=await change(row,{calls:row.calls+1})
  if(!locked) return reply(409,{})
  try{
    const response=await fetch('https://api.openai-proxy.org/v1/chat/completions',{method:'POST',headers:{Authorization:'Bearer '+process.env.MODEL_KEY,'Content-Type':'application/json'},body,redirect:'error',signal:AbortSignal.timeout(18000)})
    const choice=JSON.parse((await response.json()).choices[0].message.content).choice
    if(response.ok && options.includes(choice)) return reply(200,{choice})
  }catch{}
  return reply(502,{error:'model'})
}
async function sync(row,patch){
  const {PHONE_ENV,DB_PUBLIC,DB_PASS}=process.env
  const response=await fetch('https://'+PHONE_ENV+'.api.tcloudbasegateway.com/v1/rdb/rest/rpc/evolve_phone_sync',{
    method:'POST',headers:{Authorization:'Bearer '+DB_PUBLIC,apikey:DB_PUBLIC,'Content-Type':'application/json','X-Db-Instance':'cloudbase-pg'},
    body:JSON.stringify({ticket:DB_PASS,version_num:row?.rev,counter:row?.calls,patch}),signal:AbortSignal.timeout(6000)})
  if(!response.ok)throw new Error('storage')
  return response.json()
}
const change=sync
exports.main=async event=>{
  try{
    const req=event.body ? JSON.parse(event.isBase64Encoded?Buffer.from(event.body,'base64').toString():event.body) : event
    if(typeof req.code!=='string'||sha(req.code)!==process.env.PHONE_HASH) return reply(401,{})
    const row=await sync()
    if(req.action==='load')return reply(200,{journal:row.journal,rev:row.rev,enabled:row.enabled})
    if(req.rev!==row.rev)return reply(409,{})
    if(req.action==='save'||req.action==='consent'){
      const patch={rev:row.rev+1}
      if(req.action==='consent') patch.enabled=req.enabled===true
      else if(req.journal && Array.isArray(req.journal.entries)&&Buffer.byteLength(JSON.stringify(req.journal))<=450000)patch.journal=req.journal
      else return reply(400,{})
      return await change(row,patch)?reply(200,{rev:patch.rev}):reply(409,{})
    }
    return await choose(row,req)
  }catch(e){console.error('phone',e?.code||e?.name);return reply(503,{error:'storage'})}
}
