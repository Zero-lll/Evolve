import ast

import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[2]
app = root / 'backend/app'
stage = root / '.venv/ev4'
stage.mkdir(parents=True,exist_ok=True)
def selected(source,names):
    mod=ast.parse((app/source).read_text('utf8'))
    return '\n'.join(ast.unparse(n) for n in mod.body if isinstance(n,ast.FunctionDef) and n.name in names or isinstance(n,(ast.Assign,ast.AnnAssign)) and any(isinstance(t,ast.Name) and t.id in names for t in getattr(n,'targets',[getattr(n,'target',None)])))
def modules():
    intent=selected('services/agent_intent.py',{'_HIGH_RISK_KEYWORDS','contains_health_red_flag'})
    extract=(app/'evolve/extraction.py').read_text('utf8').replace('from app.services.agent_intent import contains_health_red_flag',intent)
    availability=(app/'evolve/availability.py').read_text('utf8').replace('from app.evolve.extraction import _number','from extraction import _number')
    for name,src in {'extraction':extract,'availability':availability,
       'completion':(app/'evolve/completion.py').read_text('utf8'),
       'policies':'from statistics import mean\n'+selected('evolve/patterns.py',{'frequency','summary'})+'\nfrom collections import Counter\nfrom datetime import timedelta\n'+selected('evolve/learning.py',{'estimate'})+'\n'+selected('evolve/ranking.py',{'priority','rank'})}.items():
        (stage/(name+'.py')).write_text(src,'utf8')
def bundle():
    modules()
    with zipfile.ZipFile(stage/'bundle.zip','w',zipfile.ZIP_DEFLATED) as z:
        deps=root/'.venv/py4/node_modules'
        if not (deps/'pyodide/pyodide.asm.wasm').exists():
            raise RuntimeError('Install locked Pyodide package under .venv/py4 first')
        for p in deps.rglob('*'):
            if p.is_file() and p.suffix not in ('.map','.html','.ts','.md'):
                z.write(p,p.relative_to(deps.parent).as_posix())
        for name in ('extraction.py','completion.py','policies.py','availability.py'):
            z.write(stage/name,name)
        for p in (root/'services/coach').glob('*'):
            if p.suffix in ('.py','.js'):z.write(p,p.name)
if __name__=='__main__':bundle()
