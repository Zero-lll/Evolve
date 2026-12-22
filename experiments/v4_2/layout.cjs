// Local projection of two WXML sections, never connects to WeChat.
const fs=require('node:fs'),assert=require('node:assert/strict')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright')
const {client,cloud}=require('../../tests/wechat/fixture')
const {date}=require('../../apps/wechat/logic')
const read=ext=>fs.readFileSync('apps/wechat/home.'+ext,'utf8')
const slice=(from,to)=>read('wxml').split(from)[1].split(to)[0]
async function main(){
 const p=client(cloud({plan:{[date()]:{minutes:35,title:'卧推'}},
  entries:[1,2,3].map(i=>({id:i,day:date(-7*i),text:'加班没练',kind:1}))}))
 await p.load();p.suggest()
 while(p.data.busy)await new Promise(res=>setImmediate(res))
 assert.equal(p.data.basis.length,3)
 const decision='<view class="decision">'+slice('<view wx:if="{{advice}}" class="decision">','<button class="minor" wx:if="{{undo}}"')
 const conflict='<view class="item syncIssue">'+slice('<view wx:if="{{queued && !guest}}" class="item syncIssue">','<view class="item" wx:for="{{notes}}"')
 const folder=process.argv[2]||'layout'
 fs.mkdirSync(folder,{recursive:true})
 const browser=await chromium.launch({channel:'msedge'})
 try{
 for(const width of [320,390,960]){
  const page=await browser.newPage({viewport:{width,height:620},offline:true})
  const css=read('wxss').replace(/([.\d]+)rpx/g,(_,n)=>n*width/750+'px').replace('page{','body{')
  for(const [key,html] of Object.entries({decision,conflict,empty:conflict.slice(conflict.indexOf('<view class="hint" wx:if'))})){
   await page.setContent('<style>body{margin:0}view,block,button{display:block}button{border:0}'+css+'</style><div class="sheet">'+html+'</div>')
   const overflow=await page.evaluate(data=>{
    for(const el of document.querySelectorAll('[wx\\:for]')){
     const name=el.getAttribute('wx:for').slice(2,-2)
     for(const item of data[name]){
      const v=el.cloneNode(true)
      v.innerHTML=v.innerHTML.replace(/{{item\.(\w+)}}/g,(_,k)=>item[k])
      el.before(v)
     }
     el.remove()
    }
    const root=document.querySelector('.sheet')
    root.innerHTML=root.innerHTML.replace('{{advice}}',data.advice).replace('{{queued}}','1')
    return [...document.querySelectorAll('div,view,button')].filter(x=>x.scrollWidth>x.clientWidth+1).map(x=>x.className)
   },p.data)
   assert.deepEqual(overflow,[])
   assert.doesNotMatch(await page.innerText('body'),/{{/)
   await page.locator('.sheet').screenshot({path:folder+'/'+key+'-'+width+'.png'})
  }
  await page.close()
 }
 }finally{await browser.close()}
}
main().catch(e=>{console.error(e);process.exitCode=1})
