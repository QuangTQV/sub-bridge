"""Nhận diện lời nói bằng faster-whisper, trả mốc thời gian từng từ."""

import logging
import wave
from pathlib import Path

from . import config, evaluate, intel, parakeet, segment as cutter, separate, stop

log = logging.getLogger("subbridge.transcribe")
RATE = 16000
DEFAULT = "large-v3-turbo"
GLUE = 0.8  # quãng lặng giữa các khoảng ghép lại để nghe một lượt
GUESS = 0.4  # độ tin trung bình thấp hơn mức này thì coi như đoán bừa
LONG_WORD = 1.2  # máy hay kéo dài một từ để phủ lên câu nó bỏ sót, nên phần dài hơn mức này không tính là đã nghe
PART = 600  # nghe từng đoạn chừng này giây: phim dài không ngốn bộ nhớ, và đứt giữa chừng thì làm tiếp được
NOISY = 1.5  # khoảng ồn dài hơn mức này mà không ra chữ thì tách giọng ra xem có lời bị che không
HOLE = 2.0  # đoạn có tiếng nói dài hơn mức này (giây) mà không ra chữ nào thì nghe lại


def load_wav(path: Path, start: float = 0, end: float | None = None):
    """WAV 16 kHz mono do ffmpeg tách ra. Đưa mảng số cho model để không phụ thuộc bộ giải mã của thư viện."""
    import numpy

    with wave.open(str(path), "rb") as handle:
        total = handle.getnframes()
        first = min(total, int(start * RATE))
        handle.setpos(first)
        frames = handle.readframes((total if end is None else min(total, int(end * RATE))) - first)
    return numpy.frombuffer(frames, numpy.int16).astype(numpy.float32) / 32768


def model_name(language: str = "") -> str:
    """Biết trước tiếng gốc thì dùng được model riêng cho tiếng đó, ví dụ WHISPER_MODEL_VI."""
    special = config.get(f"WHISPER_MODEL_{language.split('-')[0].upper()}") if language else ""
    name = special or config.get("WHISPER_MODEL", DEFAULT)
    if name == parakeet.NAME and not parakeet.knows(language):  # chưa biết tiếng gì, hoặc tiếng nó không nghe được
        return DEFAULT
    return name


def parts(audio: Path) -> list[tuple[float, float]]:
    """Chia file thành từng đoạn khoảng PART giây, cắt ở chỗ yên nhất gần mốc để không cắt ngang câu nói."""
    import numpy

    with wave.open(str(audio), "rb") as handle:
        total = handle.getnframes() / RATE
    out, start, around, block = [], 0.0, PART / 10, RATE // 4
    while total - start > PART * 1.25:
        first = start + PART - around
        sound = load_wav(audio, first, first + around * 2)
        loud = numpy.abs(sound[:len(sound) // block * block]).reshape(-1, block).mean(axis=1)
        loud = numpy.convolve(loud, numpy.ones(3), "valid")  # yên suốt 0,75 giây, không chỉ một kẽ giữa hai từ
        cut = round(first + (int(loud.argmin()) + 1.5) * block / RATE, 3)
        out.append((start, cut))
        start = cut
    return [*out, (start, total)]


def transcribe(audio: Path, language: str = "", duration: float = 0, saved: dict | None = None, keep=None,
               source: Path | None = None) -> dict:
    """{language, words: [[chữ, bắt đầu, kết thúc, người nói (chưa biết), độ tin]]}.
    Chữ giữ nguyên khoảng trắng đầu như model trả về. keep(dở dang) được gọi sau mỗi đoạn; đưa lại qua `saved` để làm tiếp.
    source: file gốc, để tìm lời bị nhạc và tiếng động che; bỏ trống thì không tìm."""
    name = model_name(language)
    log.info("Đang nạp model %s (lần đầu phải tải về)", name)
    if name == parakeet.NAME:
        return {"language": language, "words": parakeet.hear(parts(audio), lambda start, end: load_wav(audio, start, end))}
    model = intel.whisper(name, device=config.get("WHISPER_DEVICE", "auto"),
                          compute_type=config.get("WHISPER_COMPUTE", "int8"), download_root=str(config.data_dir() / "models"))
    pieces = parts(audio)
    done = dict(saved or {"language": "", "words": [], "done": 0})
    for start, end in pieces:
        if end <= done["done"]:
            continue
        # Chưa nghe ra lời nào thì chưa tin tiếng đã đoán: đoạn đầu phim thường chỉ có nhạc.
        known = language or (done["language"] if done["words"] else "")
        sound = load_wav(audio, start, end)
        words, heard = _hear(model, sound, known, start, pieces[-1][1])
        words = cutter.rejoin(words)  # chữ đứng lạc chỗ sẽ che mất khoảng trống cần tìm lời
        if source and (loud := noisy(sound, words)):
            log.info("Có %s giây ồn mà chưa ra chữ, đang tìm lời bị che", round(sum(b - a for a, b in loud)))
            buried = separate.spoken(source, [(a + start, b + start) for a, b in loud])
            if buried:
                words, heard = _listen(model, sound, [(a - start, b - start) for a, b, _ in buried], words,
                                       known or (heard if words else ""), heard, [voice for _, _, voice in buried])
        done = {"language": language or (done["language"] if done["words"] else heard),
                "words": done["words"] + [[w[0], round(w[1] + start, 3), round(w[2] + start, 3), *w[3:]] for w in words], "done": end}
        if keep and end < pieces[-1][1]:
            keep(done)
    return {"language": done["language"], "words": done["words"]}


def _hear(model, sound, language: str, offset: float, total: float) -> tuple[list, str]:
    """(các từ, tiếng nhận ra) của một đoạn; mốc giờ tính từ đầu đoạn."""
    options = dict(word_timestamps=True, vad_filter=True, beam_size=5, condition_on_previous_text=False,
                   initial_prompt=config.get("WHISPER_PROMPT") or None)
    # Không chắc tiếng gì thì hỏi thêm vài đoạn nữa thay vì tin 30 giây đầu.
    segments, info = model.transcribe(sound, language=language or None, language_detection_segments=4, **options)
    words, shown = [], -10
    for segment in segments:
        stop.check()
        words += _words(segment)
        percent = int(100 * (offset + segment.end) / (total or 1))
        if percent >= shown + 10:
            shown = percent
            log.info("Đang nghe %s%%", min(100, percent))
    missed = holes(_speech(level(sound)), words)
    if missed:
        log.info("Nghe lại %s đoạn có tiếng nói mà chưa ra chữ", len(missed))
        words, _ = _listen(model, sound, missed, words, info.language, info.language)
    return words, info.language


def _listen(model, sound, regions: list[tuple[float, float]], words: list, language: str, guess: str,
            voices: list | None = None) -> tuple[list, str]:
    """Nghe lại đúng các khoảng này và chèn chữ mới vào chỗ hổng. voices: giọng đã tách của từng khoảng để nghe đối chứng;
    lời thật thì hai lần nghe ra giống nhau, còn câu máy tự bịa trên nền nhạc thì không."""
    even = level(sound)
    found, info = _packed(model, [even[int(a * RATE):int(b * RATE)] for a, b in regions], regions, language)
    if voices and found:
        second, _ = _packed(model, [level(v) for v in voices], regions, language or info.language)
        found = {i: group for i, group in found.items() if _agree(group, [w for k in (i - 1, i, i + 1) for w in second.get(k, [])])}
    fresh = []
    for group in found.values():
        if sum(w[4] for w in group) / len(group) < GUESS:
            continue  # nghe ra mà gần như đoán bừa thì thà bỏ trống
        # Chỉ nhận phần rơi vào chỗ hổng, không chép trùng chữ đã có hai bên.
        fresh += [w for w in group if not any(a[1] < w[2] and w[1] < min(a[2], a[1] + LONG_WORD) for a in words)]
    words = [list(w) for w in words]
    for a in words:
        a[2] = min([a[2], *(w[1] for w in fresh if a[1] < w[1] < a[2])])
    return sorted(words + fresh, key=lambda w: w[1]), info.language if fresh else guess


def _agree(first: list, second: list) -> bool:
    """Ít nhất nửa số từ của lần nghe đầu cũng có trong lần nghe thứ hai."""
    a, b = (evaluate.tokens("".join(w[0] for w in group)) for group in (first, second))
    return bool(a) and sum(t in b for t in a) * 2 >= len(a)


def _packed(model, sounds: list, regions: list[tuple[float, float]], language: str) -> tuple[dict[int, list], object]:
    """{thứ tự khoảng: các từ}. Các khoảng được ghép sát nhau, cách một quãng lặng, vì máy nghe tốn công như nhau
    cho 1 giây hay 30 giây."""
    import numpy

    quiet = numpy.zeros(int(GLUE * RATE), numpy.float32)
    pieces, places, at = [], [], 0.0
    for piece, (start, end) in zip(sounds, regions):
        places.append((at, start, end))
        pieces += [piece, quiet]
        at += (len(piece) + len(quiet)) / RATE
    # Đã biết chắc các khoảng này có lời nên không để bộ dò tiếng nói loại đi lần nữa.
    segments, info = model.transcribe(numpy.concatenate(pieces), language=language or None, word_timestamps=True, vad_filter=False,
                                      beam_size=5, condition_on_previous_text=False, initial_prompt=config.get("WHISPER_PROMPT") or None)
    found: dict[int, list] = {}
    for word in (w for segment in segments for w in _words(segment)):
        # Mốc đầu của từ hay bị kéo lùi vào quãng lặng phía trước, mốc cuối đáng tin hơn.
        index = max(i for i, place in enumerate(places) if i == 0 or place[0] < word[2] - 0.05)
        at, start, end = places[index]
        word[1], word[2] = (round(min(end, max(start, t - at + start)), 3) for t in word[1:3])
        found.setdefault(index, []).append(word)
    return found, info


def noisy(sound, words: list) -> list[tuple[float, float]]:
    """Các khoảng không ra chữ nào mà vẫn ồn gần bằng lúc có người nói. Im lặng thật thì bỏ qua cho nhanh."""
    import numpy

    block = RATE // 2
    loud = numpy.sqrt((sound[:len(sound) // block * block].reshape(-1, block) ** 2).mean(axis=1))
    covered = numpy.zeros(len(loud), bool)
    for w in words:
        covered[int(w[1] * 2):int(min(w[2], w[1] + LONG_WORD) * 2) + 1] = True
    enough = max(0.003, 0.1 * float(numpy.median(loud[covered]))) if covered.any() else 0.003
    out, at = [], 0.0
    for a, b in [*sorted((w[1], min(w[2], w[1] + LONG_WORD)) for w in words), (len(sound) / RATE,) * 2]:
        if a - at >= NOISY and (loud[int(at * 2):int(a * 2) + 1] > enough).mean() > 0.3:
            out.append((at, a))
        at = max(at, b)
    return out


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
