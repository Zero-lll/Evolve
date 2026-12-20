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
  this.box='evolve.pending.'+scope
  const queue=wx.getStorageSync(this.box)||[]
  if(!Array.isArray(queue))throw 507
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
  for(let i=0;i<2;i++){
   const patch=reconcile(this.j,op)
   if(patch&&this.rev-op.base>512)throw 409
   try{
    if(patch)await this.save(patch,true)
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
 inspectBox(){
  const op=this.queue[0]
  if(!op||this.data.busy)return
  wx.showModal({title:op.after?'待同步的文字':'待同步的删除',content:(op.after||op.before).text+'\n\n放弃只移除本机这次待同步操作，不会撤销云端已保存的内容。',confirmText:'保留',cancelText:'放弃',success:r=>{
   if(r.cancel&&this.box&&this.queue[0]===op)this.storeQueue(this.queue.slice(1))
  }})
 }
}
module.exports={methods,reconcile,nextId}