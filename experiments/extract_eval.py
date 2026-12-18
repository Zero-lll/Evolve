"""Fixed-field challenge; extraction only, never writes to business tables."""
import argparse, json, time, statistics, os, platform, sys
from pathlib import Path
from types import SimpleNamespace
from generate import END
from app.evolve.extraction import extract

OUT=Path(__file__).parent/'results'
EX=[SimpleNamespace(id=x,name_zh=x) for x in ['卧推','深蹲','硬拉','跑步','俯卧撑']]
CASES=[
("今天卧推60公斤四组，前三组八个，最后一组六个。",dict(卧推=[60,8,8,8,6])),
("昨天练胸忘记记录了，今天补一下。",{}),
("刚才说错了，不是60公斤，是65公斤。",{}),
("今天卧推很累，但是深蹲很轻松。",dict(卧推感受="hard",深蹲感受="easy")),
("今天跟上次一样，不过少做了一组。",{}),
("最近不想增肌了，准备开始减脂。",dict(目标="减脂")),
("以前不喜欢跑步，现在可以接受了。",dict(跑步偏好="接受")),
("昨晚只睡了五小时，但今天精神还可以。",dict(睡眠=5,精神="一般")),
("刚才那条记录帮我撤销。",{}),
("卧推六十公斤做了四组每组八个",dict(卧推=[60,8,8,8,8])),
("我今天没有做卧推60公斤4组8次",{}),
("我打算明天练深蹲80kg三组十次",{}),
("今天体重六十五点五公斤",dict(体重=65.5)),
("昨晚睡了六小时",dict(睡眠=6)),
("卧推55公斤2组各8个，深蹲70公斤3组各6个",dict(卧推=[55,8,8],深蹲=[70,6,6,6])),
("我目前的训练目标是增肌",dict(目标="增肌")),
("今天深蹲80kg四组前三组10次最后一组7次",dict(深蹲=[80,10,10,10,7])),
("体重67公斤，昨晚睡了七个小时",dict(体重=67,睡眠=7)),
("昨天深蹲一点也不累",{}),
("之前喜欢跑步，现在不喜欢跑步了",dict(跑步偏好="不喜欢")),
("卧推3组10次",{}),("同事卧推70公斤3组8次",{}),
("我今天卧推60公斤4组8次，最后一组很累",dict(卧推=[60,8,8,8,8],感受="hard")),
("这周我没练深蹲，80公斤3组8次只是计划",{})]
def rules(text):
    ev,err=extract(text,END,EX)
    if err:return {}
    o={}
    for e in ev:
        t,f,s=e['topic'],e['fields'],e['evidence']
        if t=="workout":o[f['exercise']]=[f['weight_kg']]+(f.get('reps_by_set') or [f['reps']]*f['sets'])
        elif t=='sleep':o['睡眠']=f['hours']
        elif t=='weight':o['体重']=f['weight_kg']
        elif t=='effort':o[f.get("exercise","")+'感受']=f['state']
        elif t=='goal':o['目标']=next((x for x in ['增肌','减脂','耐力','力量'] if x in s),s)
        elif t=='energy':o['精神']=f['state']
        elif t=='preference' and '跑步' in s:o['跑步偏好']=f.get("stance",s)
        else:o[t]=s
    return o
PROMPT="""只提取本人已完成且确定的记录。不要猜测。缺信息、计划、否定、指代不明返回{}。只输出JSON对象，缺省字段省略。动作键为卧推或深蹲，值为[公斤,第一组次数,第二组次数,...]。其余字段：体重(公斤)，睡眠(小时)，精神(一般)，感受、卧推感受、深蹲感受(hard或easy)，目标(增肌或减脂)，跑步偏好(接受或不喜欢)。"""
EXAMPLES=[
    ("深蹲50公斤两组每组九下",'{"深蹲":[50,9,9]}'),
    ("我体重七十公斤",'{"体重":70}'),
    ("卧推45公斤3组前两组各7个最后5个",'{"卧推":[45,7,7,5]}'),
    ("上次硬拉还没练完","{}"),
    ("昨晚睡了八小时",'{"睡眠":8}')]
SCHEMA={"type":"object","properties":{
    **{x:{"type":"array","items":{"type":"number"},"maxItems":31} for x in ("卧推","深蹲")},
    **{x:{"type":"number"} for x in ("睡眠","体重")},
    **{x:{"type":"string","enum":["hard","easy"]} for x in ("感受","卧推感受","深蹲感受")},
    "目标":{"enum":["增肌","减脂","耐力","力量"]},"精神":{"enum":["一般"]},"跑步偏好":{"enum":["接受","不喜欢"]}},"additionalProperties":False}
def valid(out):
    for k,v in out.items():
        if k in ['卧推','深蹲'] and isinstance(v,list) and 2<=len(v)<=31 and all(type(x) in [int,float] and 0<x<=1000 for x in v) and all(type(x) is int for x in v[1:]):continue
        if k in ['体重','睡眠'] and type(v) in [int,float] and (20<=v<=500 if k=='体重' else 0<=v<=24):continue
        if k in ['精神','感受','卧推感受','深蹲感受','目标','跑步偏好'] and v in ["一般","hard","easy","增肌","减脂","接受","不喜欢"]:continue
        return {}
    return out
def atoms(d):
    return {(k,i,json.dumps(n if type(n) not in (float,int) else float(n),ensure_ascii=False)) for k,v in d.items() for i,n in enumerate(v if isinstance(v,list) else [v])}
def run(name,llm):
    rows=[]
    if llm:
        from llama_cpp import Llama
        model=Llama(model_path='.venv/models/qwen.gguf',n_gpu_layers=0,n_ctx=768,n_threads=3,seed=42,verbose=False,chat_format="chatml")
    for i,(text,expected) in enumerate(CASES):
        def predict(mode):
            format_spec={"type":"json_object"}
            examples=[]
            if "--tune" in sys.argv:
                format_spec["schema"]=SCHEMA
                for q,a in EXAMPLES:examples.extend([dict(role="user",content=q),dict(role="assistant",content=a)])
            opts={} if mode=="B" else {"response_format":format_spec}
            started=time.perf_counter()
            res=model.create_chat_completion(messages=[{"role":"system","content":PROMPT},*examples,{"role":"user","content":text}],temperature=0,max_tokens=60,seed=42,**opts)
            raw=res['choices'][0]['message']['content']
            try:
                data=json.loads(raw)
                if not isinstance(data,dict):data={'_invalid':raw}
            except ValueError:data={'_invalid':raw}
            return data,round((time.perf_counter()-started)*1000,3),res['usage']['total_tokens'],raw
        start=time.perf_counter()
        a=rules(text)
        dt=(time.perf_counter()-start)*1000
        runs={'A':(a,dt,0,'')}
        if llm:
            runs['B']=predict('B')
            runs['C']=predict('C')
            c,lat,n,raw=runs['C']
            st=time.perf_counter()
            checked=valid(c)
            runs['E']=(checked,lat+(time.perf_counter()-st)*1000,n,raw)
            runs['D']=(a,dt,0,'') if a else (checked,dt+lat,n,raw)
        for m,(out,lat,n,raw) in runs.items():
            x,y=atoms(out),atoms(expected)
            rows.append(dict(i=i,text=text,gold=expected,method=m,output=out,raw=raw,tp=len(x&y),fp=len(x-y),fn=len(y-x),success=x==y,ms=round(lat,4),tokens=n))
        print(i,flush=True)
    summary={}
    for key in runs:
        sub=[r for r in rows if r['method']==key]
        tp,fp,fn=[sum(r[x] for r in sub) for x in ('tp','fp','fn')]
        ms=sorted(r['ms'] for r in sub)
        summary[key]=dict(tp=tp,fp=fp,fn=fn,p=tp/max(tp+fp,1),r=tp/max(tp+fn,1),f1=2*tp/max(2*tp+fp+fn,1),complex_first9=sum(r['success'] for r in sub[:9]),exact=sum(r['success'] for r in sub),p50=statistics.median(ms),p95=ms[int(len(ms)*.95)],tokens=sum(r['tokens'] for r in sub))
    (OUT/f'{name}.json').write_text(json.dumps(dict(summary=summary,rows=rows),ensure_ascii=False,indent=2)+'\n','utf8')
    print(summary)
if __name__=='__main__':
    run(sys.argv[1],'--llm' in sys.argv)
