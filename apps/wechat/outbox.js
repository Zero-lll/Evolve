// Only confirmed text mutations are cached. No token, audio or guest journal.
const same=(a,b)=>a===b||!!a&&!!b&&['id','day','kind','text','extra'].every(k=>a[k]===b[k])
const nextId=()=>Date.now()*1000+Math.floor(Math.random()*1000)
const opId=()=>String(nextId())+'-'+Math.random().toString(36).slice(2)
function reconcile(j,op){
 if((j.generation||'')!==(op.generation||''))throw 409
 const current=j.entries.find(x=>x.id===op.id)
 if((j.acks||[]).includes(op.key)||same(current,op.after))return null
 if(!same(current,op.before))throw 409
 const entries=j.entries.filter(x=>x.id!==op.id)
 if(op.after)entries.unshift(op.after)
 return {entries,acks:[...(j.acks||[]),op.key].slice(-512)}
}
const methods={
 bindBox(scope){
  if(!scope||!/^[a-f0-9]{32}$/.test(scope))throw 401
  if(this.box&&this.box!=='evolve.pending.'+scope)throw 401
  const box='evolve.pending.'+scope
  let queue
  try{queue=wx.getStorageSync(box)??[]}catch{throw 507}
  if(queue==='')queue=[]
  if(!Array.isArray(queue)||new Set(queue.map(x=>x?.key)).size!==queue.length||!queue.every(op=>
   op&&Number.isSafeInteger(op.id)&&/^\d{10,16}-[a-z0-9]{1,20}$/.test(op.key)&&
   (op.before||op.after)&&[op.before,op.after].every(v=>!v||v.id===op.id&&typeof v.text==='string')&&
   (op.base===undefined||Number.isSafeInteger(op.base))&&typeof op.generation==='string'
  ))throw 507
  this.box=box
  this.queue=queue
  this.setData({queued:queue.length})
 },
 storeQueue(queue){
  try{
   if(queue.length)wx.setStorageSync(this.box,queue)
   else wx.removeStorageSync(this.box)
  }catch{throw 507}
  this.queue=queue
  this.setData({queued:queue.length})
 },
 async commitEntry(after,before){
  const id=(after||before).id
  if(this.data.guest){
   const entries=this.j.entries.filter(x=>x.id!==id)
   if(after)entries.unshift(after)
   await this.save({entries},true)
   return
  }
  if(!this.box)throw 401
  let op=this.queue.find(x=>x.id===id)
  if(op&&!same(after,op.after))throw 409
  if(!op&&same(this.j.entries.find(x=>x.id===id),after))return
  if(!op){
   op={key:opId(),id,before,after,base:this.rev,generation:this.j.generation||''}
   this.storeQueue([...this.queue,op])
  }
  await this.deliver(op)
 },
 async deliver(op){
  const box=this.box
  for(let i=0;i<2;i++){
   if(!box||box!==this.box)throw 401
   const patch=reconcile(this.j,op)
   if(patch&&(this.rev<op.base||this.rev-op.base>512))throw 409
   try{
    if(patch)await this.save(patch,true)
    if(this.box!==box)throw 401
    this.storeQueue(this.queue.filter(x=>x.key!==op.key))
    return
   }catch(e){
    if(i||![0,409].includes(e))throw e
    await this.load()
   }
  }
 },
 async flush(){
  let conflict=false
  for(const op of this.queue.slice()){
   try{await this.deliver(op)}catch(e){if(e!==409)throw e;conflict=true}
  }
  if(conflict)throw 409
 },
 retryBox(){this.run(async()=>{await this.load();await this.flush()})},
 copyPending(){
  const op=this.queue[0]
  if(op&&!this.data.busy)wx.setClipboardData({data:(op.after||op.before).text})
 },
 inspectBox(){
  const op=this.queue[0]
  if(!op||this.data.busy)return
  wx.showModal({title:op.after?'待同步的文字':'待同步的删除',content:(op.after||op.before).text+'\n\n'+(op.generation!==(this.j.generation||'')?'云端已清空，旧记录不能同步。':'请对照云端记录，有冲突时先复制本机文字，再放弃并重新编辑。')+'\n放弃只移除本机这次待同步操作，不会撤销云端已保存的内容。',confirmText:'保留',cancelText:'放弃',success:r=>{
   if(r.cancel&&this.box&&this.queue[0]===op&&!this.data.busy){
    try{this.storeQueue(this.queue.slice(1))}catch{wx.showToast({icon:'none',title:'移除失败，请检查本机空间'})}
   }
  }})
 }
}
module.exports={methods,reconcile,nextId}