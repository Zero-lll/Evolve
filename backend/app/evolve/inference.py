"""Optional CPU-only inference. Never pass personal text or audio to a remote fallback."""

import asyncio
import io
import logging
import threading
import wave
from functools import lru_cache
from pathlib import Path

from app.config import settings

_logger = logging.getLogger(__name__)
_inference = threading.Lock()
MAX_AUDIO_SECONDS = 30
MAX_AUDIO_BYTES = MAX_AUDIO_SECONDS * 16000 * 2 + 4096


@lru_cache(maxsize=1)
def _encoder(root: str):
    import onnxruntime as ort
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(str(Path(root) / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=160)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    return tokenizer, ort.InferenceSession(
        str(Path(root) / "zh.onnx"), options, providers=["CPUExecutionProvider"]
    )


def _encode(root: str, text: str):
    import numpy as np

    with _inference:
        tokenizer, model = _encoder(root)
        ids = np.array([tokenizer.encode(text).ids], dtype=np.int64)
        output = model.run(
            None,
            {
                "input_ids": ids,
                "attention_mask": np.ones_like(ids),
                "token_type_ids": np.zeros_like(ids),
            },
        )[0][0, 0]
        return (output / np.linalg.norm(output)).tolist()


async def embed(text: str):
    if settings.EVOLVE_MODELS:
        try:
            return await asyncio.to_thread(_encode, settings.EVOLVE_MODELS, text)
        except Exception as exc:  # noqa: BLE001 - optional native engines have distinct exception types
            _logger.warning(
                "Local embedding unavailable (%s), structured recall only",
                type(exc).__name__,
            )
    return None


@lru_cache(maxsize=1)
def _recognizer(root: str):
    import sherpa_onnx

    folder = Path(root) / "sherpa-onnx-paraformer-zh-small-2024-03-09"
    if not root or not all(
        (folder / f).is_file() for f in ("model.int8.onnx", "tokens.txt")
    ):
        raise RuntimeError("ASR unavailable")
    return sherpa_onnx.OfflineRecognizer.from_paraformer(
        paraformer=str(folder / "model.int8.onnx"),
        tokens=str(folder / "tokens.txt"),
        num_threads=2,
        provider="cpu",
    )


def transcribe(data: bytes) -> str:
    import numpy as np

    try:
        with wave.open(io.BytesIO(data), "rb") as audio:
            frames = audio.getnframes()
            if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) != (
                1,
                2,
                16000,
            ) or not 1600 <= frames <= 16000 * MAX_AUDIO_SECONDS:
                raise ValueError
            raw = audio.readframes(frames)
            if len(raw) != frames * 2:
                raise ValueError
    except (EOFError, wave.Error, ValueError):
        raise ValueError("需要 0.1–30 秒的单声道 16 kHz 16 位 PCM WAV") from None
    samples = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768
    if np.max(np.abs(samples)) < 0.003:
        return ""
    with _inference:
        model = _recognizer(settings.EVOLVE_MODELS)
        stream = model.create_stream()
        stream.accept_waveform(16000, samples)
        model.decode_stream(stream)
        return stream.result.text.strip()
