"""Tách giọng khỏi nhạc nền trước khi nghe, bằng model UVR chạy qua sherpa-onnx."""

import logging
import wave
from pathlib import Path

from . import config, media, speakers

log = logging.getLogger("subbridge.separate")
MODEL = "UVR_MDXNET_9482.onnx"
RATE = 44100
FULL = 1.2  # model trả giọng nhỏ còn khoảng 0,8 lần, trừ đúng chừng đó thì giọng gốc vẫn còn nghe thấy trong nền
CHUNK, EDGE = 30, 1  # xử lý từng đoạn 30 giây cho đỡ bộ nhớ, kèm 1 giây hai bên để mép không bị méo


def _engine():
    import sherpa_onnx as so

    path = config.data_dir() / "models" / "separation" / MODEL
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        log.info("Đang tải model tách giọng (30 MB)")
        speakers._download(f"{speakers.RELEASES}/source-separation-models/{MODEL}", path)
    model = so.OfflineSourceSeparationModelConfig(uvr=so.OfflineSourceSeparationUvrModelConfig(model=str(path)), num_threads=4)
    engine = so.OfflineSourceSeparation(so.OfflineSourceSeparationConfig(model=model))

    def process(samples):
        """(2, n) -> giọng, mono. Model này trả giọng ở luồng đầu, nhạc ở luồng sau."""
        import numpy

        return numpy.asarray(engine.process(RATE, samples).stems[0].data).mean(axis=0)

    return process


def background(source: Path, out: Path) -> Path:
    """Ghi phần nhạc và tiếng động (đã bỏ giọng nói) ra WAV 44,1 kHz, giữ đúng độ dài."""
    partial = out.with_name("background.part.wav")
    vocals(source, None, partial)
    partial.replace(out)
    return out


def vocals(source: Path, out: Path | None, rest: Path | None = None) -> Path | None:
    """Ghi phần giọng của `source` ra WAV 16 kHz mono. `rest`: ghi thêm phần còn lại sau khi trừ giọng."""
    import numpy

    full, voice = (out or rest).with_name("music.wav"), (out or rest).with_name("voice.wav")
    left_over = None
    try:
        media.extract_audio(source, full, RATE, 2)
        process = _engine()
        with wave.open(str(full), "rb") as reader, wave.open(str(voice), "wb") as writer:
            writer.setparams((1, 2, RATE, 0, "NONE", ""))
            total = reader.getnframes()
            if rest:
                left_over = wave.open(str(rest), "wb")
                left_over.setparams((1, 2, RATE, 0, "NONE", ""))
            for start in range(0, total, CHUNK * RATE):
                first = max(0, start - EDGE * RATE)
                last = min(total, start + (CHUNK + EDGE) * RATE)
                reader.setpos(first)
                samples = numpy.frombuffer(reader.readframes(last - first), numpy.int16).reshape(-1, 2).T
                heard = process(numpy.ascontiguousarray(samples, numpy.float32) / 32768)
                size = min(CHUNK * RATE, total - start)
                part = heard[start - first:start - first + size]
                part = numpy.pad(part, (0, size - len(part)))  # giữ đúng độ dài để mốc thời gian không trôi
                writer.writeframes((numpy.clip(part, -1, 1) * 32767).astype(numpy.int16).tobytes())
                if left_over:
                    heard_all = samples[:, start - first:start - first + size].astype(numpy.float32).mean(axis=0) / 32768
                    left_over.writeframes((numpy.clip(heard_all - FULL * part, -1, 1) * 32767).astype(numpy.int16).tobytes())
                log.info("Đang tách giọng khỏi nhạc %s%%", int(100 * (start + size) / total))
        return media.extract_audio(voice, out) if out else None
    finally:
        if left_over:
            left_over.close()
        full.unlink(missing_ok=True)
        voice.unlink(missing_ok=True)
