const voice=require('./voice.js')
const {date,weekday,weeks,propose}=require('./logic')
const pictures=['lilies','sunset','almond','iris','rhone']
const tracks=['afterglow','tide','spring','meadow','summer-night']
const address='__PHONE_ORIGIN__/evolve-v4'
const toast=title=>wx.showToast({title,icon:'none',duration:2600})
Page({
 ...voice,...require('./privacy'),...require('./outbox').methods,
 data:{voiceState:'',clipReady:false,keyboard:0,seconds:0,typing:false,page:'Evolve',art:'lilies',ready:false,busy:false,enabled:false,playing:false,kinds:['已完成','未完成','随记'],limits:['按历史记录判断','今天没时间','只有 10 分钟','只有 15 分钟','只有 20 分钟','只有 25 分钟','只有 30 分钟'],limit:0},
 onLoad(){
  this.networkListener=r=>{
   if(r.isConnected&&!this.hidden&&!this.data.guest&&this.pendingNote&&this.data.voiceError&&!this.data.busy){this.retryQuick();return}
   if(r.isConnected&&!this.hidden&&!this.data.guest&&this.data.queued&&!this.data.busy&&!this.data.voiceState&&!this.data.voiceError&&this.data.page!=='记一笔')this.retryBox()
  }
  if(wx.onNetworkStatusChange)wx.onNetworkStatusChange(this.networkListener)
  this.setData({top:wx.getMenuButtonBoundingClientRect().bottom+10})
  this.picture()
  wx.removeStorageSync('evolve_personal')
  this.demo()
 },
 demo(){
  this.session=(this.session||0)+1
  this.draftGeneration='';this.voiceGeneration=''
  this.setData({basis:[],diff:[],reason:'',modelAvailable:false})
  this.audioConsent=false;this.authorizing=false;this.setData({agreed:false,pendingDay:'',editing:0,day:''})
  this.box=null;this.queue=[];this.recheck=false;this.editBase=null;this.original='';this.adjustment=null;this.setData({queued:0,unsaved:'',savedNote:null})
  this.dropQuick()
  this.code='';this.token='';this.access=''
  this.rev=0
  const entries=[]
  for(let n=1;n<=4;n++){
   entries.push({id:n*10,day:date(-7*n),kind:1,text:'临时加班，没赶上晚上的训练。'})
   entries.push({id:n*10+1,day:date(1-7*n),kind:0,text:'早上完成深蹲 40 公斤，3 组，每组 8 次。'})
   entries.push({id:n*10+2,day:date(4-7*n),kind:0,text:'上肢训练，哑铃划船 3 组。'})
  }
  entries.unshift({id:1,day:date(-1),kind:2,text:'最近经常加班，更喜欢早上练。'})
  const plan={}
  for(const i of [0,3,7,10])plan[date(i)]={title:i%7?'上肢力量':'下肢力量',minutes:35}
  this.j={entries,plan}
  this.setData({extra:false,proactive:'',owner:false,lines:[],history:[],question:'',answer:'',schedule:'',pending:'',guest:true,ready:true,page:'首页',enabled:false,draft:'',review:'',proposal:null,advice:'',limit:0})
  this.render()
  this.play(Number(wx.getStorageSync('music')||0))
 },
 privateLogin(){
  this.stop()
  this.setData({page:'私人空间',agreed:false,ready:false})
 },
 cancelLogin(){
  if(this.data.busy)return
  this.code='';this.token='';this.access=''
  this.setData({page:'首页',agreed:false,ready:true})
  this.play(Number(wx.getStorageSync('music')||0))
 },
 resetDemo(){
  wx.showModal({title:'重置本次演示？',content:'只清除访客模式下的改动。',success:r=>{if(r.confirm)this.demo()}})
 },
 onShow(){this.hidden=false;if(this.data.page==='记一笔'){this.resumeMusic();return}if(this.data.ready&&!this.data.busy&&!this.data.voiceState)this.refresh()},
 onHide(){this.hidden=true;if(this.quick&&this.data.voiceState)this.haltVoice();if(this.data.page==='记一笔'){this.pauseMusic();this.haltVoice()}else this.stop()},
 onUnload(){if(wx.offNetworkStatusChange)wx.offNetworkStatusChange(this.networkListener);this.hidden=true;this.haltVoice(true);this.stop()},
 picture(){const other=pictures.filter(x=>x!==this.data.art);this.setData({art:other[Math.floor(Math.random()*other.length)]})},
 music(){wx.showActionSheet({itemList:['晚霞','听海','清泉流水','风吹麦浪','夏夜','关闭音乐'],success:r=>{wx.setStorageSync('music',String(r.tapIndex));this.play(r.tapIndex)}})},
 stop(){clearTimeout(this.timer);if(this.audio)this.audio.destroy();this.audio=null;this.setData({playing:false})},
 play(i){this.stop();if(i===5||!this.data.ready)return
  const a=this.audio=wx.createInnerAudioContext()
  this.track=i;a.volume=0.20;a.loop=true;a.src='/media/'+tracks[i]+'.mp3'
  a.onPlay(()=>this.setData({playing:true}))
  a.onError(()=>{if(this.audio===a)this.stop()});a.play()
  this.timer=setTimeout(()=>this.play((i+1)%5),300000)
 },
 access(e){this.access=e.detail.value.trim()},
 link(){
  const session=this.session,box=this.box
  if(!this.access)return toast('请输入原私人访问码')
  wx.showModal({title:'绑定当前微信的 AI 权限？',content:'仅可绑定一个微信。两个空间的日记保持独立，模型共用原体验额度。绑定后仍须主动开启 AI。',success:r=>{
   if(r.confirm&&session===this.session&&box===this.box)this.run(async()=>{
    await this.request('link',{access:this.access})
    this.access=''
    await this.load()
    toast('已解锁，请按需开启')
   })
  }})
 },
 key(e){if(!this.data.busy)this.code=e.detail.value.trim()},
 async run(fn){
  if(this.data.busy)return
  this.setData({busy:true})
  try{await fn()}catch(e){
   if(e===507)return toast('本机存储异常，请先复制文字')
   if(e===413)return toast('日记空间已满，请整理后同步')
   if(e===414)return toast('AI 已绑定其他微信')
   if(e===412)return toast('访问码不匹配')
   if(e===409){try{await this.load();this.setData({proposal:null,advice:''})}catch{toast('刷新失败，请重试');return}}
   if(e===401&&!this.data.guest){this.stop();this.demo()}
   toast(({400:'记录过长或参数有误',401:this.code?'请检查私人访问码':'请重新进行微信登录',409:this.data.queued?'记忆页核对待同步文字，勿重复保存':'云端已更新，请重新核对',403:'AI 未开启或额度用完',502:'模型暂不可用，请稍后再试'})[e]||'连接失败，请稍后重试')
  }finally{this.setData({busy:false})}
 },
 request(action,params={}){
  if(action!=='wechat'&&((!this.code&&!this.token)||(this.data.guest&&(action!=='load'||this.data.ready))))return Promise.reject(403)
  return new Promise((resolve,reject)=>wx.request({url:address,method:'POST',timeout:28000,data:{action,rev:this.rev,code:this.code,token:this.token,...params},
   success:r=>r.statusCode===200&&typeof r.data==='object'?resolve(r.data):reject(action==='link'&&r.statusCode===409?414:action==='link'&&r.statusCode===400?412:r.statusCode),fail:()=>reject(0)}))
 },
 async load(){
  const session=this.session
  const r=await this.request('load')
  if(session!==this.session)throw 401
  if(!Number.isInteger(r.rev)||!r.journal)throw 0
  if(this.rev!==r.rev)this.setData({proposal:null,advice:'',review:'',basis:[],diff:[],pending:'',schedule:'',proactive:'',savedNote:null})
  this.bindBox(r.scope)
  this.rev=r.rev;this.j={plan:{},entries:[],...r.journal}
  this.setData({modelAvailable:r.modelAvailable!==false,owner:r.owner,enabled:r.enabled,ready:true,guest:false,lines:[],history:[],answer:''})
  this.render()
 },
 login(){this.authorizeJournal(()=>this.enterPrivate())},
 enterPrivate(){if(this.data.busy)return;this.token='';if(!this.code)return toast('请输入私人访问码')
  this.run(async()=>{await this.load();this.back();this.play(Number(wx.getStorageSync('music')||0));await this.flush()})},
 wechat(){this.authorizeJournal(()=>this.enterWechat())},
 enterWechat(){
  this.run(async()=>{
   this.code='';this.token='';this.access=''
   const result=await new Promise((resolve,reject)=>wx.login({success:resolve,fail:reject}))
   const r=await this.request('wechat',{ticket:result.code})
   if(!r.token)throw 0
   this.token=r.token
   await this.load()
   this.back()
   this.play(Number(wx.getStorageSync('music')||0))
   await this.flush()
  })
 },
 schedule(e){if(this.data.busy)return;this.setData({schedule:e.detail.value,limit:0,proposal:null,advice:''})},
 question(e){this.setData({question:e.detail.value,answer:''})},
 ask(){const text=this.data.question.trim();if(!text)return toast('请输入问题')
  this.run(async()=>this.setData({answer:(await this.request('ask',{text})).answer}))
 },
 insight(){this.run(async()=>{
  this.setData({proactive:''})
  const r=await this.request('summary')
  this.setData({lines:r.lines,history:r.history,weeks:r.weeks,proactive:r.proactive||''})
 })},
 resetLearning(){
  if(this.data.guest||this.data.busy)return
  const box=this.box,rev=this.rev
  wx.showModal({title:'重新学习训练规律？',content:'从今天起重新统计行为规律，清空调整反馈。日记、明确偏好和原计划保留。',success:r=>{
   if(r.confirm&&this.box===box&&this.rev===rev)this.run(()=>this.save({learnFrom:date(),adjustments:[],undoFeedback:false}))
  }})
 },
 logout(){
  if(this.data.busy)return
  if(!this.data.queued){this.stop();this.demo();return}
  wx.showModal({title:'还有待同步文字',content:'退出后，文字仍在本机，重新登录时会重试。共用设备请先同步，或在隐私与数据中丢弃。',confirmText:'保留退出',cancelText:'返回',success:r=>{
   if(r.confirm&&!this.data.busy){this.stop();this.demo()}
  }})
 },
 refresh(){if(this.data.guest){this.render();if(!this.audio)this.play(Number(wx.getStorageSync('music')||0));return}
  this.run(async()=>{await this.load();if(!this.data.voiceError)await this.flush();if(!this.audio)this.play(Number(wx.getStorageSync('music')||0))})},
 render(){
  const today=date(),calendar=[]
  for(let i=0;i<14;i++){
   const day=date(i),p=this.j.plan[day]
   calendar.push({day,label:day.slice(5)+' 周'+'日一二三四五六'[weekday(day)],name:p?p.title+' · '+p.minutes+' 分钟':'休息日'})
  }
  const sorted=this.j.entries.slice().sort((a,b)=>b.day.localeCompare(a.day)||b.id-a.id)
  const last=sorted.find(e=>e.kind===0),pref=sorted.find(e=>e.kind===2&&!/今天|明天|这次|暂时|临时|这几天/.test(e.text)&&/喜欢|习惯|偏好|倾向/.test(e.text))
  this.setData({recent:last?last.day+' '+last.text.slice(0,70):'',preference:pref?pref.text.slice(0,70):'',today,label:calendar[0].label.replace('-','/'),calendar,todayName:calendar[0].name,count:calendar.filter(d=>this.j.plan[d.day]).length,notes:this.j.entries,weeks:weeks(this.j.entries),reason:propose(this.j,0,false).reason,undo:!!this.j.undo})
 },
 async save(patch,quiet=false){
  const journal={...this.j,...patch}
  if(this.data.guest){this.j=journal;this.rev++;this.render();this.setData({proposal:null,advice:'',review:''});if(!quiet)toast('已更新本次演示');return}
  let r
  const session=this.session,box=this.box
  try{r=await this.request('save',{journal,generation:this.j.generation||''})}
  catch(e){
   if(session!==this.session||box!==this.box)throw 401
   if(![0,503,504].includes(e)||patch.entries)throw e
   const rev=this.rev
   await this.load()
   const canonical=x=>JSON.stringify(x,(k,v)=>v&&typeof v==='object'&&!Array.isArray(v)?Object.keys(v).sort().reduce((a,b)=>{a[b]=v[b];return a},{}):v)
   if(this.rev!==rev+1||canonical(this.j)!==canonical(journal))throw 409
   if(!quiet)toast('已核对云端保存')
   return
  }
  if(session!==this.session||box!==this.box)throw 401
  if(r.rev!==this.rev+1)throw 0
  this.rev=r.rev;this.j=journal;this.render();this.setData({proposal:null,advice:'',review:'',lines:[],history:[],answer:'',pending:'',proactive:''});if(!quiet)toast('已保存到云端')
 },
 go(e){if(this.data.busy||this.micActive||this.data.voiceError||this.data.voiceState)return;this.setData({savedNote:null});this.render()
  const page=e.currentTarget.dataset.to
  const schedule=page==='教练'&&this.data.pendingDay===date()?this.data.pending||'':''
  this.setData({page,basis:[],diff:[],advice:'',proposal:null,limit:0,schedule,answer:'',question:'',pending:''})
  if(!this.data.guest&&['成长','教练'].includes(page))this.insight()
 },
 back(){if(this.data.page==='记一笔'){this.haltVoice(true);wx.hideKeyboard();wx.setNavigationBarColor({frontColor:'#ffffff',backgroundColor:'#ffffff'})}this.setData({page:'首页',draft:'',proposal:null})},
 write(e,voice=false){if(this.data.busy||this.micActive||this.data.voiceError||this.data.voiceState)return;this.quick=false;this.setData({savedNote:null});const item=this.j.entries.find(x=>x.id===e.currentTarget.dataset.id)
  this.draftGeneration=this.j.generation||''
  this.manualDay=false;this.manual=!!item;this.editBase=item;this.editId=item?item.id:require('./outbox').nextId()
  this.original=item?item.text:'';this.initialKind=item?item.kind:2;this.initialDay=item?item.day:date()
  wx.setNavigationBarColor({frontColor:'#000000',backgroundColor:'#ffffff'})
  this.setData({proposal:null,advice:'',basis:[],diff:[],page:'记一笔',keyboard:0,typing:!voice,today:date(),extra:!!item?.extra,editing:item?item.id:0,draft:item?item.text:'',day:item?item.day:date(),kind:item?item.kind:2},()=>{if(voice)this.beginRecording()})},
 extraChange(e){this.setData({extra:e.detail.value})},
 classify(text){
  if(/^(明天|后天|下周)/.test(text.trim()))return 2
  if(/(深蹲|卧推|硬拉|俯卧撑|引体向上|划船).{0,20}[0-9一二两三四五六七八九十]+(个|次)/.test(text)&&!/没|未|计划|准备|目标|打算|想练/.test(text))return 0
  if(/原定.{1,5}组.{0,2}只做了?.{1,4}组/.test(text))return 0
  if(/没练|没去|没做|未完成|没时间|跳过|放弃/.test(text))return 1
  if(/计划|准备|目标|打算|想练/.test(text)&&!/练完|做了|完成了/.test(text))return 2
  return /练完|训练完成|完成了训练|跑了[0-9一二三四五六七八九十]|[0-9一二两三四五六七八九十]+\s*组/.test(text)?0:2
 },
 entryDay(text){
  const relative=text.trim().match(/^(昨天|前天)/)
  if(!relative||/(今天|明天|后天)/.test(text)||this.classify(text)!==0)return date()
  return date(relative[1]==='昨天'?-1:-2)
 },
 draft(e){const draft=e.detail.value;this.setData({draft,day:this.manualDay||this.editBase?this.data.day:this.entryDay(draft),kind:this.manual?this.data.kind:this.classify(draft)})},
 day(e){this.manualDay=true;this.setData({day:e.detail.value})},
 kind(e){this.manual=true;this.setData({kind:Number(e.detail.value)})},
 saveEntry(){
  if(this.data.voiceState||this.data.busy)return
  if(this.clip&&!this.data.converted)return toast('请先转文字或删除本段录音')
  const {draft,day,kind,editing}=this.data,text=draft.trim()
  if(!text)return toast('先写点什么吧')
  if(this.draftGeneration!==(this.j.generation||''))return toast('云端已清空，请复制后重新建一笔')
  this.run(async()=>{
   try{await this.commitEntry({id:this.editId,day,kind,text,extra:kind===0&&!!this.data.extra},this.editBase)}
   catch(e){
    if(![0,503,504].includes(e)||!this.data.queued)throw e
    this.back();toast('文字已暂存本机，联网后在记忆页同步');return
   }
   toast(this.data.guest?'已更新本次演示':'已保存到云端')
   this.back()
   if(!this.data.guest&&day===date()&&kind!==0&&(kind===1||/分钟|没时间|没空|出差|开会|加班|想休息|不想练/.test(text))){
    this.setData({pending:text.slice(0,240),pendingDay:date()})
    toast('记录已保存，可在教练页预览调整')
   }})
 },
 search(e){this.setData({notes:this.j.entries.filter(x=>x.text.includes(e.detail.value.trim()))})},
 remove(e){const box=this.box,session=this.session,id=e.currentTarget.dataset.id,before=this.j.entries.find(x=>x.id===id)
  if(!before)return
  wx.showModal({title:this.data.guest?'删除这条演示记录？':'删除这条云端记录？',success:r=>{if(r.confirm&&box===this.box&&session===this.session)this.run(()=>this.commitEntry(undefined,before))}})},
 repeatWeek(){
  const plan={...this.j.plan}
  let added=0
  for(let i=0;i<7;i++){
   if(plan[date(i)]&&!plan[date(i+7)]){plan[date(i+7)]=plan[date(i)];added++}
  }
  if(!added)return toast('没有可复制到空闲日的安排')
  this.run(()=>this.save({plan,undo:this.j.plan,undoFeedback:false}))
 },
 editPlan(e){
  const day=e.currentTarget.dataset.day,old=this.j.plan[day],rev=this.rev,box=this.box,session=this.session
  wx.showModal({title:day,editable:true,content:old?old.title:'',placeholderText:'如 深蹲40公斤3组8次',success:r=>{
   if(!r.confirm)return
   if(this.rev!==rev||box!==this.box||session!==this.session)return toast('请重新打开最新计划')
   const plan={...this.j.plan},title=(r.content||'').trim()
   if(title)plan[day]={title:title.slice(0,45),minutes:Math.min(180,Number((title.match(/(\d+)分钟/)||[])[1])||old?.minutes||35)};else delete plan[day]
   this.run(()=>this.save({plan,undo:null,undoFeedback:false,adjustments:(this.j.adjustments||[]).filter(a=>!a.targets.includes(day))}))
  }})
 },
 consent(e){
  if(this.data.guest||!this.data.owner)return
  const box=this.box,rev=this.rev,enabled=e.detail.value
  this.setData({enabled:!enabled})
  const submit=()=>box===this.box&&rev===this.rev&&this.run(async()=>{const r=await this.request('consent',{enabled});this.rev=r.rev;this.setData({enabled,proposal:null,advice:''})})
  if(!enabled)return submit()
  wx.showModal({title:'开启个人 AI？',content:'向 CloseAI 转发的 DeepSeek 仅发送脱敏规划菜单或周训练天数。可能产生费用，体验额度最多 1 元。可随时关闭。',success:r=>{if(r.confirm)submit()}})
 },
 limit(e){if(this.data.busy)return;this.setData({limit:Number(e.detail.value),schedule:'',proposal:null,advice:''})},
 suggest(){this.run(async()=>{
  const {limit}=this.data
  if(this.data.queued)return toast('请在记忆页先同步记录')
  this.setData({basis:[],diff:[]})
  if(!this.data.guest){
    const text=this.data.schedule.trim()||(limit===1?'今天没时间':limit>1?'今天只有'+(limit*5)+'分钟':'')
    this.setData({proposal:null,advice:''})
    const r=await this.request('plan',{text})
    this.setData({basis:r.basis||[],reason:r.reason,advice:!r.changes?r.reason:''})
    if(!r.changes){if(r.source)this.setData({advice:r.source+' · '+r.reason});return}
    if(r.today!==date())return toast('请按北京时间刷新计划')
    const plan={...this.j.plan}
    for(const day of Object.keys(r.changes)){
     if(r.changes[day])plan[day]=r.changes[day]
     else delete plan[day]
    }
    this.adjustment={kind:r.kind,targets:Object.keys(r.changes).filter(k=>r.changes[k])}
    const describe=x=>x?x.title+' · '+x.minutes+' 分钟':'休息'
    const diff=Object.keys(r.changes).sort().map(day=>({day,before:describe(this.j.plan[day]),after:describe(plan[day])}))
    this.setData({proposal:plan,diff,advice:r.source+' · '+r.reason});return
  }
  const {move,minutes,reason}=propose(this.j,limit>1?limit*5:0,limit===1)
  this.setData({reason,proposal:null,advice:''})
  if(!move&&!minutes)return toast('没有合适的自动调整方案')
  const choice=move?'P':'T'
  const plan={...this.j.plan},now=date(),p=plan[now]
  let info
  if(choice==='P'&&move){plan[date(move)]=p;delete plan[now];info='把「'+p.title+'」移到 '+date(move)+'，保留 35 分钟。'}
  else if(choice==='T'&&minutes){plan[now]={...p,minutes};info='今天精简为 '+minutes+' 分钟。'}
  else return toast('建议暂时保持原计划')
  const describe=x=>x?x.title+' · '+x.minutes+' 分钟':'休息'
   const diff=(move?[now,date(move)]:[now]).map(day=>({day,before:describe(this.j.plan[day]),after:describe(plan[day])}))
   this.setData({advice:'本地建议 · '+reason+info,proposal:plan,diff})
 })},
 decline(){
  if(this.data.busy)return
  this.adjustment=null
  this.setData({proposal:null,diff:[],basis:[],advice:'已保留原计划。可修改时间限制后再预览。'})
 },
 accept(){
  if(!this.data.proposal||date()!==this.data.today||this.data.queued)return toast('请同步后重新预览')
  const patch={plan:this.data.proposal,undo:this.j.plan,undoFeedback:false}
  if(!this.data.guest&&this.adjustment?.kind){
   patch.adjustments=[...(this.j.adjustments||[]),this.adjustment].slice(-60)
   patch.undoFeedback=true
  }
  this.run(()=>this.save(patch))
 },
 revert(){
  if(!this.j.undo)return
  const patch={plan:this.j.undo,undo:null,undoFeedback:false}
  if(this.j.undoFeedback)patch.adjustments=(this.j.adjustments||[]).slice(0,-1)
  this.run(()=>this.save(patch))
 },
 review(){this.run(async()=>{
  const result=this.data.guest?{choice:'TOTAL',days:this.data.weeks}:await this.request('weekly')
  const {choice:c,days}=result
  this.setData({review:(result.source?result.source+' · ':'训练小结 · ')+({TOTAL:'过去四周共训练 '+days.reduce((a,b)=>a+b,0)+' 天。',RECENT:'上一周训练了 '+days[3]+' 天。',RANGE:'每周训练 '+Math.min(...days)+' 至 '+Math.max(...days)+' 天。',KEEP:'先继续记录，暂不调整。'})[c]})
 })}
})
