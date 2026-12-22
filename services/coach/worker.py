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


def parse_limits(text, anchor, add):
    # Restrict shorthand to date-bound statements about availability.
    s=extraction.normalize(text)
    s=re.sub(r'('+availability.MARKERS+r')(?:也|都)?(?:不行|排不开|抽不开身|练不成)(?=$|[,。!;])',r'\1没时间',s)
    # A dated rest request expires with its date. Do not generalize it into dislike.
    s=re.sub(r'(^|[，,。])(?:我)?(今天|明天|后天)(?:我)?(?:真的|有点累|太累了)?(?:不想(?:训)?练了?|想休息(?:[一1]下)?|暂停训练)(?=$|[，,。！!])',r'\1\2没时间',s)
    availability.parse(s,anchor,add)


def workouts(text, day):
    if not re.search('组|次|×|[xX*]', text):
        return []
    # The saved entry date already includes any day correction in the editor.
    text = re.sub(r'^(?:昨天|前天)(?=[^。！？]{0,48}(?:公斤|千克|组))', '', text.strip())
    text = extraction.normalize(text)
    # Keep short dictated pauses between unambiguous fields of a single exercise.
    text = re.sub(r'[,，](?=(?:重量是|重量为|用了|负重|一共|共计|共|做了)?\d+(?:\.\d+)?(?:公斤|千克|kg|组|次|下))', '', text, flags=re.I)
    text = re.sub(r'(?<=组)[,，](?=每组|各)', '', text)
    text = re.sub(r'(?<=公斤)[,，](?=原定|不对|说错了)', '', text)
    text = re.sub(r'\d+(?:\.\d+)?公斤[,，]?(?:不对|说错了)[,，]?是?(?=\d+(?:\.\d+)?公斤)', '', text)
    text = re.sub(r'原定[,，]?\d+组[,，]?只做了?(?=\d+组)', '', text)
    # Some users dictate reps before the set total. Reject competing counts.
    if len(re.findall(r'\d+组',text))==1 and len(re.findall(r'\d+(?:次|下|个)',text))==1:
        text = re.sub(r'每组(\d+)(次|下|个)[,，]?(?:一共|共计|共)?(\d+)组', r'\3组每组\1\2', text)
    events, _ = extraction.extract(text, day, CATALOG, default_day=day)
    return [e['fields'] for e in events if e['topic']=='workout' and e['date']==day.isoformat()]


def analyze(j, today):
    entries = sorted(j.get('entries', []),key=lambda r:(r['day'], r['id']),reverse=True)
    plan = j.get('plan',{})
    actual = defaultdict(dict)
    cutoff=j.get('learnFrom','')
    extras, reasons, constraints = set(), defaultdict(set), {}
    done, missed, memories, trends = set(), set(), {}, []
    for r in entries:
        d = date.fromisoformat(r['day'])
        if d>today: continue
        text=r['text']
        if r['kind']==0 and r.get('extra'):
            extras.add(d)
        elif r['kind']==0:
            done.add(d)
            if r['day'] in plan and today-d<=timedelta(days=56):
                sets = defaultdict(list)
                for f in workouts(r['text'],d):
                    sets[f['exercise']].extend([(f['reps'],f['weight_kg'])]*f['sets'])
                actual[r['day']][r['id']]=sets
        elif r['kind']==1:
            missed.add(d)
            if r['day']>=cutoff and 0<=(today-d).days<28:
                for cause in ('加班','出差','开会','没时间','疲劳','睡眠不足'):
                    if cause in text and not re.search('不是|没有|没再|并非|不再',text):
                        reasons[cause].add(d)
        if (today-d).days<7 and r['kind']!=0 and not extraction.unsafe(text):
            local={}
            def record(topic,_,data,target):
                if topic=='correction':return
                if today<=target<today+timedelta(days=7):
                    cap=data.get('minutes') if topic=='available_time' else 0 if data.get('value')=='busy' else None
                    local[(target-today).days]=(cap,{**data,'entry':r['id']})
            parse_limits(text,d,record)
            for i,c in local.items():constraints.setdefault(i,c)
        if not re.search('今天|明天|这次|暂时|临时|这几天',text) and re.search('喜欢|习惯|通常|目标|改成|不再|偏好|倾向|减脂|增肌|一般都',text):
            claims,_=extraction.extract(r['text'],d,CATALOG)
            for e in reversed(claims):
                if e['slot'] and e['kind'] in ('semantic','procedural'):
                    memories.setdefault(e['slot'],r['day']+' · '+e['evidence'][:90])
            if '目标' in text and re.search('增肌|减脂',text):
                memories.setdefault('goal',r['day']+' · '+text[:90])
    missed-=done
    for key in sorted(actual,reverse=True):
        goals=[dict(id=f['exercise'],sets=f['sets'],reps=f['reps'],weight=f['weight_kg'])
               for f in workouts(plan[key]['title'],date.fromisoformat(key))]
        if goals:
            result=completion.evaluate({key:goals},actual)
            trends.append(dict(day=key,**result))
    goal=sum(str(today+timedelta(days=i)) in plan for i in range(7))
    frequency=policies.frequency(today,done|extras,None)
    weekly=policies.frequency(today,{d for d in done if str(d)>=cutoff},goal)
    weeks=frequency['weeks']
    learned_misses=[d for d in missed if str(d)>=cutoff]
    samples=[(datetime.combine(d,time.min),str(d),d.weekday()) for d in learned_misses]
    learned=policies.estimate(samples,datetime.combine(today,time.min))
    avoid={n for n in range(7) if sum(d.weekday()==n and 0<(today-d).days<=28 for d in learned_misses)>=3}
    if learned:avoid.add(learned['choice'])
    partial=sum(r['status']=='partial' for r in trends[:4] if r['day']>=cutoff)
    # Evidence is recomputed on each request, so corrections and resets take effect immediately.
    successful=defaultdict(dict)
    complete={t['day'] for t in trends if t['status']=='complete'}
    for row in entries:
        key=row['day']
        day=date.fromisoformat(key)
        if (key in complete and key>=cutoff and 0<(today-day).days<=56
                and row['kind']==0 and not row.get('extra') and workouts(row['text'],day)):
            successful[day.weekday()].setdefault(key,row['id'])
    regular={n:list(days.values()) for n,days in successful.items()
             if len(days)>=3 and (today-date.fromisoformat(max(days))).days<=28 and n not in avoid}
    lines=list(memories.values())[:3]
    for n,ids in sorted(regular.items(),key=lambda item:-len(item[1]))[:2]:
        lines.append(f"近八周有 {len(ids)} 个周{'一二三四五六日'[n]} 达到计划目标，调期时可以优先考虑。")
    if weekly['suggested']:
        lines.append(f"按未来七天 {goal} 练对照过去四周的计划内训练，可先试试每周 {weekly['suggested']} 练。")
    for cause,dates in reasons.items():
        count=len(dates&missed)
        if count>=2:lines.append(f'近四周有 {count} 个未完成日提到「{cause}」。')
    # Recompute outcomes from current evidence so edits and deletions invalidate learning.
    outcomes=[]
    by_day={t['day']:t['status'] for t in trends}
    seen=set()
    for change in reversed(j.get('adjustments',[])):
        if seen.intersection(change['targets']):continue
        seen.update(change['targets'])
        if not change.get('targets'):continue
        days=[date.fromisoformat(x) for x in change['targets']]
        if not all(str(d)>=cutoff and 0<=(today-d).days<28 and str(d) in plan for d in days):continue
        if any(d in missed or by_day.get(str(d))=='partial' for d in days):ok=False
        elif all(d in done and by_day.get(str(d),'complete')=='complete' for d in days):ok=True
        else:continue
        outcomes.append((max(days),change['kind'],ok))
    outcomes.sort()
    wins=[(datetime.combine(d,time.min),str(d),k) for d,k,ok in outcomes if ok]
    preference=policies.estimate(wins,datetime.combine(today,time.min),'decay')
    strategy=None
    if preference:
        k=preference['choice']
        results=[ok for _,kind,ok in outcomes if kind==k]
        if sum(results)/len(results)>=.75 and all(results[-2:]):
            strategy=k
            lines.append('近四周实际执行较稳定的方式是'+('精简' if k=='SHORTEN' else '调期')+'，有多个可行方案时会优先考虑。')
    if outcomes:lines.append(f'近四周有明确反馈的调整中，完成 {sum(ok for _,_,ok in outcomes)}/{len(outcomes)} 次。')
    if avoid:lines.append('过去四周，周'+'、周'.join('一二三四五六日'[n] for n in sorted(avoid))+'多次未完成，调期时会避开。')
    if trends:
        lines.append('上次可对照的训练 · '+trends[0]['day']+'，达到重量和次数目标的组数为 '+str(trends[0]['matched'])+'/'+str(trends[0]['planned'])+'。')
    if partial>=3:lines.append('近期多次未达到目标。若你允许精简，优先考虑缩短训练。')
    return dict(lines=lines,regular=regular,memory=memories,constraints=constraints,strategy=strategy,weeks=weeks,history=trends[:12],avoid=sorted(avoid),partial=partial),done,missed


def propose(j,today,s,summary,done,missed):
    def stop(msg):return {'reason':msg,'menu':{}}
    if any(r['day']==str(today) and re.search('受伤|疼|痛|头晕|不舒服|身体不适',r['text'])
           for r in j.get('entries',[])):
        return stop('今天记录了不适，暂不调整训练。如记录有误请先更正。')
    if not s and any(row['day']==str(today) and
                     re.search('不要改|不调整|保持原计划|不要动|别改计划|暂时不改|照旧',row['text'])
                     for row in j['entries']):
        return stop('按今天的记录保留原计划。')
    if extraction.unsafe(s) or re.search('不适|不舒服|受伤|疼|痛|头晕|不要改|不调整|保持原计划',s):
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
    parse_limits(s,today,add)
    current=set(caps)
    # A concrete positive time budget overrides a learned weekday preference.
    def avoid(i):
        return days[i].weekday() in summary['avoid'] and not (i in current and caps[i])
    if re.search('不要减组|不减组|不要精简|保留完整',s):flags.add('preserve')
    if re.search('不要动|不要调整|别改计划|暂时不改|照旧',s):return stop('保留原计划。')
    if re.search('不能调期|别挪|其他天别动|不换天|不要调期',s):flags.add('fixed_day')
    if flags & {'uncertain','tentative'}:return stop('时间还没确定，暂不修改。')
    uncertain_days={i for i,(_,data) in summary['constraints'].items() if i not in caps and (data.get('uncertain') or data.get('tentative'))}
    # Previously reported limits also constrain candidate destinations.
    for i,(cap,data) in summary['constraints'].items():
        if i in caps or cap is None:continue
        if s and i in slots and re.search('只改今天|其他天别动',s):continue
        if data.get('tentative') or data.get('uncertain'):continue
        caps[i]=cap
        flags.update(k for k in ('fixed_day','preserve') if data.get(k))
    if not s and any(data.get('uncertain') or data.get('tentative') for _,data in summary['constraints'].values()):
        return stop('日记中有尚未确定的时间，请先确认。')
    if not s:
        for i in slots:
            if i not in caps and (days[i].weekday() in summary['avoid'] or days[i] in missed):caps[i]=0
    conflicts=[i for i in slots if days[i] not in done and caps.get(i)!=None and caps[i]<slots[i]['minutes']]
    if not conflicts:return stop('未来七天没有可确认的冲突。可说明具体日期和可用时长。')
    regular=summary.get('regular',{})
    # Prefer an explicitly available day, then a demonstrated habit within two days
    # of the earliest complete solution. Never trade a full session for a partial one.
    preferred_days=set()
    free=[i for i,d in enumerate(days) if i not in slots and i not in uncertain_days and d not in done and not avoid(i)]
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
            def unchanged(t):
                return sum(i==k for i,k in zip(conflicts,t))
            earliest=min(choices,key=lambda t:(unchanged(t),sum(t),t))
            near=[t for t in choices if unchanged(t)==unchanged(earliest) and
                  all(k<=base+2 for k,base in zip(t,earliest))]
            def priority(t):
                moved=[k for i,k in zip(conflicts,t) if k!=i]
                explicit=sum(k in current for k in moved)
                evidence=sum(len(regular.get(days[k].weekday(),[])) for k in moved if k not in current)
                return (-explicit,-evidence,sum(t),t)
            best=min(near,key=priority)
            preferred_days={days[k].weekday() for i,k in zip(conflicts,best)
                            if i!=k and k not in current and days[k].weekday() in regular}
            offer('RESCHEDULE',best)
        # When there is no complete move to free days, try a bounded permutation
        # of existing sessions. Keep completed days and unavailable targets locked.
        if len(conflicts)>1 and not any(all(t!=i for i,t in zip(conflicts,x)) for x in choices):
            editable=[i for i in slots if days[i] not in done and i not in uncertain_days and
                      (i in conflicts or not avoid(i))]
            if set(conflicts)<=set(editable):
                candidates=(p for p in permutations(editable) if all(
                    caps.get(k) is None or slots[i]['minutes']<=caps[k] for i,k in zip(editable,p)))
                best=min(candidates,key=lambda p:(sum(i!=k for i,k in zip(editable,p)),
                         sum(abs(i-k) for i,k in zip(editable,p))),default=None)
                if best:
                    switched={k:slots[i] for i,k in zip(editable,best) if i!=k}
                    key='C'+str(len(menu)+1)
                    menu[key]=['SWAP',[[k,caps.get(k),slots[k]['minutes'],v['minutes']] for k,v in switched.items()]]
                    options[key]={'changes':{str(days[k]):v for k,v in switched.items()},
                                  'text':'；'.join(f"{days[k]} 改练 {v['title']}（{v['minutes']} 分钟）" for k,v in switched.items())}
        if len(conflicts)==1:
            i=conflicts[0]
            for k in sorted(slots):
                if k<=i or k in uncertain_days or days[k] in done or avoid(k):continue
                if slots[k]['minutes']>caps[i] or caps.get(k,180)<slots[i]['minutes']:continue
                key='C'+str(len(menu)+1)
                menu[key]=['SWAP',[[x,caps.get(x),slots[x]['minutes'],slots[y]['minutes']] for x,y in ((i,k),(k,i))]]
                options[key]={'changes':{str(days[i]):slots[k],str(days[k]):slots[i]},'text':f'{days[i]} 和 {days[k]} 互换，保留两次训练。'}
                break
    if 'preserve' not in flags and all(caps[i]>=10 for i in conflicts):
        offer('SHORTEN',conflicts)
    if not menu:return stop('无法同时满足这些限制，保留原计划。')
    # Verify the full result, including days not explicitly moved by an option.
    for key, (kind, rows) in list(menu.items()):
        changes=options[key]['changes']
        final={**plan, **changes}
        valid=all(not final.get(str(days[i])) or final[str(days[i])]['minutes']<=cap
                  for i,cap in caps.items() if cap is not None and days[i] not in done)
        if not valid or ('fixed_day' in flags and kind!='SHORTEN'):
            del menu[key]
            del options[key]
    if not menu:return stop('没有同时满足时间限制的选项，保留原计划。')
    ranked=policies.rank(menu)
    preferred=next(iter(ranked))
    if summary['strategy']=='SHORTEN' or (not summary['strategy'] and summary['partial']>=3):
        preferred=next((k for k,v in ranked.items() if v[0]=='SHORTEN'),preferred)
    basis=[]
    for n in sorted(preferred_days):
        for rid in regular[n][:3]:
            row=next(r for r in j['entries'] if r['id']==rid)
            basis.append(dict(id=rid,day=row['day'],label='这天达到了计划目标'))
    prior={data.get('entry') for i,(_,data) in summary['constraints'].items() if i not in current}
    for row in sorted(j['entries'],key=lambda e:e['day'],reverse=True):
        d=date.fromisoformat(row['day'])
        if row['id'] in prior:
            label='日记中的时间限制'
        elif (row['kind']==1 and d in missed and 0<=(today-d).days<=28
              and row['day']>=j.get('learnFrom','') and d.weekday() in summary['avoid']):
            label='这一天记录了未完成'
        else:
            continue
        basis.append(dict(day=row['day'],id=row['id'],label=label))
    why='、'.join(f"{days[i]:%m-%d} 原需{slots[i]['minutes']}分钟，可用{caps[i]}分钟"
                 if i in current or i in summary['constraints'] else f"{days[i]:%m-%d} 有未完成记录或重复冲突"
                 for i in conflicts)
    if 'fixed_day' in flags:
        why+='。按你的要求不换日期'
    for n in sorted(preferred_days):
        why+=f"。近八周有 {len(regular[n])} 个周{'一二三四五六日'[n]} 达标，可作为调期参考"
    if summary['partial']>=3:
        why+='。最近四次可对照的训练中至少三次未达标，允许时优先精简'
    if any(avoid(i) for i in range(7)):
        why+='。优先避开近期反复漏练的星期'
    return dict(reason=why,basis=basis[:7],menu=ranked,options=options,preferred=preferred)


def process(payload):
    req=json.loads(payload)
    j=req['journal']
    today=date.fromisoformat(req['today'])
    summary,done,missed=analyze(j,today)
    if req['action']=='summary':
        preview=propose(j,today,'',summary,done,missed)
        if preview.get('preferred'):
            summary['proactive']=preview['reason']+' 可预览调整，确认后生效。'
    if req['action']=='plan':
        summary.update(propose(j,today,req.get('text',''),summary,done,missed))
    elif req['action']=='ask':
        q=req['text']
        if extraction.unsafe(q):return json.dumps({'answer':'这个问题超出了训练日记的回答范围。'})
        if re.search('哪天.*(稳|合适|达标)|周几.*(稳|合适|达标)',q):
            items=summary['regular']
            answer='、'.join(f"周{'一二三四五六日'[n]}达标 {len(ids)} 天"
                            for n,ids in sorted(items.items(),key=lambda x:-len(x[1])))
            return json.dumps({'answer':'近八周，'+answer+'。' if answer else '暂时没有足够的计划达标记录。'})
        if re.search('频率|每周几次|每周几练|上周练了几天',q):
            return json.dumps({'answer':'过去四个完整周分别训练了 '+'、'.join(map(str,summary['weeks']))+' 天。'})
        if re.search('达标|完成率|达成',q) and summary['history']:
            return json.dumps({'answer':'\n'.join(f"{t['day']} · 达标 {t['matched']}/{t['planned']} 组" for t in summary['history'][:3])})
        terms=[c.id for c in CATALOG if c.id in q]
        if re.search('偏好|喜欢|习惯|目标|几点|通常',q):
            evidence=[v for k,v in summary['memory'].items() if ('目标' in q)==(k=='goal')]
            if evidence:return json.dumps({'answer':'\n'.join(evidence)})
            return json.dumps({'answer':'还没有找到对应的偏好或目标。'})
        if re.search('没练|放弃|原因|加班',q):terms+=['没练','放弃','加班','没时间']
        rows=sorted(j.get('entries',[]),key=lambda r:(r['day'],r['id']),reverse=True)
        rows=[r for r in rows if r['day']<=str(today)]
        if re.search('睡眠|睡了|体重|精神|精力',q) and not terms:
            topic='sleep' if '睡' in q else 'weight' if '体重' in q else 'energy'
            target=next((today-timedelta(days=n) for tag,n in [('昨天',1),('前天',2),('今天',0)] if tag in q),None)
            evidence={}
            for row in rows:
                anchor=date.fromisoformat(row['day'])
                if target and abs((anchor-target).days)>7:continue
                if not re.search('睡|体重|精神|精力',row['text']):continue
                for event in reversed(extraction.extract(row['text'],anchor,CATALOG,default_day=anchor)[0]):
                    if event['topic']!=topic or not event['date']:continue
                    when=date.fromisoformat(event['date'])
                    if when>today or (target and target!=when):continue
                    evidence.setdefault(when,event['evidence'][:100])
            answer='\n'.join(str(d)+' · '+evidence[d] for d in sorted(evidence,reverse=True)[:3])
            return json.dumps({'answer':answer or '没有找到对应日期的记录。'})
        for tag,n in [('前天',2),('昨天',1),('今天',0)]:
            if tag in q:rows=[r for r in rows if r['day']==str(today-timedelta(days=n))]
        for pattern,keys in [('睡眠|睡了|睡觉',['睡']),('体重|多少斤',['体重','称重']),('精力|精神|状态',['精神','疲惫','累','状态'])]:
            if re.search(pattern,q):terms.extend(keys)
        if re.search('原因|为什么|没练|没去',q):
            rows=[r for r in rows if r['kind']==1 and date.fromisoformat(r['day']) in missed]
            terms=[]
        elif re.search('上次|完成|练了|做了',q):rows=[r for r in rows if r['kind']==0]
        hits=[r for r in rows if (not terms and r['kind']==1 and re.search('原因|为什么|没练|没去',q)) or any(t in r['text'] for t in terms) or (not terms and r['kind']==0 and re.search('训练|练了|上次',q))]
        summary['answer']='\n'.join(r['day']+' · '+r['text'][:120] for r in hits[:3]) or '还没有找到相应的记录。可以问我上次深蹲练了多少，或最近为什么没练。'
    summary.pop('constraints',None)
    summary.pop('memory',None)
    return json.dumps(summary,ensure_ascii=False)
