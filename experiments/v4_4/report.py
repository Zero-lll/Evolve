"""Re-score the frozen, anonymized ASR evidence. No audio, credentials or network."""
import json
from pathlib import Path
from statistics import median

HERE=Path(__file__).resolve().parent
DATA=HERE/'results'
ARMS=('baseline','rules','sensevoice')


def read(path):
    return json.loads(path.read_text('utf8'))


def paired(dataset, groups, folder=DATA):
    labels=read(HERE/(dataset+'.json'))
    by_audio={}
    for group in groups:
        samples=[read(folder/f'{arm}-{group}.json')['rows'] for arm in ARMS]
        assert all(len(a)==len(labels) for a in samples)
        for i,rows in enumerate(zip(*samples)):
            assert len({r['sha256'] for r in rows})==1
            for r in rows:
                assert r['file']==f'{group}{i}.mp3'
                assert r['expected']==labels[i][2:] and r['group']==labels[i][0]
                for key in ('spoken','observed'):
                    assert len(r[key])==4
                    assert r[key+'_hits']==[a==b for a,b in zip(r[key],r['expected'])]
            key=rows[0]['sha256']
            if key in by_audio:
                for a,b in zip(by_audio[key],rows):
                    assert all(a[k]==b[k] for k in ('expected','text','observed','saved','spoken'))
            else:
                by_audio[key]=rows
    return list(by_audio.values())


def summarize(pairs):
    def count(rows):
        result=dict(saved=sum(r['saved'] for r in rows),
                    median_ms=median(r['ms'] for r in rows))
        for k in ('spoken','observed'):
            hits=[r[k+'_hits'] for r in rows]
            correct=[all(x) for x in hits]
            result[k]=dict(fields=[sum(x) for x in zip(*hits)],exact=sum(correct),
                           failed=len(rows)-sum(correct),
                           gained=sum(ok and not all(pair[0][k+'_hits']) for ok,pair in zip(correct,pairs)),
                           lost=sum(not ok and all(pair[0][k+'_hits']) for ok,pair in zip(correct,pairs)))
        return result
    return dict(n=len(pairs),skipped=0,**{arm:count(rows) for arm,rows in zip(ARMS,zip(*pairs))})


def report(folder=DATA):
    windows=paired('validation',['Huihui','Kangkang','Yaoyao'],folder)
    multi=paired('validation',['aishell'],folder)
    all_rows=windows+multi
    assert len({p[0]['sha256'] for p in all_rows})==len(all_rows)
    out=dict(development=summarize(paired('held',['held'])),
             windows=summarize(windows),aishell=summarize(multi),
             validation=summarize(all_rows))
    for g in ('plain','spoken','numbers','noise'):
        out[g]=summarize([p for p in all_rows if p[0]['group']==g])
    return out


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--validation-dir',type=Path,default=DATA)
    print(json.dumps(report(parser.parse_args().validation_dir),indent=2))
