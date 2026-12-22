"""Isolate the historical checkout and current working copy. Never switch branches."""
import argparse
from datetime import date
import hashlib
import io
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
BASE='b0c97cf38093082741453c665d0f1ae7397df806'
SOURCES=['apps/wechat','services/coach','services/speech','tests/wechat/fixture.js',
         'tools/wechat/package_coach.py','backend/app/evolve','backend/app/services/agent_intent.py']


def spoken(text):
    """A fixed independent reader of values literally present, including partial records."""
    import extraction
    s=extraction.normalize(text)
    s=re.sub(r'\d+(?:\.\d+)?公斤[,，]?(?:不对|说错了)[,，]?是?(?=\d+(?:\.\d+)?公斤)', '', s)
    s=re.sub(r'原定\d+组[,，]?只做了?(?=\d+组)', '', s)
    def single(pattern, convert=float):
        values=re.findall(pattern,s,re.I)
        return convert(values[0]) if len(values)==1 else None
    return [single('罗马尼亚硬拉|杠铃划船|哑铃划船|深蹲|卧推|硬拉|仰卧起坐|俯卧撑|引体向上|推举|弯举|腿举|臀桥|高位下拉|侧平举|箭步蹲|划船|平板支撑',str),
            single(r'(?<![.\d-])(\d+(?:\.\d+)?)(?:公斤|千克|kg)'),
            single(r'(?<![.\d-])(\d+)组',int),single(r'(?<![.\d-])(\d+)(?:次|下|个)',int)]


def evaluate(work, args):
    sys.path.insert(0,str(work/'.venv/verify41/evolve-v4'))
    from worker import workouts
    validation=args.group in ('Huihui','Kangkang','Yaoyao','aishell')
    source=(HERE/('validation.json' if validation else 'held.json')).read_text('utf8')
    labels=json.loads(source)
    if validation:
        assert hashlib.sha256(source.encode()).hexdigest()=='679083695f195a0712ffa291fd673c2bf7b0c7a59956e80d17bb2f2707ddd67d'
    assert hashlib.sha256((HERE/'held.json').read_text('utf8').encode()).hexdigest()=='08a68e26c57fb1a5142f9b65ace353d9362bb1af0f71454b29fec45a2fc773a8'
    rows=json.loads((work/'observed.json').read_text('utf8'))
    for i,r in enumerate(rows):
        assert r['file']==args.group+str(i)+'.mp3'
        found=workouts(r['text'],date.fromisoformat(r['day'])) if r['kind']==0 else []
        f=found[0] if len(found)==1 else {}
        r['observed']=[f.get(k) for k in ('exercise','weight_kg','sets','reps')]
        if args.group!='dev':
            group,_,*expected=labels[i]
            r.update(group=group,expected=expected,spoken=spoken(r['text']))
            for key in ('observed','spoken'):
                r[key+'_hits']=[a==b for a,b in zip(r[key],expected)]
    assert len(rows)==(len(labels) if args.group!='dev' else 8)
    def stats(a):
        return dict(n=len(a),saved=sum(r['saved'] for r in a),
                    **{key:dict(fields=[sum(r[key+'_hits'][k] for r in a) for k in range(4)],
                                exact=sum(all(r[key+'_hits']) for r in a))
                       for key in ('spoken','observed')})
    results={}
    if args.group!='dev':
        results['all']=stats(rows)
        for g in sorted({r['group'] for r in rows}):
            results[g]=stats([r for r in rows if r['group']==g])
    else:
        print([(r['text'],r['observed']) for r in rows])
    print(results)
    output=dict(baseline=BASE,model=args.model.name,arm=args.arm,results=results,rows=rows)
    with args.out.open('x',encoding='utf8') as dest:
        json.dump(output,dest,ensure_ascii=False,indent=1)


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('arm',choices=['baseline','current'])
    ap.add_argument('group',choices=['dev','held','Huihui','Kangkang','Yaoyao','aishell'])
    for key in ('audio','model','deps','out'):
        ap.add_argument('--'+key,type=lambda s:Path(s).resolve(),required=True)
    args=ap.parse_args()
    if args.out.exists():ap.error('new output path required')
    with tempfile.TemporaryDirectory(prefix='voice44-') as tmp:
        work=Path(tmp)
        if args.arm=='baseline':
            raw=subprocess.check_output(['git','archive','--format=zip',BASE,*SOURCES],cwd=ROOT)
            zipfile.ZipFile(io.BytesIO(raw)).extractall(work)
        else:
            for name in SOURCES:
                dst=work/name
                dst.parent.mkdir(parents=True,exist_ok=True)
                if (ROOT/name).is_dir():
                    shutil.copytree(ROOT/name,dst,ignore=shutil.ignore_patterns('node_modules','.env*','__pycache__'))
                else:shutil.copyfile(ROOT/name,dst)
        shutil.copytree(args.deps,work/'node_modules')
        shutil.copy(HERE/'capture.cjs',work)
        for file in ('tokens.txt','model.int8.onnx'):
            shutil.copy(args.model/file,work/'services/speech'/file)
        if args.arm=='current' and 'sense-voice' in args.model.name:
            (work/'services/speech/engine.json').write_text('{"engine":"senseVoice"}','utf8')
        env={k:v for k,v in os.environ.items() if not k.startswith(('EV_', 'EVOLVE_', 'PHONE_', 'DB_', 'MODEL_'))}
        env.update(TZ='Asia/Shanghai',PYTHONUTF8='1')
        subprocess.run([sys.executable,'-c',
            "import sys; sys.path.insert(0,'tools/wechat'); import package_coach as p; p.modules()"],
            cwd=work,check=True,env=env)
        package=work/'.venv/verify41/evolve-v4'
        shutil.copytree(work/'services/coach',package)
        for file in (work/'.venv/ev4').glob('*.py'):
            shutil.copy(file,package)
        subprocess.run(['node','capture.cjs',str(args.audio),args.group],cwd=work,env=env,check=True,timeout=300)
        evaluate(work,args)


if __name__=='__main__':
    main()
