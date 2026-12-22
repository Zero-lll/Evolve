"""Local synthetic cohort only. No client analytics or identifiers are collected."""
import json
from collections import Counter


def replay(tasks, events):
    # Each task has a stable opaque id. Freeze (kg, reps per set, sets) at week start.
    original = {k:tuple(v) for k,v in tasks.items()}
    active = original.copy()
    observed, shown, state, applied = {}, {}, {}, {}
    counts = Counter()
    for event in events:
        if len(event)!=4:
            raise ValueError('expected suggestion, task, action, target/actual')
        sid, task, action, value = event
        if task not in original:
            raise ValueError('unknown original task')
        if action=='shown':
            if sid in shown:
                raise ValueError('duplicate exposure')
            shown[sid]=task
        elif shown.get(sid)!=task:
            raise ValueError('missing or mismatched exposure')
        elif action in ('accepted','rejected','expired'):
            if state[sid]!='shown':
                raise ValueError('duplicate decision')
            if action=='accepted':
                if task in applied:
                    raise ValueError('overlapping acceptance')
                applied[task]=sid
                active[task]=None if value is None else tuple(value)
        elif action=='undone':
            if applied.get(task)!=sid:
                raise ValueError('nothing to undo')
            active[task]=original[task]
            del applied[task]
        elif action=='result':
            if task in observed or state[sid] not in ('accepted','rejected','expired','undone'):
                raise ValueError('duplicate or unlinked outcome')
            observed[task]=tuple(value)
        else:
            raise ValueError('unsupported event')
        state[sid]=action
        counts[action]+=1
    def achieved(goals):
        return sum(g is not None and k in observed and len(observed[k])==3 and
                   all(a>=b for a,b in zip(observed[k],g)) for k,g in goals.items())
    return dict(events=dict(counts), original=achieved(original), adjusted=achieved(active),
        denominator=len(original), unknown=len(original.keys()-observed.keys()),
        reduced=sum(v is not None and any(a<b for a,b in zip(v,original[k])) for k,v in active.items()),
        removed=sum(v is None for v in active.values()))


def example():
    goal=[60,8,3]
    return replay(dict.fromkeys('abcde',goal),[
        ('p1','a','shown',None),('p1','a','accepted',goal),('p1','a','result',goal),
        ('p2','b','shown',None),('p2','b','accepted',[60,8,2]),('p2','b','result',[60,8,2]),
        ('p3','c','shown',None),('p3','c','accepted',None),
        ('p4','d','shown',None),('p4','d','accepted',[60,8,1]),('p4','d','undone',None),
        ('p4','d','result',[60,8,1]),('p5','e','shown',None),('p5','e','expired',None),
        ('p6','e','shown',None),('p6','e','rejected',None)])


if __name__=='__main__':
    print(json.dumps(example(),indent=2))
