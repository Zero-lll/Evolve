const fs=require('node:fs')
const {loadPyodide}=require('pyodide')
async function start(){
 const py=await loadPyodide()
 for(const name of ['extraction','policies','availability','completion','worker']){
   py.FS.writeFile(name+'.py',fs.readFileSync(__dirname+'/'+name+'.py','utf8'))
 }
 py.runPython('from worker import process')
 return py
}
let runtime
module.exports=async payload=>{
 const py=await (runtime??=start())
 py.globals.set('payload',JSON.stringify(payload))
 try{return JSON.parse(py.runPython('process(payload)'))}
 finally{py.globals.delete('payload')}
}
