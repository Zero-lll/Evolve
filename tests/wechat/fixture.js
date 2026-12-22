// In-memory adapter for the native Page and the freshly extracted cloud entry.
const assert=require('node:assert/strict')
const crypto=require('node:crypto')
const code='synthetic-only'
Object.assign(process.env,{PHONE_HASH:crypto.createHash('sha256').update(code).digest('hex'),
 MODEL_KEY:'test', EV_SIGN:'test',EV_MODEL_DISABLED:'0',PHONE_ENV:'invalid',DB_PASS:'test',DB_PUBLIC:'test'})
let template
global.Page=p=>{template=p}
require('../../apps/wechat/home')
const {main}=require('../../.venv/verify41/evolve-v4/index')
const copy=structuredClone

function cloud(journal={entries:[],plan:{}}){
 const db={row:{rev:1,enabled:false,entitled:true,journal:copy(journal)},charge:true,calls:[],writes:0}
 global.fetch=async(url,{body,signal})=>{
  const data=JSON.parse(body)
  const row=db.row
  const ok=x=>({ok:true,json:async()=>copy(x)})
  if(data.op==='load')return ok(row)
  if(data.op==='charge')return ok(db.charge&&row.enabled&&row.rev===data.version_num)
  if(['save','consent'].includes(data.op)){
   if(row.rev!==data.version_num)return ok(null)
   if(data.op==='save'){row.journal=data.patch;db.writes++}
   else row.enabled=data.patch
   row.rev++
   return ok(row)
  }
  assert.ok(data.messages&&signal)
  db.calls.push(data)
  const menu=JSON.parse(data.messages[1].content)
  const content=db.model?db.model(menu):JSON.stringify({choice:Object.keys(menu)[0]})
  return ok({choices:[{message:{content}}]})
 }
 db.send=async(action,params={})=>{
  const r=await main({code,action,rev:db.row.rev,...params})
  if(r.statusCode!==200)throw r.statusCode
  return JSON.parse(r.body)
 }
 return db
}
function client(db,storage=new Map()){
 const ui={messages:[],getStorageSync:k=>copy(storage.get(k)),
  setStorageSync:(k,v)=>storage.set(k,copy(v)),removeStorageSync:k=>storage.delete(k),
  setNavigationBarColor(){},hideKeyboard(){},showToast:({title})=>ui.messages.push(title),
  showModal:o=>{ui.modal=o}}
 const page={...template,ui,data:copy(template.data),code,rev:0,
  setData(p,cb){Object.assign(this.data,p);cb?.()},
  activate(){global.wx=ui;return this},
  async request(action,params){
   if(this.offline)throw 0
   const result=await db.send(action,{rev:this.rev,...params})
   if(action==='save'&&this.loseAck){this.loseAck=false;throw 0}
   return result
  }}
 page.data.page='首页'
 return page.activate()
}
// Serialize both sides of the native request boundary for login/scope tests.
function nativeClient(db,disk){
 const p=client(db,disk)
 p.request=template.request
 p.code=''
 p.ui.request=async({data,success,fail})=>{
  if(p.offline)return fail()
  const r=await main({body:JSON.stringify(data)})
  success({statusCode:r.statusCode,data:JSON.parse(r.body)})
 }
 return p
}
module.exports={cloud,client,code,nativeClient}
