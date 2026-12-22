const env=process.env
const fs=require('node:fs')
const config=__dirname+'/engine.json'
// Legacy packages contain only Paraformer weights. Never swap a decoder onto the wrong weights.
const engine=fs.existsSync(config)?JSON.parse(fs.readFileSync(config,'utf8')).engine:'paraformer'
if(!['paraformer','senseVoice'].includes(engine))throw Error('Unknown speech engine')
let model
const {decode}=require('./audio')
function speech(samples){
 let peak=0
 for(const s of samples)peak=Math.max(peak,Math.abs(s))
 if(peak<0.003)return ''
 if(!model){
  const sherpa=require('sherpa-onnx-node')
  const weights=__dirname+'/model.int8.onnx'
  const decoder=engine==='senseVoice'
   ?{senseVoice:{model:weights,language:'zh',useInverseTextNormalization:1}}
   :{paraformer:{model:weights}}
  model=new sherpa.OfflineRecognizer({featConfig:{sampleRate:16000,featureDim:80},
   modelConfig:{...decoder,tokens:__dirname+'/tokens.txt',numThreads:1,provider:'cpu',debug:0}})
 }
 const stream=model.createStream()
 stream.acceptWaveform({samples,sampleRate:16000})
 model.decode(stream)
 return model.getResult(stream).text.trim()
}
// Repair acoustic homophones only inside one explicit strength record.
// Neither ambiguous dates nor numerical values are inferred.
const motionWords={
 '我推':'卧推','我退':'卧推','卧退':'卧推','握推':'卧推','卧腿':'卧推',
 '身蹲':'深蹲','深敦':'深蹲','硬啦':'硬拉','硬喇':'硬拉','燕拉':'硬拉',
 '弯局':'弯举','弯曲':'弯举','弯取':'弯举','万举':'弯举','湾举':'弯举','万局':'弯举',
 '屯桥':'臀桥','臀乔':'臀桥','测评举':'侧平举','侧平局':'侧平举','测平举':'侧平举',
 '钢铃划船':'杠铃划船','杠铃华船':'杠铃划船','钢铃滑船':'杠铃划船',
 '高位下拉':'高位下拉','高位下啦':'高位下拉','高位夏拉':'高位下拉',
 '深顿':'深蹲','深尊':'深蹲','深盾':'深蹲','圣顿':'深蹲',
 '应拉':'硬拉','营拉':'硬拉','也拉':'硬拉',
 '推局':'推举','腿局':'腿举',
 '杠铃滑船':'杠铃划船','哑铃滑船':'哑铃划船'
}
const number='[0-9一二两三四五六七八九十百零点.]+'
const boundary='(^|[，,。]|今天|昨天|前天|完成了|练了|做了|练完|做完|练的|刚才|这次)'
const names=Object.keys(motionWords).join('|')+'|卧推|深蹲|硬拉|推举|弯举|腿举|臀桥|侧平举|划船|哑铃划船|杠铃划船|高位下拉'
const phrase=new RegExp(boundary+'('+names+')([，, ]*(?:重量是|重量为|用了|负重)?'+number+')(公斤|千克|公经|公金|公进|公精|公今|kg)([^。！？]{0,34})','i')
function transcript(original){
 if(/不确定|计划|准备|打算|别记|取消|没做|没练|明天|后天|下周|下次|或者|可能|大概|[?？]/.test(original))return {text:original}
 const text=original.replace(phrase,(match,prefix,motion,mass,unit,tail)=>{
  const pairs=new RegExp('('+number+')(组|足)([，, ]*(?:每组|各)?'+number+'(?:次|个|下))')
  tail=tail.replace(/(组[，, ]*)没组(?=[一二两三四五六七八九十0-9]+次)/,'$1每组')
  if(!pairs.test(tail))return match
  const corrected=tail.replace(pairs,'$1组$3').replace(/圆丁(?=[一二两三四五六七八九十0-9]+组只做)/,'原定')
  return prefix+(motionWords[motion]||motion)+mass+(unit==='千克'?unit:'公斤')+corrected
 })
 return text===original?{text}:{text,original}
}
exports.transcript=transcript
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
  return reply(200,transcript(text))
 }catch(e){
  return reply(e.message==='wav'?422:503)
 }
}
exports.speech=speech
