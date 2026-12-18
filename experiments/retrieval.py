"""Compare local retrieval on a fixed corpus. Only scoring sees answers and evidence."""
import os,sys,json,time,collections,sqlite3,re,statistics,asyncio
from datetime import date,timedelta
from pathlib import Path
import numpy as np
from langgraph.store.memory import InMemoryStore
from generate import pairs,END
from extract_eval import EX
from app.evolve.extraction import extract, WHEN,day_of
from app.evolve.inference import _encode
OUT=Path(__file__).parent/'results'
MODELS=Path('.venv/models')
routes=dict(goal="目标",preference="喜欢|偏好",routine="习惯|热身",workout="卧推|深蹲|硬拉",meal_note="吃了|吃的|晚餐",sleep="睡",effort="累|轻松",weight="体重",feedback="反馈",state="限制")
def topics(question):return {k for k,v in routes.items() if re.search(v,question)} or set(routes)
def inputs(case):
    all_rows={}
    current={}
    for e in case["events"]:
        day=date.fromisoformat(e["at"])
        if e["text"].startswith('撤销'):
            all_rows.pop(e['ref'],None)
            continue
        v,errors=extract(e["text"],day,EX)
        if errors or len(v)!=1:continue
        item=v[0]
        topic=item["topic"]
        slot=item.get("slot") or e["id"]
        if slot in current and current[slot] in all_rows:
            prior=all_rows[current[slot]]
            if prior["text"]==e["text"] and topic in ('goal','preference','routine'):continue
            prior['active']=False
        current[slot]=e['id']
        all_rows[e["id"]]=dict(id=e["id"],topic=topic,text=e["text"],date=item["date"],age=(END-day).days,active=True,ttl=item.get("ttl_days"),importance=1 if topic in ('goal','routine','preference') else .45,confidence=1)
    return list(all_rows.values())

def embeddings(strings,model):
    if model=="multi":
        import onnxruntime as ort
        from tokenizers import Tokenizer
        tok=Tokenizer.from_file(str(MODELS/'multi.json'))
        options=ort.SessionOptions()
        options.intra_op_num_threads=2
        session=ort.InferenceSession(str(MODELS/'multi.onnx'),options,providers=['CPUExecutionProvider'])
        def enc(s):
            ids=np.array([tok.encode(s).ids],dtype=np.int64)
            args={'input_ids':ids,'attention_mask':np.ones_like(ids),'token_type_ids':np.zeros_like(ids)}
            v=session.run(None,{k.name:args[k.name] for k in session.get_inputs()})[0][0].mean(axis=0)
            return v/np.linalg.norm(v)
    else:
        def enc(s):return np.float32(_encode(str(MODELS),s))
    return {s:enc(s) for s in strings}

def active(row,question):
    marker=re.search(WHEN,question)
    if marker and row['date']!=str(day_of(marker[0],END)):return False
    if not row['active']:return False
    return bool(marker or not row['ttl'] or row['age']<row['ttl'])

def rank(rows,q,vectors,method):
    allowed=topics(q)
    def score(r):
        relevant=r['topic'] in allowed
        common=len(set(r['text']) & set(q))/len(set(q))
        if method=='keyword':return common
        name='multi' if method=='multi' else 'bge'
        v=vectors[name]
        sim=float(np.dot(v[r['text']],v[q]))
        if method in ('vector','multi','framework','M2'):return sim
        boost=2*relevant if method!='no-route' else 0
        exact=any(x in q and x in r["text"] for x in ['卧推','深蹲','硬拉','地点','时间'])
        if method in ['M3','hybrid']:return boost+sim
        timebonus=0 if method=='no-decay' else .6/(1+r['age']/5)
        return boost+.5*sim+timebonus+.2*r['importance']+.15*r['confidence']+(.7*exact+.25*common if method=='rerank' else 0)
    if method in ['M0']:return []
    if method=='M1':return rows[-3:][::-1]
    seq=rows if method in ('keyword','vector','multi','M2','M3','hybrid') else [x for x in rows if active(x,q)]
    if method=='threshold':seq=[x for x in seq if np.dot(vectors['bge'][q],vectors['bge'][x['text']])>=.55]
    ranked=sorted(seq,key=score,reverse=True)
    if method=='quota':
        chosen=[]
        for x in ranked:
            if sum(y['topic']==x['topic'] for y in chosen)<2:chosen.append(x)
        ranked=chosen
    return ranked[:5]

def analyze(obs):
    summary={}
    for name,group in obs.items():
        def recall(x,k):return len(set(x['pred'][:k])&set(x['gold']))/len(x['gold'])
        summary[name]={f'r@{k}':round(statistics.mean(recall(x,k) for x in group),4) for k in (1,3,5)}
        summary[name].update(n=len(group),p5=statistics.mean(len(set(x['pred'])&set(x['gold']))/5 for x in group),mrr=statistics.mean(next((1/(i+1) for i,p in enumerate(x['pred']) if p in x['gold']),0) for x in group),p50=statistics.median(x['ms'] for x in group),p95=sorted(x['ms'] for x in group)[int(.95*len(group))])
    return summary

def run(split,include_multi=True):
    data=pairs(split)
    rows=[inputs(x) for x,_ in data]
    strings=sorted({e["text"] for case in rows for e in case}|{q["question"] for _,t in data for q in t['questions']})
    vectors={}
    metadata={}
    for name in (['bge','multi'] if include_multi else ['bge']):
        start=time.perf_counter()
        vectors[name]=embeddings(strings,name)
        metadata[name]=dict(seconds=time.perf_counter()-start,count=len(strings),dimensions=len(vectors[name][strings[0]]))
    def embed(texts):return [vectors['bge'][s].tolist() for s in texts]
    store=InMemoryStore(index={'embed':embed,'dims':512,'fields':['text']})
    db=sqlite3.connect(':memory:')
    db.execute("create table m(owner, id,topic,day,active)")
    db.execute("create index filter on m(owner,topic,day)")
    obs=collections.defaultdict(list)
    for case,(person,truth) in zip(rows,data):
        owner=person['user']
        lookup={x['id']:x for x in case}
        for row in case:
            store.put(('memory',owner),row['id'],row)
            db.execute('insert into m values(?,?,?,?,?)',(owner,row['id'],row['topic'],row['date'],row['active']))
        for q in truth['questions']:
            if not q['evidence'] or q['skill'] in ['pattern','adherence']:continue
            text=q['question']
            for name in ['sql','keyword','vector','multi','hybrid','no-route','no-decay','time','quota','threshold','rerank','langgraph','langgraph_filtered']:
                if name=='multi' and not include_multi:continue
                start=time.perf_counter()
                if name=='sql':
                    ts=sorted(topics(text))
                    preds=[k for k, in db.execute(f"select id from m where owner=? and active=1 and topic in ({','.join('?' for _ in ts)}) order by day desc limit 5",[owner,*ts])]
                elif name.startswith('langgraph'):
                    matches=store.search(('memory',owner),query=text,limit=5 if name=='langgraph' else 20)
                    preds=[x.key for x in matches if name=='langgraph' or active(x.value,text) and x.value['topic'] in topics(text)][:5]
                else:preds=[x['id'] for x in rank(case,text,vectors,name)]
                ms=round(1000*(time.perf_counter()-start),4)
                assert all(k in lookup for k in preds)
                obs[name].append(dict(id=q['id'],pred=preds,gold=q['evidence'],ms=ms))
    db.close()
    stats=analyze(obs)
    (OUT/f'retrieval_{split}.json').write_text(json.dumps(dict(models=metadata,summary=stats,rows=obs),ensure_ascii=False)+'\n','utf8')
    print(metadata,{k:v['r@5'] for k,v in stats.items()})
if __name__=='__main__':run(sys.argv[1])
