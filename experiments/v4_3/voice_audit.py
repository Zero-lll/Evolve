"""Compare identical synthesized MP3s before and after terminology correction."""
from pathlib import Path
import json
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'v4_2'))
import speech

def main():
    tts, asr, output = map(Path,sys.argv[1:])
    speech.CASES = json.loads((HERE/'voice-audit.json').read_text('utf8'))
    source = speech.recognize(tts,asr,mp3=True,compare=True)
    output.mkdir(parents=True,exist_ok=True)
    path = output/'audit-input.json'
    path.write_text(json.dumps(source,ensure_ascii=False,indent=2),'utf8')
    result = {}
    for mode in ('raw','corrected','padded','slower','faster'):
        if mode in ('padded','slower','faster'):
            for k,target,_ in speech.CASES:
                if k!='cancel':
                    source[k]['text']=source[k][mode]
                    source[k]['edits']=speech.distance(target,source[k]['text'])
            path=output/(mode+'-input.json')
            path.write_text(json.dumps(source,ensure_ascii=False,indent=2),'utf8')
        observed = json.loads(subprocess.check_output(['node','experiments/v4_2/store.cjs',
                              str(path.resolve()),str(HERE/'voice-audit.json'),mode]))
        rows = speech.score(observed,speech.ROOT)
        result[mode] = rows
        print(mode, {k:sum(row.get(k,0) for row in rows.values())
                     for k in ('chars','edits','processed_edits','hits','saved','corrections')})
    (output/'audit.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n','utf8')
    for key,_,expected in speech.CASES:
        rows=[arm[key] for arm in result.values()]
        if expected:
            assert len({row['sha256'] for row in rows})==1
            assert all(row['saved'] for row in rows)
        else:
            assert not any(row['uploads'] or row['writes'] for row in rows)

if __name__=='__main__':
    main()
