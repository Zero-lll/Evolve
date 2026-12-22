const assert=require('node:assert/strict')
const test=require('node:test')
const {date,propose,weeks}=require('../../apps/wechat/logic')
const {main}=require('../../services/legacy-journal/index')
test('missed sessions are counted once per day and moves preserve scheduled days',()=>{
 const j={plan:{[date()]:{minutes:35},[date(1)]:{minutes:35}},entries:[7,14,14].map(n=>({day:date(-n),kind:1}))}
 assert.equal(propose(j,0,false).move,undefined)
 j.entries.push({day:date(-21),kind:1})
 assert.equal(propose(j,0,false).move,2)
 assert.equal(propose(j,15,true).minutes,0)
 j.entries.push({day:date(),kind:0})
 assert.equal(propose(j,15,false).move,undefined)
 assert.equal(weeks([{day:date(-7),kind:0},{day:date(-7),kind:0}])[3],1)
})
test('consent, redaction, quota and invalid model outputs',async()=>{
 const code='synthetic'
 process.env.PHONE_HASH=require('node:crypto').createHash('sha256').update(code).digest('hex')
 process.env.MODEL_KEY='mock'
 let row={rev:2,enabled:false,calls:0,journal:{entries:[{text:'private note'}]}}
 let attempts=0,choice='P'
 global.fetch=async(url,options)=>{
  const data=JSON.parse(options.body)
  if(url.includes('tcloudbasegateway')){
   if(data.patch){
    if(data.counter!==row.calls||data.version_num!==row.rev)return Response.json(null)
    Object.assign(row,data.patch)
   }
   return Response.json(row)
  }
  assert(!options.body.includes('private'))
  assert(!options.body.includes(code))
  assert.equal(row.calls,++attempts)
  return Response.json({choices:[{message:{content:JSON.stringify({choice})}}]})
 }
 const req={action:'plan',code,rev:2,move:1,minutes:10,text:'private'}
 assert.equal((await main({...req,code:'no'})).statusCode,401)
 assert.equal((await main(req)).statusCode,403)
 row.enabled=true
 assert.equal((await main({...req,move:'private'})).statusCode,400)
 assert.equal((await main(req)).statusCode,200)
 assert.equal((await main({...req,action:'weekly',days:[1,2,0,'private']})).statusCode,400)
 choice='TOTAL'
 assert.equal((await main({...req,action:'weekly',days:[1,2,0,3]})).statusCode,200)
 assert.equal((await main(req)).statusCode,502)
 row.calls=40
 assert.equal((await main(req)).statusCode,403)
 assert.equal(attempts,3)
})

test('guest launch, edits and reset never read private data or use the network',async()=>{
 let page,requests=0
 global.Page=p=>{page=p}
 global.wx={getMenuButtonBoundingClientRect:()=>({bottom:40}),removeStorageSync:()=>{},getStorageSync:k=>{assert.equal(k,'music');return '5'},request:()=>{requests++;throw Error()},showToast:()=>{}}
 require('../../apps/wechat/home')
 page.setData=patch=>Object.assign(page.data,patch)
 page.onLoad()
 assert.equal(page.data.page,'首页')
 assert.equal(page.data.guest,true)
 assert.equal(page.data.enabled,false)
 assert.equal(propose(page.j,0,false).move,1)
 await page.save({entries:[]})
 assert.equal(page.j.entries.length,0)
 page.privateLogin()
 page.cancelLogin()
 assert.equal(page.data.guest,true)
 page.demo()
 assert.equal(page.j.entries.length,13)
 await assert.rejects(page.request('load'))
 assert.equal(requests,0)
})

test('guest feedback respects corrections, extra sessions, pain and a duration ceiling',()=>{
 const j={plan:{[date()]:{minutes:35}},entries:[7,14,21].map(n=>({day:date(-n),kind:1}))}
 j.entries.push({day:date(-7),kind:0,extra:true})
 assert.equal(propose(j,0,false).move,1)
 j.entries.at(-1).extra=false
 assert.equal(propose(j,0,false).move,undefined)
 assert.equal(propose(j,40,false).minutes,0)
 j.entries.push({day:date(),kind:2,text:'肩膀疼'})
 assert.equal(propose(j,15,false).move,undefined)
})
