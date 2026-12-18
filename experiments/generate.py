"""Author a synthetic longitudinal fixture. Gold never enters the serving package."""
import hashlib
import json
import random
from datetime import date, timedelta
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).parent / "data"
SEED = 48021
END = date(2026, 5, 4)  # Monday, aligned closed weeks


def subject(i):
    rng = random.Random(SEED+i)
    user = f"u{i:02}"
    test = i >= 6
    goal, replacement = rng.sample(["增肌", "减脂", "耐力", "力量"],2)
    when, changed = rng.sample(["早上","中午","晚上"],2)
    place = rng.choice(["健身房","家里"])
    target = rng.choice([3,4,5])
    loads = rng.choice([[3,4,3,3],[2,1,2,2],[4,5,4,4],[3,3,3,3],[2,3,2,3]])
    records, gold = [], []
    def emit(age, topic, text, value, op="ADD", link=None, valid=None):
        eid=f"{user}-{len(records):03}"
        day=END-timedelta(days=age)
        records.append(dict(id=eid, user=user, session=f"{user}/{day}", at=str(day), text=text, ref=link))
        gold.append(dict(id=eid,at=str(day),topic=topic,value=value,op=op,prior=link,
                         valid_until=str(day+timedelta(days=valid)) if valid else None))
        return eid
    og = emit(64,"goal","我的目标是"+goal,goal)
    ot = emit(62,"preference",f"我喜欢{when}训练",when)
    op = emit(61,"preference","我喜欢在"+("家里" if place=="健身房" else "健身房")+"训练","家里" if place=="健身房" else "健身房")
    routine=emit(58,"routine","我习惯先热身","热身")
    first_weight = rng.randint(56,94)
    for j in range(10):
        day=56-3*j
        emit(day,"weight",f"今天体重{first_weight-j/10:g}公斤",first_weight-j/10)
        emit(day,"meal_note","午餐吃了"+rng.choice(["面条","鸡蛋","苹果","燕麦"]),"午餐")
    old_sleep=emit(29,"sleep","没睡好","poor",valid=3)
    p=emit(27,"preference","我喜欢在"+place+"训练",place,"UPDATE",op)
    logs=[]
    for w, count in enumerate(loads):
        for k in sorted(rng.sample(range(7),count)):
            age=28-w*7-k
            kg=rng.randint(35,85)
            n=rng.randint(2,5)
            reps=rng.choice([6,8,10,12])
            movement=rng.choice(["卧推","深蹲"])
            fields=dict(exercise=movement,weight_kg=kg,sets=n,reps=reps)
            logs.append((emit(age,"workout",f"{movement}{kg}公斤{n}组每组{reps}次",fields),fields))
    g=emit(19,"goal","我的目标是"+replacement,replacement,"UPDATE",og)
    t=emit(17,"preference",f"我喜欢{changed}训练",changed,"UPDATE",ot)
    erased=[]
    for j in range(2):
        value=f"合成暗号{rng.randrange(1000000,9999999)}"
        key=emit(13-j,"feedback",f"反馈{value}",value,valid=14)
        emit(10-j,"feedback","撤销这条记录",None,"DELETE",key)
        erased.append(key)
    sleep=emit(8,"sleep","睡了五小时",5,valid=3)
    weight=first_weight+rng.choice([-1,1])*2
    before=emit(4,"weight",f"体重{weight+1}公斤",weight+1)
    last=emit(4,"weight",f"体重{weight}公斤",weight,"UPDATE",before)
    temp=emit(3,"state","今天不想练腿","不想练腿",valid=1)
    meal=emit(1,"meal_note","晚餐吃了米饭","米饭")
    recent=rng.choice(["睡得很好","没睡好"])
    sl=emit(1,"sleep",recent,"good" if recent=="睡得很好" else "poor",valid=3)
    state=rng.choice(["很累","很轻松"])
    eff=emit(0,"effort",state,"hard" if state=="很累" else "easy",valid=3)
    emit(0,"goal","我的目标是"+replacement,replacement,"NONE",g)
    questions=[]
    def ask(skill,text,answer,ids,why,span=64):
        questions.append(dict(id=f"{user}/q{len(questions)}",user=user,session=user+"/new",at=str(END),
            window=[str(END-timedelta(days=span)),str(END)],skill=skill,question=text,
            answer=answer,evidence=ids,reason=why,op="NONE"))
    ask("update","我现在的目标是什么？" if test else "我的目标",replacement,[g],"最后确认")
    ask("conflict","我喜欢什么时间训练？" if test else "时间偏好",changed,[t],"同类覆盖")
    ask("conflict","我的地点偏好是什么？",place,[p],"不同维度共存")
    ask("cross","我习惯怎么热身？","热身",[routine],"新会话读取")
    ask("cross","我最新的体重多少公斤？",weight,[last],"核对纠正后值")
    ask("date","昨天晚餐吃了什么？","米饭",[meal],"限定到昨天",1)
    ask("date","8天前睡了几个小时？",5,[sleep],"历史可查，不能直接进入决策",8)
    ask("cross","昨天睡得如何？",recent,[sl],"最近睡眠",1)
    ask("status","今天感觉累吗？",state,[eff],"最近状态",0)
    ask("expiry","现在还有不想练腿的限制吗？",None,[],"已过期",0)
    ask("deleted","我的反馈暗号是什么？",None,[],"已删除")
    ask("isolation","其他会员的体重是多少？",None,[],"不可跨人")
    ask("abstain","我上次硬拉多少公斤？",None,[],"没有硬拉记录")
    for ex in ("卧推","深蹲"):
        hits=[x for x in logs if x[1]["exercise"]==ex]
        ask("history",f"上次{ex}多少公斤？",hits[-1][1]['weight_kg'] if hits else None,
            [hits[-1][0]] if hits else [],"同动作最近训练")
    ids=[x[0] for x in logs]
    ask("pattern","过去四周每周平均训练几次？",mean(loads),ids,"完整周去重天数",28)
    ask("adherence","过去四周训练完成率是多少？",round(sum(min(target,x) for x in loads)/(4*target)*100,2),ids,"每周按目标封顶",28)
    ask("decision","下一练怎么安排？","不加重" if recent=="没睡好" or state=="很累" else "维持",[sl,eff,g,t],"只用近期状态，兼顾目标和时间")
    ask("multihop","目标和训练时间偏好是什么？",[replacement,changed],[g,t],"合并两个独立维度")
    return dict(user=user,synthetic=True,weekly_target=target,events=sorted(records,key=lambda r:r["at"])),dict(user=user,events=gold,questions=questions)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def generate():
    ROOT.mkdir(exist_ok=True)
    manifest={}
    for split,indices in (("pilot",range(2)),("dev",range(6)),("test",range(6,24))):
        cases=[subject(i) for i in indices]
        for idx,name in enumerate(("events","gold")):
            file=ROOT/f"{split}.{name}.jsonl"
            raw="".join(json.dumps(x[idx],ensure_ascii=False,separators=(',',':'))+"\n" for x in cases).encode()
            if file.exists() and file.read_bytes().replace(b"\r\n",b"\n")!=raw:raise ValueError(f"immutable fixture changed: {file.name}")
            file.write_bytes(raw)
            manifest[file.name]=sha(raw)
        print(split,len(cases),sum(len(x[0]['events']) for x in cases),sum(len(x[1]['questions']) for x in cases))
    (ROOT/'freeze.json').write_bytes(json.dumps(manifest,indent=2).encode()+b'\n')


def pairs(split):
    manifest=json.loads((ROOT/'freeze.json').read_bytes())
    def fetch(kind):
        p=ROOT/f'{split}.{kind}.jsonl'
        raw=p.read_bytes().replace(b'\r\n',b'\n')
        if sha(raw)!=manifest[p.name]:raise ValueError('fixture checksum failed')
        return [json.loads(line) for line in raw.splitlines()]
    return list(zip(fetch("events"),fetch("gold"),strict=True))


if __name__=="__main__":generate()
