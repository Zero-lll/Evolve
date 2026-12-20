const tip=title=>wx.showToast({title,icon:'none',duration:2800})
function privacy(next,denied){
 if(typeof wx.requirePrivacyAuthorize!=='function'){
  denied();tip('请更新微信后再使用此功能')
  return
 }
 wx.requirePrivacyAuthorize({success:next,fail:denied})
}
module.exports={
 openPolicy(){
  if(!wx.openPrivacyContract)return tip('请更新微信后查看隐私指引')
  wx.openPrivacyContract({fail:()=>tip('暂时无法打开指引，请稍后再试')})
 },
 // Never resume recording automatically after an authorization sheet.
 prepareMic(){
  if(this.askingMic)return false
  if(this.audioConsent)return true
  this.askingMic=true
  const finish=()=>{this.askingMic=false}
  const denied=()=>{finish();tip('未启用语音，仍可打字记录')}
  wx.showModal({title:'使用语音记一笔？',
   content:'需使用麦克风。首页松手后，音频和微信临时登录凭证会发到 Evolve 的腾讯云服务，验证后转成文字并自动保存。上滑取消不会上传。录音不写入日记，不交给大模型。可在「记忆 → 隐私与数据」查看详情。',
   confirmText:'同意使用',cancelText:'暂不用',
   success:r=>{
    if(!r.confirm||this.hidden)return finish()
    privacy(()=>{
     if(this.hidden)return finish()
     wx.authorize({scope:'scope.record',success:()=>{
      finish();this.audioConsent=true
      tip(this.quick?'已允许，请重新按住说话':'已允许，请再点一次录音')
     },fail:()=>{
      finish()
      wx.showModal({title:'未获得麦克风权限',content:'可继续打字，或到设置中允许录音。',confirmText:'去设置',success:x=>{if(x.confirm)wx.openSetting({})}})
     }})
    },denied)
   },fail:finish})
  return false
 },
 micSettings(){
  this.audioConsent=false
  wx.openSetting({fail:()=>tip('请在微信设置中管理麦克风权限')})
 },
 privateConsent(e){this.setData({agreed:e.detail.value.includes('journal')})},
 authorizeJournal(callback){
  if(!this.data.agreed)return tip('请先阅读并同意私人日记的数据处理说明')
  if(this.authorizing||this.data.busy)return
  this.authorizing=true
  privacy(()=>{
   this.authorizing=false
   if(!this.hidden&&this.data.agreed&&this.data.page==='私人空间')callback()
  },()=>{this.authorizing=false;tip('未授权，仍可使用访客模式')})
 },
 clearQueue(){
  if(!this.box||!this.queue.length||this.data.busy)return
  const box=this.box,queue=this.queue
  wx.showModal({title:'丢弃本机待同步操作？',content:'当前账号尚未上传的文字和修改会丢失，已在云端生效的操作不会撤销。',confirmText:'丢弃',success:r=>{
   if(r.confirm&&this.box===box&&this.queue===queue&&!this.data.busy){
    try{this.storeQueue([]);tip('已清理本机待同步操作')}catch{tip('清理失败，请重试')}
   }
  }})
 },
 eraseDiary(){
  if(this.data.guest||this.data.busy||!this.box)return
  if(this.queue.length)return tip('请先同步或丢弃待同步操作')
  const box=this.box,rev=this.rev
  wx.showModal({title:'清空当前云端日记？',editable:true,placeholderText:'输入 清空日记 确认',
   content:'永久清空当前空间日记、计划与学习反馈，关闭个人 AI。不会注销账号或解除绑定。其他设备的本机缓存需单独清理。',
   confirmText:'清空',success:r=>{
    if(!r.confirm)return
    if(r.content!=='清空日记')return tip('确认文字不匹配，未清空')
    if(this.box!==box||this.rev!==rev||this.queue.length||this.data.busy)return tip('日记有变化，请重新确认')
    this.run(async()=>{
     let result
     try{result=await this.request('eraseDiary',{confirm:true})}
     catch(e){if(e===409||e===401)throw e;this.stop();this.demo();return tip('未收到清空回执，请重新登录核对')}
     this.stop();this.demo()
     tip(result.cleared?'已清空当前日记':'请重新登录核对')
    })
   }})
 }
}