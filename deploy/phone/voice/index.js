const env=process.env
let model
const {decode}=require('./audio')
function speech(samples){
 let peak=0
 for(const s of samples)peak=Math.max(peak,Math.abs(s))
 if(peak<0.003)return ''
 if(!model){
  const sherpa=require('sherpa-onnx-node')
  model=new sherpa.OfflineRecognizer({featConfig:{sampleRate:16000,featureDim:80},
   modelConfig:{paraformer:{model:__dirname+'/model.int8.onnx'},tokens:__dirname+'/tokens.txt',numThreads:1,provider:'cpu',debug:0}})
 }
 const stream=model.createStream()
 stream.acceptWaveform({samples,sampleRate:16000})
 model.decode(stream)
 return model.getResult(stream).text.trim()
}
const reply=(statusCode,data={})=>({statusCode,isBase64Encoded:false,headers:{'Content-Type':'application/json','Cache-Control':'no-store'},body:JSON.stringify(data)})
exports.main=async event=>{
 try{
  const req=event.body?JSON.parse(event.isBase64Encoded?Buffer.from(event.body,'base64').toString():event.body):event
   if(typeof req.ticket!=='string'||!/^[a-zA-Z0-9_-]{8,160}$/.test(req.ticket)||!env.EV_SECRET)return reply(401)
   const q=new URLSearchParams({appid:env.EV_APPID,secret:env.EV_SECRET,js_code:req.ticket,grant_type:'authorization_code'})
   const r=await fetch('https://api.weixin.qq.com/sns/jscode2session?'+q,{signal:AbortSignal.timeout(5000),redirect:'error'})
   if(!r.ok||!(await r.json()).openid)return reply(401)
  if(typeof req.audio!=='string'||req.audio.length>4200000)return reply(413)
  const text=speech(await decode(Buffer.from(req.audio,'base64')))
  return reply(200,{text})
 }catch(e){
  return reply(e.message==='wav'?422:503)
 }
}
exports.speech=speech
