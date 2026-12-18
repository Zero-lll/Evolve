"""Install fixed local inference assets. No user data or credentials are sent."""

import hashlib
import shutil
import tarfile
import tempfile
from pathlib import Path
from urllib.request import urlopen

MODELS = Path(__file__).resolve().parents[1] / ".venv" / "models"
BASE = "https://huggingface.co/Xenova/bge-small-zh-v1.5/resolve/main/"
ASR = "sherpa-onnx-paraformer-zh-small-2024-03-09"
RELEASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
FILES = [
    (
        "zh.onnx",
        BASE + "onnx/model_quantized.onnx",
        "15b717c382bcb518ba457b93ea6850ede7f4f1cd8937454aa06972366cd19bcc",
    ),
    (
        "tokenizer.json",
        BASE + "tokenizer.json",
        "48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26",
    ),
    (
        "asr.tar.bz2",
        RELEASE + ASR + ".tar.bz2",
        "da92b3db5218c5be53aad53e57d1b6e63e7fc98a0e054fbdd6dbe18e9c6b1450",
    ),
]


def main():
    MODELS.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=MODELS) as tmp:
        for name, url, digest in FILES:
            target = MODELS / name
            path = target if target.exists() else Path(tmp) / name
            if not path.exists():
                with urlopen(url, timeout=90) as response, path.open("wb") as output:
                    shutil.copyfileobj(response, output)
            with path.open("rb") as source:
                if hashlib.file_digest(source, "sha256").hexdigest() != digest:
                    raise ValueError(f"Unexpected hash for {name}, check upstream asset before use")
            if path != target:
                path.rename(target)
        with tarfile.open(MODELS / "asr.tar.bz2") as archive:
            for file in ("tokens.txt", "model.int8.onnx", "test_wavs/0.wav"):
                member = archive.getmember(f"{ASR}/{file}")
                if not member.isfile():
                    raise ValueError(file)
                archive.extract(member, MODELS, filter="data")
    print(MODELS)


if __name__ == "__main__":
    main()
