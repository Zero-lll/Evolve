from pathlib import Path
import zipfile
import argparse
import json
root = Path(__file__).resolve().parents[2]
stage = root/'.venv/asr9'
parser=argparse.ArgumentParser()
parser.add_argument('--engine',choices=['paraformer','senseVoice'],default='paraformer')
parser.add_argument('--model-dir',type=Path)
parser.add_argument('--output',type=Path,default=stage/'asr.zip')
args=parser.parse_args()
name=('sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17' if args.engine=='senseVoice'
      else 'sherpa-onnx-paraformer-zh-small-2024-03-09')
model=args.model_dir or root/'.venv/models'/name
if model.name!=name or not all((model/f).is_file() for f in ('model.int8.onnx','tokens.txt')):
    parser.error('Missing or mismatched local model directory: '+name)
args.output.parent.mkdir(exist_ok=True,parents=True)
with zipfile.ZipFile(args.output,'w',zipfile.ZIP_DEFLATED,compresslevel=3) as z:
    z.writestr('engine.json',json.dumps(dict(engine=args.engine)))
    for pkg in ('sherpa-onnx-node','sherpa-onnx-linux-x64'):
        for p in (stage/'node_modules'/pkg).iterdir():
            if p.suffix in ('.js','.so','.node','.json'):
                z.write(p,p.relative_to(stage).as_posix())
    for f in ('model.int8.onnx','tokens.txt'):
        z.write(model/f,f)
    for f in ('audio.js','index.js'):
        z.write(root/'services/speech'/f,f)
    codec=root/'.venv/asrCodec'
    for p in (codec/'node_modules').rglob('*'):
        if p.is_file() and not p.name.endswith('.map'):
            z.write(p,p.relative_to(codec).as_posix())
print(args.output.stat().st_size)
