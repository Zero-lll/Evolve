"""Collect public version and license metadata. No credentials or user text."""
import concurrent.futures, json, time, urllib.request, re, hashlib
from pathlib import Path

SOURCES = {
    "mem0ai/mem0":("mem0ai","mem0/memory/main.py"),
    "getzep/graphiti":("graphiti-core","graphiti_core/graphiti.py"),
    "letta-ai/letta":("letta","letta/schemas/memory.py"),
    "langchain-ai/langgraph":("langgraph","libs/checkpoint/langgraph/store/memory/__init__.py"),
    "facebookresearch/faiss":("faiss-cpu","faiss/IndexFlat.h"),
    "pgvector/pgvector":("pgvector","src/vector.c"),
}
def read(url):
    for i in range(3):
        try:
            with urllib.request.urlopen(url,timeout=15) as r:return r.read()
        except OSError:time.sleep(i)
    return b''
def describe(repo):
    package,path=SOURCES[repo]
    meta=json.loads(read('https://pypi.org/pypi/'+package+'/json') or '{}').get('info',{})
    info={"python_distribution":package, "distribution_version":meta.get('version')}
    for field, name in [('source',path),('license','LICENSE')]:
        url=f"https://raw.githubusercontent.com/{repo}/HEAD/{name}"
        data=read(url)
        if not data and field=='license':
            url+='.md'
            data=read(url)
        if data:
            info[field]=url
            info[field+'_sha256']=hashlib.sha256(data).hexdigest()
            doc=data.decode('utf8','replace')
            if field=='license':info['license_header']=' '.join(doc.split())[:85]
            else:info['symbols']=re.findall(r'^(?:async )?(?:class|def) (\w+)',doc,re.M)[:14]
    return info
if __name__=='__main__':
    with concurrent.futures.ThreadPoolExecutor(5) as p:output=dict(zip(SOURCES,p.map(describe,SOURCES)))
    target=Path(__file__).parent/'results'
    target.mkdir(exist_ok=True)
    (target/'sources.json').write_text(json.dumps(output,indent=2,ensure_ascii=False)+'\n','utf8')
    for name,info in output.items():print(name,info.get('distribution_version'),info.get('license_header'),info.get('symbols',[])[:4])