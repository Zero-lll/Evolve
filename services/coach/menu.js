// Validate the only representation allowed outside the journal service.
function validRows(rows){
 return Array.isArray(rows)&&rows.length>0&&rows.length<=7&&
  rows.every(row=>{
   if(!Array.isArray(row)||row.length!==4)return false
   const [i,cap,before,after]=row
   return Number.isInteger(i)&&i>=0&&i<=6&&
    (cap===null||Number.isInteger(cap)&&cap>=0&&cap<=1440)&&
    [before,after].every(x=>Number.isInteger(x)&&x>=0&&x<=180)&&
    (cap===null||after<=cap)
  })&&new Set(rows.map(x=>x[0])).size===rows.length
}
function safeMenu({menu,options,preferred},journal,today){
 if(!menu||!Object.hasOwn(menu,preferred))return false
 return Object.entries(menu).every(([id,item])=>{
  if(!/^C[1-9]\d?$/.test(id)||!Array.isArray(item)||item.length!==2)return false
  const [kind,rows]=item,changes=options?.[id]?.changes
  if(!['SWAP','RESCHEDULE','SHORTEN'].includes(kind)||!validRows(rows)||
     !changes||Object.keys(changes).length!==rows.length)return false
  const original=[],updated=[]
  for(const [offset,,before,after] of rows){
   const day=new Date(Date.parse(today)+offset*86400000).toISOString().slice(0,10)
   const prev=journal.plan[day],next=changes[day]
   if(next===undefined||(prev?.minutes??0)!==before||(next?.minutes??0)!==after)return false
   if(prev)original.push(prev.title)
   if(next)updated.push(next.title)
   if(next&&!Number.isInteger(next.minutes))return false
   if(next&&!rows.some(([i])=>{
    const old=journal.plan[new Date(Date.parse(today)+i*86400000).toISOString().slice(0,10)]
    return old&&old.title===next.title&&old.minutes>=next.minutes
   }))return false
   if(kind==='SHORTEN'&&(!prev||next?.title!==prev.title||after>=before||after<10))return false
  }
  return JSON.stringify(original.sort())===JSON.stringify(updated.sort())
 })
}
function parseChoice(payload){
 const answers=payload?.choices
 if(!Array.isArray(answers)||answers.length!==1)return null
 const s=answers[0]?.message?.content
 // Strict single-key grammar rejects duplicate keys before JSON could discard them.
 if(typeof s!=='string')return null
 return /^\s*\{\s*"choice"\s*:\s*"(C[1-9]\d?|KEEP|TOTAL|RECENT|RANGE)"\s*\}\s*$/.exec(s)?.[1]??null
}
module.exports={safeMenu,validRows,parseChoice}
