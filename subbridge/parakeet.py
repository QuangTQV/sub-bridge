"""Parakeet v3 (NVIDIA) qua sherpa-onnx: nghe nhanh, chỉ 25 thứ tiếng châu Âu. Dùng làm model nghe hoặc để kiểm chéo Whisper."""

import logging
import tarfile

from . import config, evaluate, speakers, stop

log = logging.getLogger("subbridge.parakeet")
NAME = "parakeet-v3"
FOLDER = "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8"
LANGUAGES = set("bg hr cs da nl en et fi fr de el hu it lv lt mt pl pt ro sk sl es sv ru uk".split())
RATE = 16000
SAME = 0.5  # hai model trùng nhau ít hơn mức này thì dòng đó đáng nghe lại


def knows(language: str) -> bool:
    return language.split("-")[0].lower() in LANGUAGES


def _model():
    import sherpa_onnx

    folder = config.data_dir() / "models" / FOLDER
    if not (folder / "tokens.txt").exists():
        log.info("Đang tải model Parakeet (460 MB, chỉ lần đầu)")
        folder.parent.mkdir(parents=True, exist_ok=True)
        archive = folder.with_name("parakeet.tar.bz2")
        speakers._download(f"{speakers.RELEASES}/asr-models/{FOLDER}.tar.bz2", archive)
        with tarfile.open(archive) as bundle:
            bundle.extractall(folder.parent, filter="data")
        archive.unlink()
    return sherpa_onnx.OfflineRecognizer.from_transducer(
        **{part: str(folder / f"{part}.int8.onnx") for part in ("encoder", "decoder", "joiner")},
        tokens=str(folder / "tokens.txt"), num_threads=4, model_type="nemo_transducer")


def _listen(model, sound):
    stream = model.create_stream()
    stream.accept_waveform(RATE, sound)
    model.decode_stream(stream)
    return stream.result


def words(result, start: float, length: float) -> list:
    """Ghép mẩu chữ thành từ: [chữ, bắt đầu, kết thúc, người nói, độ tin]."""
    out: list = []
    times = list(result.timestamps)
    for i, (token, at) in enumerate(zip(result.tokens, times)):
        following = times[i + 1] if i + 1 < len(times) else length
        end = min(following, at + 0.4)  # mẩu chữ chỉ có mốc đầu; quãng lặng phía sau không thuộc về nó
        if token.startswith((" ", "▁")) or not out:
            out.append([" " + token.lstrip(" ▁"), start + at, start + end, None, None])
        else:
            out[-1][0] += token
            out[-1][2] = start + end
    return [[w[0], round(w[1], 3), round(w[2], 3), *w[3:]] for w in out if w[0].strip()]


def hear(parts: list[tuple[float, float]], load) -> list:
    """Các từ trong cả file. load(đầu, cuối) trả mảng số, để phim dài không chiếm bộ nhớ."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    from .transcribe import level

    model, out = _model(), []
    for start, end in parts:
        sound = level(load(start, end))
        # Ngưỡng thấp và lề rộng để không cắt mất đầu, cuối câu.
        for piece in get_speech_timestamps(sound, VadOptions(threshold=0.35, min_silence_duration_ms=500, speech_pad_ms=300,
                                                             max_speech_duration_s=25)):
            stop.check()
            a, b = piece["start"], piece["end"]
            out += words(_listen(model, sound[a:b]), start + a / RATE, (b - a) / RATE)
        log.info("Đang nghe %s%%", min(100, int(100 * end / (parts[-1][1] or 1))))
    return out


def disagree(sound, cues: list[dict]) -> set[int]:
    """Các dòng mà Parakeet nghe ra khác hẳn. Hai model khác nhau hiếm khi cùng nghe nhầm một kiểu."""
    from .transcribe import level

    model, out = _model(), set()
    for i, cue in enumerate(cues):
        stop.check()
        said = evaluate.tokens(cue["text"])
        piece = sound[max(0, int((cue["start"] - 0.4) * RATE)):int((cue["end"] + 0.4) * RATE)]
        if said and len(piece) > RATE // 4:
            heard = set(evaluate.tokens(_listen(model, level(piece)).text))
            if sum(w in heard for w in said) < SAME * len(said):
                out.add(i)
    return out
