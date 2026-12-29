"""Nhận diện lời nói bằng faster-whisper, trả mốc thời gian từng từ."""

import logging
import wave
from pathlib import Path

from . import config

log = logging.getLogger("subbridge.transcribe")


def load_wav(path: Path):
    """WAV 16 kHz mono do ffmpeg tách ra. Đưa mảng số cho model để không phụ thuộc bộ giải mã của thư viện."""
    import numpy

    with wave.open(str(path), "rb") as handle:
        frames = handle.readframes(handle.getnframes())
    return numpy.frombuffer(frames, numpy.int16).astype(numpy.float32) / 32768


def transcribe(audio: Path, language: str = "", duration: float = 0) -> dict:
    """{language, words: [[chữ, bắt đầu, kết thúc]]}. Chữ giữ nguyên khoảng trắng đầu như model trả về."""
    from faster_whisper import WhisperModel

    name = config.get("WHISPER_MODEL", "large-v3-turbo")
    log.info("Đang nạp model %s (lần đầu phải tải về)", name)
    model = WhisperModel(name, device=config.get("WHISPER_DEVICE", "auto"),
                         compute_type=config.get("WHISPER_COMPUTE", "int8"), download_root=str(config.data_dir() / "models"))
    segments, info = model.transcribe(load_wav(audio), language=language or None, word_timestamps=True, vad_filter=True,
                                      beam_size=5, condition_on_previous_text=False,
                                      initial_prompt=config.get("WHISPER_PROMPT") or None)
    words, shown = [], -10
    for segment in segments:
        words += [[w.word, round(w.start, 3), round(w.end, 3)] for w in segment.words or []]
        percent = int(100 * segment.end / (duration or info.duration or 1))
        if percent >= shown + 10:
            shown = percent
            log.info("Đang nghe %s%%", min(100, percent))
    return {"language": info.language, "words": words}
