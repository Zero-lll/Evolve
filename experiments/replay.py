"""Drive real services in a fresh local schema. Clock patching is process-local only."""
import asyncio, os, sys, json, time, statistics, uuid, re, importlib, platform
from datetime import date, datetime, timedelta
from contextlib import asynccontextmanager
from pathlib import Path
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.engine import make_url
import psutil
from generate import END, pairs
from app.main import app
from app.config import settings
from app.database import Base
from app.models.agent import AgentMemory as Memory
from app.models.user import User
from app.models.profile import UserProfile
from app.models.workout import WorkoutPlan, PlannedExercise
from app.models.exercise import Exercise
from app.evolve import memory, coach
from app.evolve.schemas import Capture, Decision
from app.services.training_lifecycle import TRAINING_TIMEZONE

OUT=Path(__file__).parent/'results'
day=END
def clock():
    return datetime.combine(day,datetime.min.time(),TRAINING_TIMEZONE)+timedelta(hours=12)
def prepare():
    for name in ['coach','memory','history','planning','dashboard','feedback','proposals','patterns','insights']:
        if name in ('patterns','insights') and importlib.util.find_spec('app.evolve.'+name) is None:continue
        mod=importlib.import_module('app.evolve.'+name)
        if hasattr(mod,'training_today'):mod.training_today=lambda:day
        if hasattr(mod,'now'):mod.now=clock

@asynccontextmanager
async def scratch():
    url=make_url(settings.DATABASE_URL)
    if url.host!='127.0.0.1' or url.database not in ('evolve_dev','evolve_test','evolve_lab'):
        raise RuntimeError('Use 127.0.0.1 and a local lab database only')
    schema='v2lab_'+uuid.uuid4().hex
    admin=create_async_engine(url)
    engine=create_async_engine(url,connect_args={'server_settings':{'search_path':schema+',public'}})
    async with admin.begin() as c:await c.execute(text(f'CREATE SCHEMA {schema}'))
    try:
        async with engine.begin() as c:
            assert (await c.scalar(text('select current_schema()')))==schema
            await c.run_sync(lambda sync:Base.metadata.create_all(sync,checkfirst=False))
            for name in Base.metadata.tables:
                assert await c.scalar(text("SELECT to_regclass(:n) IS NOT NULL"),{"n":schema+"."+name})
        yield async_sessionmaker(engine,expire_on_commit=False),schema
    finally:
        await engine.dispose()
        async with admin.begin() as c:await c.execute(text(f'DROP SCHEMA {schema} CASCADE'))
        await admin.dispose()

async def seed(db,person):
    uid=person['user']
    db.add(User(id=uid,email=uid+'@example.invalid',password_hash='disabled'))
    await db.flush()
    plan=WorkoutPlan(user_id=uid,name="模拟计划",days_per_week=person["weekly_target"],created_at=clock()-timedelta(days=70))
    db.add_all([UserProfile(user_id=uid,onboarding_completed=True,experience_level="intermediate",training_location="gym",injuries=[],chronic_conditions=[]),plan])
    await db.flush()
    for i in range(plan.days_per_week):
        db.add(PlannedExercise(plan_id=plan.id,exercise_id='bench' if i%2==0 else 'squat',day_of_week=i+1,sets=4,reps='8'))
    await db.commit()

async def catalog(db):
    for k,n in [('bench','卧推'),('squat','深蹲')]:
        db.add(Exercise(id=k,name_zh=n,name_en=k,difficulty='初级',category='力量'))
    await db.commit()

async def ingest(db,person):
    global day
    uid=person['user']
    keys, links, ops={}, {}, []
    for event in person['events']:
        t=time.perf_counter()
        day=date.fromisoformat(event['at'])
        eid=event['id']
        ref=keys.get(event['ref'])
        op='NONE'
        if event['text']=='撤销这条记录':
            if ref:
                obj=await db.get(Memory,ref)
                await memory.erase(db,uid,ref,obj.version)
                op='DELETE'
        else:
            draft=await memory.preview(db,uid,Capture(text=event['text']))
            if draft['proposal_id']:
                r=await memory.decide(db,uid,draft['proposal_id'],Decision(action='confirm',expected_version=1))
                mid=r['memory_ids'][0]
                obj=await db.get(Memory,mid)
                op='UPDATE' if obj.replaces_id else 'ADD'
                keys[eid]=mid
                for key in [mid,obj.value_data.get("session_id"),obj.value_data.get("session_exercise_id"),obj.value_data.get("weight_log_id")]:
                    if key:links[key]=eid
        ops.append(dict(id=eid,op=op,ref=links.get(obj.replaces_id) if op=="UPDATE" else None,ms=round((time.perf_counter()-t)*1000,3)))
    day=END
    return links,ops

def grade(q,out,ids):
    s=out['reply']
    ans=q['answer']
    if ans is None:return out['action'] in ['clarify','refuse'] and not ids
    if q['skill']=='decision':return ('不加重' in s if ans=='不加重' else '不加重' not in s and ('维持' in s or '按当前计划' in s)) and set(q['evidence']).issubset(ids)
    if q['skill'] in ('pattern','adherence'):
        v=out.get('review',{}).get('average' if q['skill']=='pattern' else 'completion_pct')
        return v==ans
    if q['skill']=='history':return bool(out['history']) and out['history'][0]['max_weight_kg']==ans and ids[:1]==q['evidence']
    return all(str(v) in s for v in (ans if isinstance(ans,list) else [ans])) and set(q['evidence']).issubset(ids)

def summary(rows,operations):
    def perf(nums):
        nums=sorted(nums)
        return dict(p50=round(statistics.median(nums),3),p95=nums[int(.95*len(nums))],n=len(nums))
    ret=[x for x in rows if x['gold'] and x['skill'] not in ('pattern','adherence')]
    def positions(x):return [i+1 for i,r in enumerate(x['evidence'][:5]) if r in x['gold']]
    def score(xs):return [sum(x['correct'] for x in xs),len(xs)]
    return dict(correct=score(rows),by_skill={k:score([x for x in rows if x['skill']==k]) for k in sorted({x['skill'] for x in rows})},
        recall5=statistics.mean(len(positions(x))/len(x['gold']) for x in ret),
        p5=statistics.mean(len(positions(x))/5 for x in ret),mrr5=statistics.mean(1/min(positions(x)) if positions(x) else 0 for x in ret),
        eligible=len(ret),operations={k:score([o for o in operations if o['expected']==k]) for k in ['ADD','UPDATE','NONE','DELETE']},
        query_ms=perf([x['ms'] for x in rows]),event_ms=perf([o['ms'] for o in operations]))

async def run(name,split):
    prepare()
    p=psutil.Process()
    start=time.perf_counter()
    cpu=time.process_time()
    rows,operations=[],[]
    settings.EVOLVE_MODELS=os.path.abspath('.venv/models')
    async with scratch() as (factory,schema), factory() as db:
        await catalog(db)
        for person,truth in pairs(split):
            await seed(db,person)
            links,ops=await ingest(db,person)
            expected={e['id']:e for e in truth['events']}
            for o in ops:
                e=expected[o['id']]
                o.update(expected=e['op'],correct=o['op']==e['op'] and (o['op']!='UPDATE' or o['ref']==e['prior']))
            operations.extend(ops)
            for q in truth['questions']:
                startq=time.perf_counter()
                out=await coach.coach(db,person['user'],q['question'])
                ms=(time.perf_counter()-startq)*1000
                refs=[x['memory_id'] for x in out['evidence']]+[x['session_id'] for x in out['history']]+[x['id'] for x in out['journal']]
                ids=list(dict.fromkeys(links.get(k,'UNMAPPED') for k in refs))
                rows.append(dict(id=q['id'],skill=q['skill'],answer=out['reply'],gold=q['evidence'],evidence=ids,ms=round(ms,3),correct=grade(q,out,ids),mode=out["mode"]))
            print(person["user"],len(rows),flush=True)
        size=await db.scalar(text("SELECT sum(pg_total_relation_size(relid)) FROM pg_stat_user_tables WHERE schemaname=:s"),{"s":schema})
    stats=summary(rows,operations)
    stats.update(pg_bytes=int(size),seconds=round(time.perf_counter()-start,3),cpu_s=round(time.process_time()-cpu,3),peak_bytes=getattr(p.memory_info(),'peak_wset',p.memory_info().rss),python=platform.python_version())
    (OUT/f'{name}_{split}.json').write_text(json.dumps(dict(summary=stats,rows=rows,operations=operations),ensure_ascii=False,indent=2)+'\n','utf8')
    print(stats)
if __name__=='__main__':asyncio.run(run(*sys.argv[1:]))
