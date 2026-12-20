function normalize(channels,rate){
 if(!Number.isInteger(rate)||rate<8000||rate>48000||!channels.length||channels.length>2)throw Error('wav')
 const n=channels[0].length
 if(n<rate*.2||n>rate*31)throw Error('wav')
 const out=new Float32Array(Math.floor(n*16000/rate))
 for(let i=0;i<out.length;i++){
  const pos=i*rate/16000,k=Math.floor(pos),f=pos-k
  for(const channel of channels)out[i]+=(channel[k]*(1-f)+channel[Math.min(n-1,k+1)]*f)/channels.length
 }
 return out
}
function wav(b){
 if(b.length<44||b.toString('ascii',0,4)!=='RIFF'||b.toString('ascii',8,12)!=='WAVE')throw Error('wav')
 let rate,count,bits,format,pcm
 for(let i=12;i+8<=b.length;){
  let size=b.readUInt32LE(i+4)
  const tag=b.toString('ascii',i,i+4)
  i+=8
  if(tag==='data'&&(size===0||size===0xffffffff))size=b.length-i
  if(size>b.length-i)throw Error('wav')
  if(tag==='fmt '&&size>=16){
   format=b.readUInt16LE(i);count=b.readUInt16LE(i+2);rate=b.readUInt32LE(i+4);bits=b.readUInt16LE(i+14)
   if(format===65534&&size>=40)format=b.readUInt16LE(i+24)
  }
  if(tag==='data')pcm=b.subarray(i,i+size)
  i+=size+size%2
 }
 if(!pcm||![1,2].includes(count)||!((format===1&&[8,16,24,32].includes(bits))||(format===3&&bits===32)))throw Error('wav')
 const stride=bits/8,n=Math.floor(pcm.length/(count*stride))
 const channels=Array.from({length:count},()=>new Float32Array(n))
 for(let j=0;j<n*count;j++){
  const v=format===3?pcm.readFloatLE(j*4):bits===8?(pcm[j]-128)/128:pcm.readIntLE(j*stride,stride)/2**(bits-1)
  if(!Number.isFinite(v))throw Error('wav')
  channels[j%count][Math.floor(j/count)]=Math.max(-1,Math.min(1,v))
 }
 return normalize(channels,rate)
}
async function decode(buf){
 if(buf.toString('ascii',0,4)==='RIFF')return wav(buf)
 if(buf.length>420000||!(buf.toString('ascii',0,3)==='ID3'||buf[0]===255&&(buf[1]&224)===224))throw Error('wav')
 const {MPEGDecoder}=await import('mpg123-decoder')
 const decoder=new MPEGDecoder()
 await decoder.ready
 try{
  const audio=decoder.decode(buf)
  return normalize(audio.channelData,audio.sampleRate)
 }finally{decoder.free()}
}
module.exports={decode,wav}
