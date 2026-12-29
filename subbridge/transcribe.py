"""Nhận diện lời nói bằng faster-whisper, trả mốc thời gian từng từ."""

import logging
import wave
from pathlib import Path

from . import config

log = logging.getLogger("subbridge.transcribe")
RATE = 16000
LONG_WORD = 1.2  # máy hay kéo dài một từ để phủ lên câu nó bỏ sót, nên phần dài hơn mức này không tính là đã nghe
HOLE = 2.0  # đoạn có tiếng nói dài hơn mức này (giây) mà không ra chữ nào thì nghe lại


def load_wav(path: Path):
    """WAV 16 kHz mono do ffmpeg tách ra. Đưa mảng số cho model để không phụ thuộc bộ giải mã của thư viện."""
    import numpy

    with wave.open(str(path), "rb") as handle:
        frames = handle.readframes(handle.getnframes())
    return numpy.frombuffer(frames, numpy.int16).astype(numpy.float32) / 32768


def model_name(language: str = "") -> str:
    """Biết trước tiếng gốc thì dùng được model riêng cho tiếng đó, ví dụ WHISPER_MODEL_VI."""
    special = config.get(f"WHISPER_MODEL_{language.split('-')[0].upper()}") if language else ""
    return special or config.get("WHISPER_MODEL", "large-v3-turbo")


def transcribe(audio: Path, language: str = "", duration: float = 0) -> dict:
    """{language, words: [[chữ, bắt đầu, kết thúc, người nói (chưa biết), độ tin]]}.
    Chữ giữ nguyên khoảng trắng đầu như model trả về."""
    from faster_whisper import WhisperModel

    name = model_name(language)
    log.info("Đang nạp model %s (lần đầu phải tải về)", name)
    model = WhisperModel(name, device=config.get("WHISPER_DEVICE", "auto"),
                         compute_type=config.get("WHISPER_COMPUTE", "int8"), download_root=str(config.data_dir() / "models"))
    sound = load_wav(audio)
    options = dict(word_timestamps=True, vad_filter=True, beam_size=5, condition_on_previous_text=False,
                   initial_prompt=config.get("WHISPER_PROMPT") or None)
    segments, info = model.transcribe(sound, language=language or None, **options)
    words, shown = [], -10
    for segment in segments:
        words += _words(segment)
        percent = int(100 * segment.end / (duration or info.duration or 1))
        if percent >= shown + 10:
            shown = percent
            log.info("Đang nghe %s%%", min(100, percent))
    even = level(sound)
    missed = holes(_speech(even), words)
    if missed:
        log.info("Nghe lại %s đoạn có tiếng nói mà chưa ra chữ", len(missed))
        for start, end in missed:
            again, _ = model.transcribe(even[int(start * RATE):int(end * RATE)], language=info.language, **options)
            found = [w for segment in again for w in _words(segment, start)]
            # Chỉ nhận phần rơi vào chỗ hổng, không chép trùng chữ đã có hai bên.
            found = [w for w in found if not any(a[1] < w[2] and w[1] < min(a[2], a[1] + LONG_WORD) for a in words)]
            for a in words:
                a[2] = min([a[2], *(w[1] for w in found if a[1] < w[1] < a[2])])
            words += found
        words.sort(key=lambda w: w[1])
    return {"language": info.language, "words": words}


def _words(segment, shift: float = 0) -> list:
    out = [[w.word, round(float(w.start) + shift, 3), round(float(w.end) + shift, 3), None, round(float(w.probability), 3)]
           for w in segment.words or []]
    # Tiếng có cách từ mà từ đầu đoạn thiếu khoảng trắng thì sẽ dính vào đoạn trước.
    if sum(w[0].startswith(" ") for w in out) * 2 > len(out) and not out[0][0].startswith(" "):
        out[0][0] = " " + out[0][0]
    return out


def level(sound):
    """San bằng âm lượng từng đoạn: câu nói nhỏ đứng cạnh câu to hay bị cả bộ dò tiếng nói lẫn máy nghe bỏ qua."""
    import numpy

    block = RATE // 2
    count = -(-len(sound) // block)
    if count < 2:
        return sound
    peaks = numpy.abs(numpy.pad(sound, (0, count * block - len(sound)))).reshape(count, block).max(axis=1)
    around = numpy.lib.stride_tricks.sliding_window_view(numpy.pad(peaks, 3, mode="edge"), 7).max(axis=1)
    gain = numpy.clip(0.5 / numpy.maximum(around, 1e-6), 1, 30)  # có trần để không khuếch đại tiếng ồn nền thành lời
    at = numpy.arange(len(sound), dtype=numpy.float32) / block - 0.5
    return numpy.clip(sound * numpy.interp(at, numpy.arange(count), gain).astype(numpy.float32), -1, 1)


def _speech(sound) -> list[tuple[float, float]]:
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    found = get_speech_timestamps(sound, VadOptions(min_silence_duration_ms=500, speech_pad_ms=100))
    return [(s["start"] / RATE, s["end"] / RATE) for s in found]


def holes(spoken: list[tuple[float, float]], words: list) -> list[tuple[float, float]]:
    """Các khoảng có tiếng nói nhưng không có từ nào: model thỉnh thoảng bỏ hẳn một câu mà không báo."""
    out = []
    for start, end in spoken:
        at = start
        for a, b in sorted((w[1], min(w[2], w[1] + LONG_WORD)) for w in words if w[2] > start and w[1] < end):
            if a - at >= HOLE:
                out.append((at, a))
            at = max(at, b)
        if end - at >= HOLE:
            out.append((at, end))
    return out
