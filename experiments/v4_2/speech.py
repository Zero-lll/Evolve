"""Generate synthetic speech only. Optional model folders are local and never uploaded."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from scoring import distance

ROOT = Path(__file__).resolve().parents[2]
CASES = json.loads(Path(__file__).with_suffix('.json').read_text('utf8'))


def recognize(tts_dir, asr_dir, mp3=False, compare=False):
    import numpy as np
    import sherpa_onnx as so
    from contextlib import chdir
    model_folder=tts_dir
    tts_dir=Path('.')
    config = so.OfflineTtsConfig(model=so.OfflineTtsModelConfig(
        vits=so.OfflineTtsVitsModelConfig(model=str(tts_dir/'model.onnx'),
            lexicon=str(tts_dir/'lexicon.txt'), tokens=str(tts_dir/'tokens.txt'),
            noise_scale=.48, noise_scale_w=.54), num_threads=3),
        rule_fsts=str(tts_dir/'new_heteronym.fst'))
    with chdir(model_folder):
        tts = so.OfflineTts(config)
    with chdir(asr_dir):
        rec = so.OfflineRecognizer.from_paraformer(paraformer='model.int8.onnx',
            tokens='tokens.txt',num_threads=3)
    results = {}
    for key, text, _ in CASES:
        if key == 'cancel':
            results[key] = {'cancel': True}
            continue
        a = tts.generate(text, speed=.92)
        samples = np.asarray(a.samples,dtype=np.float32)
        if key == 'noise':
            samples += np.random.default_rng(42).normal(0,samples.std()/2,len(samples))
        with tempfile.TemporaryDirectory() as tmp:
            audio = Path(tmp)/'sample.wav'
            so.write_wave(str(audio), samples, a.sample_rate)
            if mp3:
                from imageio_ffmpeg import get_ffmpeg_exe
                encoded=audio.with_suffix('.mp3')
                subprocess.run([get_ffmpeg_exe(),'-v','error','-i',str(audio),'-ar','16000',
                                '-ac','1','-b:a','48k',str(encoded)],check=True)
                audio=encoded
            start = time.perf_counter()
            decoded = subprocess.check_output(['node','-e',
                "const a=require(process.argv[2]);a.decode(require('fs').readFileSync(process.argv[1]))"
                ".then(samples=>process.stdout.write(Buffer.from(samples.buffer)))",
                str(audio),'./services/speech/codec/audio' if mp3 else './services/speech/audio'],cwd=ROOT)
            if not decoded:
                raise ValueError('empty decoded audio: '+key)
            stream=rec.create_stream()
            stream.accept_waveform(16000,np.frombuffer(decoded,dtype=np.float32))
            rec.decode_stream(stream)
            observed=stream.result.text.strip()
            results[key] = dict(decoded=len(decoded)>0, sha256=hashlib.sha256(decoded).hexdigest(),
                text=observed, chars=len(text), edits=distance(text,observed),
                decode_asr_ms=round(1000*(time.perf_counter()-start),2))
            if compare:
                pcm=np.frombuffer(decoded,dtype=np.float32)
                variants={'padded':np.pad(pcm,(5600,8800))}
                for name,ratio in [('slower',0.9),('faster',1.1)]:
                    variants[name]=np.interp(np.arange(0,len(pcm),ratio),np.arange(len(pcm)),pcm).astype('float32')
                for name,variant in variants.items():
                    alt=rec.create_stream()
                    alt.accept_waveform(16000,variant)
                    rec.decode_stream(alt)
                    results[key][name]=alt.result.text.strip()
    return results


def score(observed, root):
    sys.path[:0] = [str(root/'.venv/verify41/evolve-v4')]
    from worker import workouts
    from datetime import date
    result = {}
    for key, target, expected in CASES:
        r = observed[key]
        if key=='cancel':
            result[key] = r
            continue
        def extract(item):
            when = date.fromisoformat(item['day'])
            found = workouts(item['text'],when)
            f = found[0] if len(found)==1 and item['kind']==0 else {}
            return [f.get('weight_kg'),f.get('sets'),f.get('reps'),(when-date.fromisoformat(r['today'])).days]
        before, after = extract(r['initial']), extract(r['final'])
        result[key] = {**r,'expected':expected,'fields':before,'corrected':after,
            'processed_edits':distance(target,r['initial']['text']),
            'hits':sum(a==b for a,b in zip(before,expected)),
            'first_error':('asr' if r.get('edits') else 'fields' if before!=expected
                           else 'storage' if not r['saved'] else None)}
    return result


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--out',type=Path,required=True)
    ap.add_argument('--mp3',action='store_true')
    ap.add_argument('--tts',type=Path)
    ap.add_argument('--asr',type=Path)
    ap.add_argument('--replay',type=Path)
    args=ap.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    if args.replay:
        observed=json.loads(args.replay.read_text('utf8'))
        mode='transcript-replay'
    elif args.tts and args.asr:
        observed=recognize(args.tts.resolve(),args.asr.resolve(),args.mp3)
        mode='synthetic-audio'
    else:
        observed={k:dict(text=t) if k!='cancel' else {'cancel':True} for k,t,_ in CASES}
        mode='text-only'
    if mode=='synthetic-audio':
        for v in observed.values():
            if v.get('decoded'):
                v['codec']='mp3-16k-mono-48k' if args.mp3 else 'wav'
    source=args.out/'transcripts.json'
    source.write_text(json.dumps(observed,ensure_ascii=False,indent=2),'utf8')
    events=subprocess.check_output(['node','experiments/v4_2/store.cjs',str(source.resolve())],cwd=ROOT)
    data=score(json.loads(events),ROOT)
    output={'mode':mode,'rows':data}
    (args.out/'speech.json').write_text(json.dumps(output,ensure_ascii=False,indent=2)+'\n','utf8')
    print(mode,[(k,x.get('hits'),x.get('first_error')) for k,x in data.items()])

    for key, _, expected in CASES:
        row = data[key]
        if key == 'cancel':
            assert row['uploads'] == row['writes'] == 0
            continue
        assert row['saved'] and row['corrected'] == expected, key
        if mode == 'text-only':
            assert row['fields'] == expected, key
