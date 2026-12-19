from pathlib import Path
import zipfile
root = Path(__file__).resolve().parents[3]
stage = root/'.venv/asr9'
model = root/'.venv/models/sherpa-onnx-paraformer-zh-small-2024-03-09'
with zipfile.ZipFile(stage/'asr.zip','w',zipfile.ZIP_DEFLATED,compresslevel=3) as z:
    for pkg in ('sherpa-onnx-node','sherpa-onnx-linux-x64'):
        for p in (stage/'node_modules'/pkg).iterdir():
            if p.suffix in ('.js','.so','.node','.json'):
                z.write(p,p.relative_to(stage).as_posix())
    for f in ('model.int8.onnx','tokens.txt'):
        z.write(model/f,f)
    for f in ('audio.js','index.js'):
        z.write(Path(__file__).with_name(f),f)
    codec=root/'.venv/asrCodec'
    for p in (codec/'node_modules').rglob('*'):
        if p.is_file() and not p.name.endswith('.map'):
            z.write(p,p.relative_to(codec).as_posix())
print((stage/'asr.zip').stat().st_size)
