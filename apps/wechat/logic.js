function date(offset=0){
 const d=new Date()
 d.setDate(d.getDate()+offset)
 return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-')
}
const weekday=s=>new Date(s.replace(/-/g,'/')+' 12:00:00').getDay()
function weeks(entries){
 const monday=(weekday(date())+6)%7
 return [4,3,2,1].map(n=>{
  const start=date(-monday-7*n),end=date(-monday-7*n+7)
  return new Set(entries.filter(e=>e.kind===0&&e.day>=start&&e.day<end).map(e=>e.day)).size
 })
}
function propose(journal,minutes,blocked){
 const entries=journal.entries
 const plan=journal.plan||{}
 const today=date()
 if(!plan[today]) return {reason:'今天还没有安排。可以先在「总计划」里选一个训练日。'}
 if(entries.some(e=>e.day===today&&e.kind===0)) return {reason:'今天已有完成记录，保留原安排。'}
 if(entries.some(e=>e.day===today&&/疼|痛|受伤|头晕|不舒服|身体不适/.test(e.text)))return {reason:'今天记录了不适，暂不调整。'}
 const done=new Set(entries.filter(e=>e.kind===0&&!e.extra).map(e=>e.day))
 const missed=entries.filter(e=>!done.has(e.day)&&e.day<today&&e.day>=date(-28)&&e.kind===1)
 const count=new Set(missed.filter(e=>weekday(e.day)===weekday(today)).map(e=>e.day)).size
 const skip=entries.some(e=>e.day===today&&e.kind===1)
 if(!blocked&&!skip&&!minutes&&count<3) return {reason:'目前没有明显冲突。若今天时间有变，选一下可用时长。'}
 if(plan[today].minutes!==35) return {reason:'今天已经精简过了，可以在计划里手动调整。'}
 let move=0
 for(let i=1;i<=6;i++){
  const day=date(i)
  const avoid=new Set(missed.filter(e=>weekday(e.day)===weekday(day)).map(e=>e.day)).size
  if(!plan[day]&&avoid<3){move=i;break}
 }
 const reason=count>=3?'过去四周，周'+'日一二三四五六'[weekday(today)]+'有 '+count+' 次没练成。':skip?'今天有未完成记录。':'根据你今天的空闲时间。'
 return {reason,move,minutes:blocked||skip||minutes<10||minutes>=plan[today].minutes?0:minutes}
}
module.exports={date,weekday,weeks,propose}
