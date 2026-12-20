const test=require('node:test')
const assert=require('node:assert/strict')
const privacy=require('../../apps/wechat/privacy')
const {reconcile}=require('../../apps/wechat/outbox')
const voice=require('../../apps/wechat/voice')

function page(){
 const log=[]
 global.wx={
  showModal:o=>o.success({confirm:true}),
  requirePrivacyAuthorize:o=>{log.push('privacy');o.success()},
  authorize:o=>{log.push(o.scope);o.success()},
  showToast(){},hideKeyboard(){},
  getRecorderManager:()=>({onStart(){},onStop(){},onError(){},start(){log.push('record')},stop(){}})
 }
 return {p:{...voice,...privacy,data:{page:'首页'},setData(d){Object.assign(this.data,d)}},log}
}
const touch={touches:[{clientY:50}]}
test('first permission never records a released gesture, next hold starts',()=>{
 const {p,log}=page()
 p.holdStart(touch)
 p.holdEnd()
 assert.deepEqual(log,['privacy','scope.record'])
 p.holdStart(touch)
 assert.equal(log.at(-1),'record')
 clearTimeout(p.watch)
})
test('refusing local or platform privacy never starts recording',()=>{
 const {p,log}=page()
 wx.showModal=o=>o.success({cancel:true})
 p.holdStart(touch)
 wx.showModal=o=>o.success({confirm:true})
 wx.requirePrivacyAuthorize=o=>o.fail()
 p.holdStart(touch)
 assert.deepEqual(log,[])
 assert(!p.held&&!p.askingMic&&!p.audioConsent)
})
test('journal login needs explicit agreement and current login page',()=>{
 const {p}=page()
 p.data.page='私人空间'
 let calls=0,grant
 const login=()=>p.authorizeJournal(()=>calls++)
 login()
 p.privateConsent({detail:{value:['journal']}})
 wx.requirePrivacyAuthorize=o=>{grant=o.success}
 login()
 p.data.page='首页'
 grant()
 assert.equal(calls,0)
 p.data.page='私人空间'
 login();grant()
 assert.equal(calls,1)
})
test('old offline edits cannot reappear after diary reset',()=>{
 const j={generation:'new',entries:[]}
 for(const generation of [undefined,'old']){
  assert.throws(()=>reconcile(j,{generation,id:5,after:{id:5}}),e=>e===409)
 }
 assert.equal(reconcile(j,{generation:'new',id:5,after:{id:5}}).entries.length,1)
})
test('dismissal and another account cannot clear diary',()=>{
 const {p}=page()
 p.box='first';p.rev=2;p.queue=[]
 p.run=()=>assert.fail()
 wx.showModal=o=>o.success({confirm:true,content:'清空'})
 p.eraseDiary()
 wx.showModal=o=>{p.box='other';o.success({confirm:true,content:'清空日记'})}
 p.eraseDiary()
})