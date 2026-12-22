// Only synthetic files with a frozen manifest are allowed. No real wx/DB/HTTP.
const fs=require('node:fs'),crypto=require('node:crypto'),path=require('node:path')
const assert=require('node:assert/strict')
const {client,cloud}=require('./tests/wechat/fixture')
const service=require('./services/speech')
const {date}=require('./apps/wechat/logic')
const dir=process.argv[2],group=process.argv[3]
const manifest=JSON.parse(fs.readFileSync(path.join(dir,group+'.json')))
process.env.EV_SECRET='synthetic'
async function run(file){
 const bytes=fs.readFileSync(path.join(dir,file))
 const sha256=crypto.createHash('sha256').update(bytes).digest('hex')
 assert.equal(sha256,manifest[file])
 const db=cloud(),p=client(db)
 const rpc=global.fetch
 global.fetch=(url,opts)=>url.startsWith('https://api.weixin.qq.com/')?
  {ok:true,json:async()=>({openid:'synthetic'})}:rpc(url,opts)
 await p.load()
 p.audioConsent=true
 const callbacks={}
 let calls=0,reply,ms
 Object.assign(p.ui,{
  getRecorderManager:()=>({onStart:f=>callbacks.start=f,onStop:f=>callbacks.stop=f,onError(){},
    start(){callbacks.start()},stop(){callbacks.stop({duration:3400,tempFilePath:'synthetic.mp3'})}}),
  authorize:o=>o.success(),login:o=>o.success({code:'synthetic'}),
  getFileSystemManager:()=>({unlink(){},readFile:o=>o.success({data:bytes.toString('base64')})}),
  request:async o=>{
   calls++
   const start=performance.now()
   const result=await service.main(o.data)
   ms=Math.round(performance.now()-start)
   reply=JSON.parse(result.body)
   o.success({statusCode:result.statusCode,data:reply})
  }
 })
 p.holdStart({touches:[{clientY:155}]})
 p.holdEnd()
 while(p.data.busy)await new Promise(resolve=>setImmediate(resolve))
 assert.equal(calls,1)
 const entries=db.row.journal.entries
 assert.ok(entries.length<=1&&db.writes<=1)
 const entry=entries[0]
 return {file,sha256,ms,raw:reply?.original??reply?.text??'',text:entry?.text??'',
  saved:entries.length===1&&db.writes===1,kind:entry?.kind??null,day:entry?.day??null,today:date()}
}
;(async()=>{
 const rows=[]
 for(const f of Object.keys(manifest))rows.push(await run(f))
 fs.writeFileSync('observed.json',JSON.stringify(rows))
})().catch(e=>{console.error(e);process.exitCode=1})
