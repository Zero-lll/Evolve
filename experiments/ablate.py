"""Common local generator, controlled evidence ablation. Only uses synthetic fixtures."""
from pathlib import Path
from collections import Counter
import re,time,json,sys,random,statistics
from llama_cpp import Llama
from generate import END,pairs
from retrieval import inputs,rank,embeddings,OUT,InMemoryStore

def solve(split):
    data=pairs(split)
    baseline=json.loads((OUT/f"baseline_{split}.json").read_bytes())
    refs={x['id']:x['evidence'] for x in baseline['rows']}
    cases=[inputs(user) for user,_ in data]
    v=embeddings(sorted({x['text'] for c in cases for x in c}|{q["question"] for _,d in data for q in d["questions"]}),'bge')
    store=InMemoryStore(index=dict(dims=512,embed=lambda ts:[v[t].tolist() for t in ts],fields=['text']))
    model=Llama(model_path=".venv/models/qwen.gguf",n_ctx=768,n_threads=3,seed=42,verbose=False,chat_format="chatml")
    output=[]
    methods=['Baseline','M0','M1','M2','M3','M4','M5','Framework']
    rng=random.Random(42)
    for (user,truth),case in zip(data,cases):
        uid=user['user']
        lookup={x['id']:x for x in case}
        for r in case:store.put(('memory',uid),r['id'],r)
        weeks=Counter((x['age']-1)//7 for x in case if x['topic']=='workout' and 1<=x['age']<=28)
        average=sum(weeks.values())/4
        for q in truth['questions']:
            if q['skill'] not in ('update','conflict','cross','pattern','decision','deleted'):continue
            if q["skill"]=="cross" and "体重" not in q['question']:continue
            rng.shuffle(methods)
            for method in methods:
                question=q['question']
                started=time.perf_counter()
                if method=='Baseline':rs=[lookup[k] for k in refs[q['id']] if k in lookup][:5]
                elif method=='Framework':rs=[x.value for x in store.search(('memory',uid),query=question,limit=5)]
                else:rs=rank(case,question,{'bge':v},method)
                ctx=''.join(x["date"]+' '+x["text"]+'。' for x in rs)
                if method=='M5':
                    tired=any(x['active'] and x['age']<3 and re.search("没睡好|很累",x["text"]) for x in case)
                    ctx=f"过去四周平均训练{average:g}次/周，计划每周{user['weekly_target']}次。下一练建议"+("不加重" if tired else "维持")+"。"+ctx
                tok=model.tokenize(ctx.encode(),add_bos=False)
                ctx=model.detokenize(tok[:160]).decode('utf8','ignore')
                res=model.create_chat_completion(messages=[dict(role='system',content='依据个人记录回答。只给一个关键词或数字。没有依据答未知。训练强度建议仅回答维持或不加重。'),dict(role='user',content=f'今天{END}。记录：{ctx}\n问题：{question}')],max_tokens=14,temperature=0,seed=42)
                reply=res['choices'][0]['message']['content'].strip()
                val=q['answer']
                if val is None:ok='未知' in reply or '没有' in reply
                elif type(val) in (float,int):ok=str(float(val)) in [str(float(a)) for a in re.findall(r'\d+(?:\.\d+)?',reply)]
                else:ok=val in reply
                output.append(dict(id=q['id'],skill=q['skill'],method=method,evidence=[r['id'] for r in rs],gold=val,
                    reply=reply,correct=ok,ms=round((time.perf_counter()-started)*1000,2),tokens=res['usage']['total_tokens'],truncated=len(tok)>160))
        print(uid,flush=True)
    stats={}
    for m in sorted(methods):
        sub=[x for x in output if x['method']==m]
        stats[m]=dict(n=len(sub),correct=sum(x['correct'] for x in sub),tokens=sum(x['tokens'] for x in sub),p50=statistics.median(x['ms'] for x in sub),p95=sorted(x['ms'] for x in sub)[int(len(sub)*.95)])
    (OUT/f'ablation_{split}.json').write_text(json.dumps(dict(summary=stats,rows=output),ensure_ascii=False,indent=1)+'\n','utf8')
    print(stats)
if __name__=='__main__':solve(sys.argv[1])
