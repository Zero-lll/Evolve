"""V4 adapter for the existing V3.6 pure memory and planning modules."""
import json
import re
from datetime import date, timedelta, datetime, time
from types import SimpleNamespace
from collections import defaultdict
from itertools import permutations
import availability
import extraction
import completion
import policies

CATALOG = [SimpleNamespace(id=s, name_zh=s) for s in
           "深蹲 卧推 硬拉 俯卧撑 引体向上 仰卧起坐 划船 哑铃划船 杠铃划船 推举 弯举 腿举 平板支撑 臀桥 高位下拉 罗马尼亚硬拉 侧平举 箭步蹲".split()]


def workouts(text, day):
    if not re.search('组|次|×|[xX*]', text):
        return []
    events, _ = extraction.extract(text, day, CATALOG, default_day=day)
    return [e['fields'] for e in events if e['topic']=='workout' and e['date']==day.isoformat()]


def analyze(j, today):
    entries = sorted(j.get('entries', []),key=lambda r:(r['day'], r['id']),reverse=True)
    plan = j.get('plan',{})
    actual = defaultdict(dict)
    done, missed, memories, trends = set(), set(), {}, []
    for r in entries:
        d = date.fromisoformat(r['day'])
        if d>today: continue
        if r['kind']==0:
            done.add(d)
            if r['day'] in plan and today-d<=timedelta(days=56):
                sets = defaultdict(list)
                for f in workouts(r['text'],d):
                    sets[f['exercise']].extend([(f['reps'],f['weight_kg'])]*f['sets'])
                actual[r['day']][r['id']]=sets
        elif r['kind']==1:
            missed.add(d)
        elif len(memories)<6 and re.search('喜欢|习惯|目标|改成|不再|偏好|倾向|减脂|增肌',r['text']):
            claims,_=extraction.extract(r['text'],d,CATALOG)
            for e in reversed(claims):
                if e['slot'] and e['kind']=='semantic':
                    memories.setdefault(e['slot'],r['day']+' · '+e['evidence'][:90])
    missed-=done
    for key in sorted(actual,reverse=True):
        goals=[dict(id=f['exercise'],sets=f['sets'],reps=f['reps'],weight=f['weight_kg'])
               for f in workouts(plan[key]['title'],date.fromisoformat(key))]
        if goals:
            result=completion.evaluate({key:goals},actual)
            trends.append(dict(day=key,**result))
    monday=today-timedelta(days=today.weekday())
    weeks=[sum((i-1)*7<(monday-d).days<=i*7 for d in done) for i in [4,3,2,1]]
    samples=[(datetime.combine(d,time.min),str(d),d.weekday()) for d in missed]
    learned=policies.estimate(samples,datetime.combine(today,time.min))
    avoid={n for n in range(7) if sum(d.weekday()==n and 0<(today-d).days<=28 for d in missed)>=3}
    if learned:avoid.add(learned['choice'])
    partial=sum(r['status']=='partial' for r in trends[:4])
    lines=list(memories.values())[:3]
    if avoid:lines.append('过去四周，周'+'、周'.join('一二三四五六日'[n] for n in sorted(avoid))+'多次未完成，调期时会避开。')
    if trends:
        lines.append('上次可对照的训练 · '+trends[0]['day']+'，达到重量和次数目标的组数为 '+str(trends[0]['matched'])+'/'+str(trends[0]['planned'])+'。')
    if partial>=3:lines.append('近期多次未达到目标。若你允许精简，优先考虑缩短训练。')
    return dict(lines=lines,weeks=weeks,history=trends[:12],avoid=sorted(avoid),partial=partial),done,missed


def propose(j,today,s,summary,done,missed):
    def stop(msg):return {'reason':msg,'menu':{}}
    if extraction.unsafe(s) or re.search('受伤|疼痛|胸痛|头晕|不要改|不调整|保持原计划',s):
        return stop('保留原计划，不自动调整。')
    plan=j.get('plan',{})
    days=[today+timedelta(days=i) for i in range(7)]
    slots={i:plan[str(d)] for i,d in enumerate(days) if str(d) in plan}
    caps,flags={},set()
    def add(topic,_,data,d):
        offset=(d-today).days
        if not 0<=offset<7:return
        flags.update(k for k in ('uncertain','tentative','fixed_day','preserve') if data.get(k))
        if topic=='available_time':caps[offset]=data['minutes']
        elif data.get('value')=='busy':caps[offset]=0
    availability.parse(extraction.normalize(s),today,add)
    if flags & {'uncertain','tentative'}:return stop('时间还没确定，暂不修改。')
    if not s:
        for i in slots:
            if days[i].weekday() in summary['avoid'] or days[i] in missed:caps[i]=0
    conflicts=[i for i in slots if days[i] not in done and caps.get(i)!=None and caps[i]<slots[i]['minutes']]
    if not conflicts:return stop('未来七天没有可确认的冲突。可说明具体日期和可用时长。')
    free=[i for i,d in enumerate(days) if i not in slots and d not in done and d.weekday() not in summary['avoid']]
    menu,options={},{}
    def offer(kind,targets):
        after=dict(slots)
        notes=[]
        for i,k in zip(conflicts,targets):
            if i==k:
                after[i]={**slots[i],'minutes':caps[i]}
                notes.append(str(days[i])[5:]+' 精简为 '+str(caps[i])+' 分钟')
            else:
                after[k]=after.pop(i)
                notes.append(str(days[i])[5:]+' → '+str(days[k])[5:]+' '+slots[i]['title'])
        rows=[[i,caps.get(i),slots.get(i,{}).get('minutes',0),after.get(i,{}).get('minutes',0)] for i in sorted(set(conflicts)|set(targets))]
        key='C'+str(len(menu)+1)
        menu[key]=[kind,rows]
        options[key]={'changes':{str(days[i]):after.get(i) for i in set(conflicts)|set(targets)},'text':'；'.join(notes)}
    if 'fixed_day' not in flags:
        choices=[]
        for t in permutations(free+conflicts,len(conflicts)):
            if len(set(t))!=len(t):continue
            if not all((k>i and k in free and (caps.get(k)==None or caps[k]>=slots[i]['minutes'])) or
                       (k==i and caps[i]>=10 and 'preserve' not in flags) for i,k in zip(conflicts,t)):continue
            if any(k!=i for i,k in zip(conflicts,t)):
                choices.append(t)
        if choices:
            best=min(choices,key=lambda t:(sum(i==k for i,k in zip(conflicts,t)),sum(t),t))
            offer('RESCHEDULE',best)
    if 'preserve' not in flags and all(caps[i]>=10 for i in conflicts):
        offer('SHORTEN',conflicts)
    if not menu:return stop('无法同时满足这些限制，保留原计划。')
    ranked=policies.rank(menu)
    preferred=next(iter(ranked))
    if summary['partial']>=3:
        preferred=next((k for k,v in ranked.items() if v[0]=='SHORTEN'),preferred)
    return dict(reason='共发现 '+str(len(conflicts))+' 个冲突日。',menu=ranked,options=options,preferred=preferred)


def process(payload):
    req=json.loads(payload)
    j=req['journal']
    today=date.fromisoformat(req['today'])
    summary,done,missed=analyze(j,today)
    if req['action']=='plan':
        summary.update(propose(j,today,req.get('text',''),summary,done,missed))
    elif req['action']=='ask':
        q=req['text']
        if extraction.unsafe(q):return json.dumps({'answer':'这个问题超出了训练日记的回答范围。'})
        terms=[c.id for c in CATALOG if c.id in q]
        if re.search('偏好|喜欢|习惯|目标|几点',q):
            evidence=[line for line in summary['lines'] if re.match(r'^20[0-9]{2}-',line)]
            if evidence:return json.dumps({'answer':'\n'.join(evidence)})
            terms+=['喜欢','习惯','偏好','目标','改成']
        if re.search('没练|放弃|原因|加班',q):terms+=['没练','放弃','加班','没时间']
        rows=sorted(j.get('entries',[]),key=lambda r:(r['day'],r['id']),reverse=True)
        hits=[r for r in rows if any(t in r['text'] for t in terms) or (not terms and r['kind']==0 and re.search('训练|练了|上次',q))]
        summary['answer']='\n'.join(r['day']+' · '+r['text'][:120] for r in hits[:3]) or '还没有找到相应的记录。可以问我上次深蹲练了多少，或最近为什么没练。'
    return json.dumps(summary,ensure_ascii=False)
