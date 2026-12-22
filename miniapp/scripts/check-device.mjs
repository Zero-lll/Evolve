import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join } from 'node:path'
const config = JSON.parse(readFileSync('project.config.json','utf8'))
const root = config.miniprogramRoot
const app = JSON.parse(readFileSync(join(root,'app.json'),'utf8'))
const sizes = { main:0 }
let apiFound=false
const api=process.env.TARO_APP_API_BASE_URL
for(const path of readdirSync(root,{recursive:true})){
  const name=join(root,path)
  const file=statSync(name)
  if(!file.isFile())continue
  const part=app.subPackages.find(x=>path.replaceAll('\\','/').startsWith(x.root+'/'))?.root || 'main'
  sizes[part]=(sizes[part]||0)+file.size
  if(path.endsWith('.js')){
    const js=readFileSync(name,'utf8')
    if(/sk-[a-zA-Z0-9_-]{28,}|-----BEGIN (?:RSA |EC |OPENSSH |ENCRYPTED )?PRIVATE KEY-----/.test(js))throw Error('Unexpected credential pattern')
    if(api && js.includes(api))apiFound=true
  }
}
const total=Object.values(sizes).reduce((a,b)=>a+b,0)
const deviceReady=!!(apiFound && /^https:\/\/[a-z0-9.-]+\/api\/v1$/i.test(api) && /^wx[0-9a-f]{16}$/i.test(config.appid) && config.setting.urlCheck)
console.log({sizes,total,deviceReady})
if(total>30000000||Object.values(sizes).some(n=>n>2000000)||(!deviceReady&&process.argv.includes('--device')))process.exitCode=1
