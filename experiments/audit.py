"""Read the tracked baseline, inventory schema/tests/imports, preserve digests."""
import ast,hashlib,json,subprocess,sys,collections,importlib.metadata as meta
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
ref="8f755c8"
def git(*args):
    return subprocess.check_output(["git",*args],cwd=ROOT)
log=git("log","--format=%h %s",ref)
paths=git("ls-tree","-r","--name-only",ref).decode().splitlines()
counts=collections.Counter()
files=[]
procs=subprocess.Popen(['git','cat-file','--batch'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,cwd=ROOT)
for file in paths:
    procs.stdin.write(f"{ref}:{file}\n".encode())
    procs.stdin.flush()
    size=int(procs.stdout.readline().split()[-1])
    data=procs.stdout.read(size)
    procs.stdout.read(1)
    counts[file.split('/')[0] if '/' in file else '.']+=1
    d=dict(path=file,bytes=len(data),hash=hashlib.sha256(data).hexdigest())
    if file.endswith('.py'):
        tree=ast.parse(data)
        d.update(functions=sum(isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) for n in ast.walk(tree)),tests=sum((getattr(n,'name','') or '').startswith('test_') for n in ast.walk(tree)))
        if file.startswith('backend/app/models/'):
            d['classes']=[n.name for n in tree.body if isinstance(n,ast.ClassDef)]
    if file.endswith(('.py','.md','.ts','.tsx','.js','.mjs','.sql')):
        d['lines']=len(data.splitlines())
    files.append(d)
procs.stdin.close()
assert procs.wait()==0
out=dict(history_sha256=hashlib.sha256(log).hexdigest(),commits=len(log.splitlines()),counts=counts,files=files)
print(counts,len(files),sum(x.get('lines',0) for x in files),out['commits'])
(Path(__file__).parent/'results'/'inventory.json').write_text(json.dumps(out,ensure_ascii=False,indent=1)+'\n','utf8')
