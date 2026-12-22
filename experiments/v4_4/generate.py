"""Generate local MP3s only. New output directory required, never overwrite a pair."""
from pathlib import Path
from contextlib import chdir
import hashlib
import sys
import subprocess
import json
import numpy as np
import sherpa_onnx as so
from imageio_ffmpeg import get_ffmpeg_exe

here = Path(__file__).resolve().parent
out = Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=False)
aishell = len(sys.argv)>3 and sys.argv[3]=='aishell'
with chdir(sys.argv[2]):
    tts = so.OfflineTts(so.OfflineTtsConfig(model=so.OfflineTtsModelConfig(
        vits=so.OfflineTtsVitsModelConfig(model='vits-aishell3.int8.onnx' if aishell else 'model.onnx', tokens='tokens.txt',
            lexicon='lexicon.txt',noise_scale=.48,noise_scale_w=.54),num_threads=3),
        rule_fsts='new_heteronym.fst'))
dev=json.loads((here.parent/'v4_3/voice-audit.json').read_text('utf8'))
groups=([('aishell',json.loads((here/'validation.json').read_text('utf8')))] if aishell else
        [('dev',[x for x in dev if x[0]!='cancel']),('held',json.loads((here/'held.json').read_text('utf8')))])
for name,rows in groups:
    hashes={}
    for i,(group,text,*_) in enumerate(rows):
        audio=tts.generate(text,sid=(i*7)%174 if aishell else 0,speed=[.9,1,.96,1.05][i%4])
        pcm=np.asarray(audio.samples,dtype=np.float32)
        if group=='noise':
            pcm+=np.random.default_rng(440+i).normal(0,pcm.std()/3,len(pcm))
        wav=out/f'{name}{i}.wav'
        so.write_wave(str(wav),pcm,audio.sample_rate)
        mp3=wav.with_suffix('.mp3')
        subprocess.run([get_ffmpeg_exe(),'-v','error','-i',str(wav),'-ar','16000',
                        '-ac','1','-b:a','48k',str(mp3)],check=True)
        hashes[mp3.name]=hashlib.sha256(mp3.read_bytes()).hexdigest()
        wav.unlink()
    (out/(name+'.json')).write_text(json.dumps(hashes,indent=2),'utf8')
    print(name,len(hashes),flush=True)
