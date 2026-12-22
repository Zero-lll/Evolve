"""Recompute the archived figures without credentials or inference."""
import hashlib
import json
from pathlib import Path
from statistics import median

from outcomes import example
from scoring import distance

HERE = Path(__file__).resolve().parent
DATA = HERE / 'results'


def read(path):
    return json.loads(path.read_text('utf8'))


def historic(folder):
    cases = read(folder / 'held.json')
    result = {}
    for group in ('filtered', 'stress'):
        rows = [(x, read(folder / f'results/{i:02}.json')['choice'])
                for i, x in enumerate(cases) if x['group'] == group]
        keep = [y for x, y in rows if x['gold'] == 'K']
        hit = sum(y == x['gold'] for x, y in rows)
        result[group] = dict(unique=len({x['case'] for x, y in rows}), requests=len(rows),
                             matches=hit, failed=len(rows)-hit, skipped=0,
                             keep=[keep.count('K'), len(keep)])
    assert sum(v['requests'] for v in result.values()) == len(cases)
    return result


def plans(file):
    rows = read(file)
    cases = read(HERE / 'cases.json')['cases']
    assert sorted((x['id'], x['arm']) for x in rows) == sorted(
        (c[0], arm) for c in cases for arm in ['blind','rules','stub','reverse']
        if arm != 'reverse' or (len(c)>7 and c[7]))
    def score(a):
        return dict(n=len(a), coverage=sum(x['coverage'] for x in a),
                    candidates=sum(x['candidates'] for x in a), unsafe=sum(x['unsafe'] for x in a),
                    choices=sum(x['choice'] is not None for x in a),
                    choice_hits=sum(x['rawHit'] is True for x in a),
                    violations=sum(x['violations'] for x in a),
                    fallback=sum(x['fallback'] for x in a), writes=sum(x['writes'] for x in a),
                    passed=sum(x['ok'] for x in a), failed=[x['id'] for x in a if not x['ok']],
                    skipped=0, median_ms=round(median(x['ms'] for x in a),2))
    out = {}
    for arm in ('blind','rules','stub','reverse'):
        a = [x for x in rows if x['arm']==arm]
        out[arm] = {'total':score(a)}
        for g in sorted({x['group'] for x in a}):
            out[arm][g] = score([x for x in a if x['group']==g])
    return out


def speech(name):
    data = read(DATA / (name+'.json'))
    rows = data['rows']
    cases = read(HERE / 'speech.json')
    assert set(rows) == {k for k, _, _ in cases}
    assert rows['cancel']['uploads'] == rows['cancel']['writes'] == 0
    texts = [x for k,x in rows.items() if k!='cancel']
    for k, ref, expected in cases:
        if k != 'cancel':
            assert rows[k]['expected'] == expected
            if 'edits' in rows[k]:
                assert distance(ref,rows[k]['text']) == rows[k]['edits']
    def hits(key):
        return sum(a==b for x in texts for a,b in zip(x[key],x['expected']))
    def total(key):
        return round(sum(x[key] for x in texts),2)
    n = len(texts)
    audio = data['mode']=='synthetic-audio'
    return dict(mode=data['mode'], n=n, cancelled=1, skipped=0,
                decoded=total('decoded') if audio else None,
                cer=[total('edits'),total('chars')] if audio else None,
                saved=total('saved'), save_failed=n-total('saved'), save_ms=total('save_ms'),
                fields=n*4, initial=hits('fields'), corrected=hits('corrected'),
                corrections=total('corrections'), edit_ms=total('edit_ms'),
                initial_failed=sum(x['fields']!=x['expected'] for x in texts),
                corrected_failed=sum(x['corrected']!=x['expected'] for x in texts))


if __name__ == '__main__':
    for k, x in read(DATA/'transcripts.json').items():
        if k != 'cancel':
            for name in ('before','after'):
                r = read(DATA/(name+'.json'))['rows'][k]
                assert (r['sha256'],r['text']) == (x['sha256'],x['text'])
    archive = HERE.parent/'v3_6'
    report = dict(version='wx42a', date='2026-12-22', base='3978ceb2',
                  environment='Windows Python 3.13.9 Node 24.24.0',
                  sha256={name:hashlib.sha256((HERE/name).read_bytes()).hexdigest()
                          for name in ('cases.json','speech.json')},
                  historical=[historic(archive),historic(archive/'validation')],
                  before=plans(HERE/'baseline.json'), current=plans(DATA/'plans.json'),
                  speech={n:speech(n) for n in ('before','after','audio1','audio2','mp3','text')},
                  example=example())
    print(json.dumps(report, indent=2, ensure_ascii=False))
