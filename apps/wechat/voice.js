// Home: hold to record, release to transcribe. Editor: manual dictation.
const {date}=require('./logic')
const message=e=>({401:'微信验证失败，请重试',413:'录音太长，请分段说',422:'音频格式不支持，请重新录制',503:'识别服务忙，请重试',empty:'没听清，试着靠近一点',long:'文字超过 600 字，请分段说',short:'按住说话，松手后自动保存'})[e]||'转写未完成，请重试'
const toast=title=>wx.showToast({title,icon:'none',duration:2600})
const erase=file=>{if(file)wx.getFileSystemManager().unlink({filePath:file,fail:()=>{}})}
module.exports={
 voiceKind(text){
  const kind=this.classify(text)
  // A garbled set count alone must not mark the day's training complete.
  if(kind===0&&/公斤|组|次/.test(text)&&
     !/深蹲|卧推|硬拉|俯卧撑|引体向上|仰卧起坐|划船|推举|弯举|腿举|平板支撑|臀桥|高位下拉|侧平举|箭步蹲|练完|完成了|训练完成/.test(text))return 2
  return kind
 },
 holdStart(e){
  if(this.data.page!=='首页'||this.data.busy||this.data.voiceState||this.micActive||this.data.voiceError)return
  this.quick=true;this.held=true;this.cancelled=false
  this.touchY=e.touches[0].clientY
  this.noteDay=date()
  this.voiceGeneration=this.j?.generation||''
  this.setData({savedNote:null,cancelling:false})
  this.beginRecording()
 },
 holdMove(e){
  if(!this.held||!e.touches.length)return
  const cancelling=this.touchY-e.touches[0].clientY>70
  if(cancelling!==this.data.cancelling)this.setData({cancelling})
 },
 holdEnd(){
  if(!this.held)return
  if(this.data.cancelling){this.holdCancel();return}
  this.held=false
  if(this.data.voiceState==='recording')this.endRecording()
  else if(this.data.voiceState==='starting'&&!this.micActive){
   this.haltVoice();this.resumeMusic();toast('授权后再按住，看到正在听就可以说话')
  }
 },
 holdCancel(){
  if(!this.held)return
  this.held=false;this.cancelled=true
  this.haltVoice();this.resumeMusic();this.setData({cancelling:false})
  toast('已取消')
 },
 abandonQuick(){
  if(this.data.busy)return
  if(this.pendingNote&&this.queue&&this.box)this.storeQueue(this.queue.filter(x=>x.id!==this.pendingNote.id))
  this.dropQuick()
 },
 dropQuick(){
  this.clearClip();this.quick=false;this.pendingNote=null
  this.voiceOriginal=''
  this.setData({voiceError:'',unsaved:'',savedNote:null,voiceAdjusted:false})
 },
 editQuick(){
  const item=this.data.savedNote
  if(item&&this.j.entries.some(x=>x.id===item.id)){
   const original=this.voiceOriginal
   this.dropQuick()
   this.write({currentTarget:{dataset:{id:item.id}}})
   if(original&&this.editBase===item){
    const session=this.session
    wx.showModal({title:'已校正训练用词',content:'语音原文：'+original,confirmText:'保留校正',cancelText:'恢复原文',success:r=>{
     if(r.cancel&&session===this.session&&this.editBase===item&&this.data.draft===item.text)
      this.draft({detail:{value:original}})
    }})
   }
  }
 },
 async saveQuick(){
  const note=this.pendingNote
  if(!this.data.guest){
   if(this.recheck)await this.load()
   this.recheck=true
  }
  if((this.voiceGeneration||'')!==(this.j.generation||''))throw 409
  const existing=this.j.entries.find(x=>x.id===note.id)
  if(existing&&existing.text!==note.text)throw 409
  if(this.commitEntry){
   await this.commitEntry(note)
   if(!this.j.entries.some(x=>x.id===note.id&&x.text===note.text)){
    this.dropQuick();toast('记录已在其他设备更新，请查看记忆');return
   }
  }else if(!existing)await this.save({entries:[note,...this.j.entries]},true)
  this.recheck=false
  const original=this.voiceOriginal
  this.dropQuick()
  this.voiceOriginal=original
  this.setData({voiceAdjusted:!!original,savedNote:note,checkVoice:/公斤|组|次|昨天|前天|我推|重量/.test(note.text),pending:note.kind===1||/没时间|加班|出差|分钟|不想练|想休息/.test(note.text)?note.text.slice(0,240):'',pendingDay:note.day})
 },
 async retryQuick(){
  if(this.data.busy||!this.quick)return
  if(!this.pendingNote)return this.sendAudio()
  this.setData({busy:true,voiceError:''})
  try{await this.saveQuick()}catch(e){this.saveProblem(e)}
  finally{this.setData({busy:false})}
 },
 saveProblem(e){
  if(e===401&&this.data.queued&&this.demo){
   this.stop();this.demo();toast('文字已暂存，请重新登录同步');return
  }
  this.setData({unsaved:this.pendingNote.text,voiceError:e===507?'本机空间不足，请复制文字':e===413?'云端空间已满，请复制文字':e===401?'登录过期，请复制文字后重新登录':e===409?'云端有变更，请复制文字后核对记忆':'尚未确认保存，请重试'})
 },
 copyQuick(){if(this.pendingNote)wx.setClipboardData({data:this.pendingNote.text})},

 keyboard(e){if(this.data.page==='记一笔')this.setData({keyboard:Math.max(0,e.detail.height||0)})},
 selectType(e){this.manual=true;this.setData({kind:Number(e.currentTarget.dataset.kind)})},
 cancelNote(){
  if(this.data.busy)return
  const exit=()=>this.back()
  if(this.data.draft!==this.original||!!this.data.extra!==!!this.editBase?.extra||this.data.kind!==this.initialKind||this.data.day!==this.initialDay||this.clip||this.micActive){
   wx.showModal({title:'离开这条记录？',content:'未保存的修改和临时录音会被丢弃。',confirmText:'离开',cancelText:'继续写',success:r=>{if(r.confirm)exit()}})
  }else exit()
 },
 pauseMusic(){if(this.audio){this.resumeTrack=this.track;this.stop()}},
 resumeMusic(){if(this.resumeTrack!=null&&!this.hidden){
   const i=this.resumeTrack;this.resumeTrack=null;this.play(i)
 }},
 releaseAudio(){
   if(this.audition){this.audition.destroy();this.audition=null}
   this.setData({listening:false})
 },
 clearClip(){
   this.releaseAudio()
   erase(this.clip);this.clip=null
   this.setData({clipReady:false,seconds:0,converted:false})
   this.resumeMusic()
 },
 haltVoice(dispose=false){
   this.held=false
   this.micEpoch=(this.micEpoch||0)+1
   clearInterval(this.clock);clearTimeout(this.watch)
   if(this.micActive){
    this.skipRecording=true
    this.watch=setTimeout(()=>this.micFailed(),3500)
    try{this.mic.stop()}catch{this.micFailed()}
   }
   this.releaseAudio()
   if(dispose){this.clearClip();this.setData({voiceState:'',keyboard:0,typing:false})}
   else this.setData({voiceState:''})
 },
 bindMic(){
   if(this.mic)return
   const mic=this.mic=wx.getRecorderManager()
   mic.onStart(()=>{
    if(!this.micActive||this.skipRecording||this.data.page!==(this.quick?'首页':'记一笔')||this.hidden){mic.stop();return}
    clearTimeout(this.watch)
    this.setData({voiceState:'recording',seconds:0})
    if(this.quick&&!this.held){this.endRecording();return}
    if(this.quick&&wx.vibrateShort){try{wx.vibrateShort({type:'light',fail:()=>{}})}catch{}}
    this.watch=setTimeout(()=>this.endRecording(),30500)
    const start=Date.now()
    this.clock=setInterval(()=>this.setData({seconds:Math.min(30,Math.floor((Date.now()-start)/1000))}),500)
   })
   mic.onStop(r=>{
    if(!this.micActive){if(this.clip!==r.tempFilePath)erase(r.tempFilePath);return}
    this.micActive=false;clearInterval(this.clock);clearTimeout(this.watch)
    if(this.skipRecording||this.data.page!==(this.quick?'首页':'记一笔')||this.hidden){erase(r.tempFilePath);return}
    this.held=false
    this.setData({voiceState:''})
    if(this.quick&&this.data.cancelling){erase(r.tempFilePath);this.resumeMusic();return}
    if(!r.tempFilePath||r.duration<500){erase(r.tempFilePath);this.resumeMusic();toast('录音太短，再试一次吧');return}
    erase(this.clip);this.clip=r.tempFilePath
    this.setData({clipReady:true,seconds:Math.max(1,Math.round(r.duration/1000)),converted:false})
    this.resumeMusic()
    if(this.quick)this.sendAudio()
   })
   mic.onError(()=>this.micFailed())
   if(mic.onInterruptionBegin)mic.onInterruptionBegin(()=>{if(this.micActive){this.haltVoice();this.resumeMusic();toast('录音已中断')}})
 },
 micFailed(){
   clearTimeout(this.watch);clearInterval(this.clock);this.micActive=false;this.held=false
   if(this.skipRecording||this.data.page!==(this.quick?'首页':'记一笔'))return
   this.setData({voiceState:''});this.resumeMusic()
   toast('录音未启动，请检查麦克风权限')
 },
 endRecording(){
   if(!this.micActive)return
   this.setData({voiceState:'stopping'})
   clearTimeout(this.watch)
   this.watch=setTimeout(()=>{this.micFailed();this.skipRecording=true},5000)
   try{this.mic.stop()}catch{this.micFailed()}
 },
 toggleVoice(){
  if(this.data.voiceState==='recording'){this.endRecording();return}
  if(this.data.busy||this.data.voiceState||this.micActive)return
  if(this.clip&&!this.data.converted){
   wx.showModal({title:'重新录一段？',content:'录好后会替换上一段临时录音。',success:r=>{if(r.confirm)this.beginRecording()}})
  }else this.beginRecording()
 },
 beginRecording(){
   if(this.data.page!==(this.quick?'首页':'记一笔')||this.micActive||this.hidden)return
   if(this.prepareMic&&!this.prepareMic()){this.held=false;return}
   this.releaseAudio()
   this.setData({typing:false,voiceState:'starting',keyboard:0})
   wx.hideKeyboard()
   this.pauseMusic()
   const epoch=this.micEpoch=(this.micEpoch||0)+1
   this.watch=setTimeout(()=>{
    if(epoch===this.micEpoch&&!this.micActive){this.haltVoice();this.resumeMusic();toast('授权超时，请重新按住')}
   },20000)
   wx.authorize({scope:'scope.record',success:()=>{
    if(epoch!==this.micEpoch||this.hidden||this.data.page!==(this.quick?'首页':'记一笔'))return
    clearTimeout(this.watch);this.skipRecording=false
    try{
     this.bindMic();this.micActive=true
     this.watch=setTimeout(()=>{this.micFailed();this.skipRecording=true;try{this.mic.stop()}catch{}},8000)
     this.mic.start({duration:30000,sampleRate:16000,numberOfChannels:1,format:'mp3',encodeBitRate:48000})
    }catch{this.micFailed()}
   },fail:()=>{
    if(epoch!==this.micEpoch)return
    clearTimeout(this.watch);this.held=false;this.setData({voiceState:''});this.resumeMusic()
    wx.showModal({title:'麦克风暂不可用',content:'请在设置里允许录音，或直接打字。',confirmText:'去设置',cancelText:'打字',success:r=>{
     if(r.confirm)wx.openSetting({})
     else if(this.quick)this.write({currentTarget:{dataset:{}}});else this.setData({typing:true})
    }})
   }})
 },
 listen(){
  if(this.data.listening){this.releaseAudio();this.resumeMusic();return}
  if(!this.clip||this.data.voiceState)return
  this.pauseMusic()
  const a=this.audition=wx.createInnerAudioContext()
  const done=()=>{if(this.audition===a){this.releaseAudio();this.resumeMusic()}}
  a.onEnded(done);a.onError(()=>{done();toast('试听失败，请重新录音')})
  a.src=this.clip;this.setData({listening:true});a.play()
 },
 convert(){
  if(!this.clip||this.data.busy||this.data.converted||this.data.voiceState)return
  this.releaseAudio();this.resumeMusic()
  wx.showModal({title:'把这段录音转成文字？',content:'仅将本段音频发送至 Evolve 的腾讯云服务识别。录音不写入日记或提供给 DeepSeek。你可以先修改文字再保存。',confirmText:'转文字',success:r=>{if(r.confirm)this.sendAudio()}})
 },
 async sendAudio(){
  const file=this.clip
  if(!file||this.data.busy||this.data.page!==(this.quick?'首页':'记一笔'))return
  this.setData({busy:true,converting:true,typing:false,voiceError:''})
  try{
    const {data:audio}=await new Promise((success,fail)=>wx.getFileSystemManager().readFile({filePath:file,encoding:'base64',success,fail}))
    if(!audio)throw 'empty'
    const {code:ticket}=await new Promise((success,fail)=>wx.login({success,fail}))
    if(!ticket)throw Error()
    if(this.clip!==file)return
    if(this.hidden)throw Error()
    const res=await new Promise((success,fail)=>wx.request({url:'__PHONE_ORIGIN__/evolve-voice',method:'POST',data:{audio,ticket},timeout:45000,success,fail}))
    if(this.clip!==file||this.data.page!==(this.quick?'首页':'记一笔'))return
    if(res.statusCode!==200)throw res.statusCode
    const text=(res.data.text||'').trim()
    if(!text)throw 'empty'
    if(text.length>600)throw 'long'
    if(this.quick){
     this.voiceOriginal=res.data.original||''
     this.pendingNote={id:require('./outbox').nextId(),text,day:this.entryDay&&this.noteDay===date()?this.entryDay(text):this.noteDay,kind:this.voiceKind(text),extra:/额外加练|计划外训练/.test(text)}
     this.recheck=false
     this.setData({converting:false})
     await this.saveQuick()
     return
    }
    const draft=[this.data.draft.trim(),text].filter(Boolean).join('\n')
    if(draft.length>600)return toast('文字超过 600 字，请先精简原文')
    this.draft({detail:{value:draft}})
    this.setData({converted:true})
  }catch(e){
    if(!this.quick)toast(message(e))
    else if(this.pendingNote)this.saveProblem(e)
    else this.setData({voiceError:message(e)})
  }
  finally{this.setData({busy:false,converting:false})}
 }
}
