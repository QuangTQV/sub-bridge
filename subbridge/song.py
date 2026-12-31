"""Nhận ra dòng chỉ có nhạc hoặc tiếng hát bằng model phân loại âm thanh nhỏ (CED-tiny qua sherpa-onnx)."""

import logging
import tarfile

from . import config, speakers, stop

log = logging.getLogger("subbridge.song")
FOLDER = "sherpa-onnx-ced-tiny-audio-tagging-2024-04-19"
RATE = 16000
AROUND = 6.0  # model cần nghe chừng này giây mới phân biệt chắc
MUSIC, SPEECH = 0.5, 0.3


def _model():
    import sherpa_onnx as so

    folder = config.data_dir() / "models" / FOLDER
    if not (folder / "model.int8.onnx").exists():
        log.info("Đang tải model nhận nhạc (28 MB, chỉ lần đầu)")
        folder.parent.mkdir(parents=True, exist_ok=True)
        archive = folder.with_name("song.tar.bz2")
        speakers._download(f"{speakers.RELEASES}/audio-tagging-models/{FOLDER}.tar.bz2", archive)
        with tarfile.open(archive) as bundle:
            bundle.extractall(folder.parent, filter="data")
        archive.unlink()
    return so.AudioTagging(so.AudioTaggingConfig(
        model=so.AudioTaggingModelConfig(ced=str(folder / "model.int8.onnx"), num_threads=2),
        labels=str(folder / "class_labels_indices.csv"), top_k=20))


def sung(sound, cues: list[dict]) -> set[int]:
    """Các dòng mà chỗ đó nghe như nhạc, gần như không có tiếng nói."""
    model, out = _model(), set()
    for i, cue in enumerate(cues):
        stop.check()
        middle = (cue["start"] + cue["end"]) / 2
        half = max(AROUND, cue["end"] - cue["start"]) / 2
        piece = sound[max(0, int((middle - half) * RATE)):int((middle + half) * RATE)]
        if len(piece) < RATE:
            continue
        stream = model.create_stream()
        stream.accept_waveform(RATE, piece)
        found = {e.name: e.prob for e in model.compute(stream)}
        if max(found.get("Music", 0), found.get("Singing", 0)) >= MUSIC and found.get("Speech", 0) < SPEECH:
            out.add(i)
    return out
