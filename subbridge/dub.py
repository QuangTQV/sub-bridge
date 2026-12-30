"""Lồng tiếng bản dịch: gộp phụ đề thành câu nói, tạo giọng, xếp vừa khung thời gian, trộn với tiếng gốc."""

import asyncio
import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import time
import wave
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import httpx

from . import config, media, stop
from .segment import sentence_end

log = logging.getLogger("subbridge.dub")
RATE = 44100
JOIN = 0.6       # nghỉ ngắn hơn mức này trong cùng một câu thì đọc liền
LONGEST = 12.0   # một lần đọc không dài quá (giây)
FASTEST = 1.4    # tăng tốc quá mức này nghe rất gượng
GAP = 0.08
PITCHES = ("1", "1.13", "0.9", "1.22")  # nhiều người chung một giọng thì đổi cao độ cho khác nhau
# Mã ngôn ngữ chung chung thì chọn vùng phổ biến.
REGIONS = {"en": "en-US", "zh": "zh-CN", "pt": "pt-BR", "es": "es-ES", "fr": "fr-FR", "de": "de-DE", "ar": "ar-EG", "bn": "bn-BD",
           "ta": "ta-IN", "ur": "ur-PK", "nl": "nl-NL", "sw": "sw-KE", "it": "it-IT", "ko": "ko-KR"}


def utterances(cues: list[dict], lines: list[str]) -> list[dict]:
    """Gộp các phụ đề liền nhau của cùng một người thành từng câu nói trọn vẹn để giọng đọc không bị vụn."""
    out: list[dict] = []
    for cue, line in zip(cues, lines):
        if not any(c.isalnum() for c in line):
            continue
        last = out[-1] if out else None
        if (last and last["who"] == cue.get("speaker") and cue["start"] - last["end"] < JOIN
                and not sentence_end(last["text"].split()[-1]) and cue["end"] - last["start"] <= LONGEST):
            last["text"] += " " + line
            last["end"] = cue["end"]
        else:
            out.append({"start": cue["start"], "end": cue["end"], "text": line, "who": cue.get("speaker")})
    return out


def schedule(starts: list[float], sizes: list[float], total: float) -> list[tuple[float, float]]:
    """[(lúc bắt đầu, tốc độ)]. Không câu nào đè lên câu nào hay bị cắt; câu dài lấn sang khoảng nghỉ sau nó."""
    latest = [total] * len(sizes)  # hạn chót để phần còn lại vẫn kịp đọc trước khi hết video
    for i in range(len(sizes) - 2, -1, -1):
        latest[i] = latest[i + 1] - sizes[i + 1] / FASTEST - GAP
    plan, cursor = [], 0.0
    for i, size in enumerate(sizes):
        begin = max(cursor, min(starts[i], latest[i] - size / FASTEST))
        until = min(latest[i], starts[i + 1] - GAP if i + 1 < len(starts) else total)
        speed = min(FASTEST, max(1.0, size / max(0.1, until - begin)))
        plan.append((begin, speed))
        cursor = begin + size / speed + GAP
    return plan


# --- giọng đọc ---

def _edge_voices() -> list[dict]:
    import edge_tts

    path = config.data_dir() / "voices.json"
    if not path.exists() or time.time() - path.stat().st_mtime > 30 * 86400:
        path.write_text(json.dumps(asyncio.run(edge_tts.list_voices())), encoding="utf-8")
    return json.loads(path.read_text(encoding="utf-8"))


def candidates(target: str, voices: list[dict]) -> list[dict]:
    """Các giọng nói được ngôn ngữ đích, nhận cả mã (vi, pt-BR) lẫn tên (Brazilian Portuguese)."""
    wanted = REGIONS.get(target.lower(), target).lower()
    found = [v for v in voices if v["Locale"].lower() == wanted] or \
            [v for v in voices if v["Locale"].lower().split("-")[0] == wanted.split("-")[0]]
    if not found:
        names = [n for n in wanted.replace("(", " ").replace(")", " ").split() if len(n) > 3]
        score = [sum(n[:5] in v["LocaleName"].lower() for n in names) for v in voices]
        found = [v for v, s in zip(voices, score) if s and s == max(score)]
        found = [v for v in found if v["Locale"] == found[0]["Locale"]]
    return found


def labels(person: dict) -> tuple[list[str], list[str]]:
    """(nhãn chắc chắn, nhãn có thể) của một người: máy hay tách một người thành nhiều nhãn, ví dụ "S2, S4; có thể S8"."""
    sure, _, maybe = str(person.get("label") or "").partition(";")
    if "có thể" in sure:
        sure, maybe = "", sure + maybe
    return re.findall(r"S\d+", sure), re.findall(r"S\d+", maybe)


def owners(people: list[dict]) -> dict[str, int]:
    """{nhãn: thứ tự người trong hồ sơ}"""
    out: dict[str, int] = {}
    for kind in (0, 1):
        for i, person in enumerate(people):
            for label in labels(person)[kind]:
                out.setdefault(label, i)
    return out


def cast(who: list, people: list[dict], voices: list[dict], default: str = "") -> dict:
    """Chọn giọng cho từng người nói. Cột 'voice' trong hồ sơ là nam, nữ hoặc tên một giọng cụ thể.
    Trả {nhãn: 'tên giọng@cao độ'}."""
    names = {v["ShortName"] for v in voices}
    owner = owners(people)
    given: dict[int, str] = {}  # một người nhiều nhãn vẫn chỉ một giọng
    used: dict[str, int] = {}
    out = {}
    for label in dict.fromkeys(who):
        index = owner.get(label, 0 if len(people) == 1 else None)
        if index in given:
            out[label] = given[index]
            continue
        person = people[index] if index is not None else {}
        asked = str(person.get("voice") or "").strip()
        if asked in names:
            choice = asked
        elif default and not asked:
            choice = default
        else:
            gender = {"nam": "Male", "male": "Male", "nữ": "Female", "female": "Female"}.get(asked.lower())
            pool = [v["ShortName"] for v in voices if not gender or v["Gender"] == gender] or [v["ShortName"] for v in voices]
            choice = min(pool, key=lambda n: (used.get(n, 0), pool.index(n)))
        out[label] = f"{choice}@{PITCHES[used.get(choice, 0) % len(PITCHES)]}"
        used[choice] = used.get(choice, 0) + 1
        if index is not None:
            given[index] = out[label]
    return out


def _edge(text: str, voice: str, path: Path) -> None:
    import edge_tts

    for attempt in range(4):
        try:
            asyncio.run(asyncio.wait_for(edge_tts.Communicate(text, voice).save(str(path)), 25))  # có lúc treo luôn
            return
        except Exception:  # dịch vụ thỉnh thoảng ngắt kết nối
            if attempt == 3:
                raise
            time.sleep(3 * (attempt + 1))


def _openai(text: str, voice: str, path: Path) -> None:
    key, url = config.get("OPENAI_API_KEY"), config.get("OPENAI_TTS_URL", "https://api.openai.com/v1")
    response = httpx.post(f"{url.rstrip('/')}/audio/speech", timeout=120, headers={"Authorization": f"Bearer {key}"} if key else {},
                          json={"model": config.get("OPENAI_TTS_MODEL", "gpt-4o-mini-tts"), "voice": voice, "input": text})
    path.write_bytes(response.raise_for_status().content)


def _piper(text: str, voice: str, path: Path) -> None:
    """Chạy trên máy, không gửi gì ra ngoài. Cần `pip install piper-tts`; `voice` là đường dẫn file .onnx."""
    # Gọi như chương trình ngoài vì piper-tts theo giấy phép GPL.
    subprocess.run([sys.executable, "-m", "piper", "-m", voice, "-f", str(path)], input=text, text=True, encoding="utf-8",
                   check=True, capture_output=True, timeout=300, env={**os.environ, "PYTHONUTF8": "1"}, creationflags=media.QUIET)


ENGINES = {"edge": _edge, "openai": _openai, "piper": _piper}


OPENAI_VOICES = ("alloy", "ash", "ballad", "coral", "echo", "fable", "nova", "onyx", "sage", "shimmer", "verse")


def options(target: str) -> list[dict]:
    """Các giọng chọn được cho ngôn ngữ này: [{name, gender}]."""
    engine, default = config.get("DUB_ENGINE", "edge"), config.get("DUB_VOICE")
    if engine == "edge":
        found = [{"name": v["ShortName"], "gender": {"Male": "nam", "Female": "nữ"}.get(v["Gender"], "")} for v in candidates(target, _edge_voices())]
    else:
        found = [{"name": n, "gender": ""} for n in (OPENAI_VOICES if engine == "openai" else ())]
    if default and default not in [v["name"] for v in found]:
        found.insert(0, {"name": default, "gender": ""})
    return found


def valid_choice(choice, names) -> bool:
    """Đúng dạng 'tên giọng@cao độ' và là giọng đang có."""
    name, _, pitch = str(choice).rpartition("@")
    return name in names and bool(re.fullmatch(r"[01](\.\d{1,2})?", pitch)) and 0.7 <= float(pitch) <= 1.5


def voices_for(target: str, who: list, people: list[dict], chosen: dict | None = None) -> tuple[str, dict]:
    """(nguồn giọng, {nhãn: 'tên giọng@cao độ'}). Giọng đã chọn mà nguồn hiện tại không có thì chọn lại tự động."""
    if chosen:
        names = [v["name"] for v in options(target)]
        chosen = {label: choice for label, choice in chosen.items() if valid_choice(choice, names)}
    engine, default = config.get("DUB_ENGINE", "edge"), config.get("DUB_VOICE")
    if engine not in ENGINES:
        raise RuntimeError(f"DUB_ENGINE phải là một trong: {', '.join(ENGINES)}")
    if engine != "edge":
        if engine == "piper" and not default:
            raise RuntimeError("DUB_ENGINE=piper cần DUB_VOICE là đường dẫn file giọng .onnx")
        return engine, {label: (chosen or {}).get(label) or f"{default or 'alloy'}@1" for label in who}
    found = candidates(target, _edge_voices())
    if not found and not default:
        raise RuntimeError(f"Chưa có giọng đọc cho ngôn ngữ '{target}'. Thử dùng mã ngôn ngữ (vi, en, ja) hoặc đặt DUB_VOICE trong .env")
    # Chọn giọng cho một người không làm đổi giọng tự chọn của người khác, đúng như bảng giọng đang hiện.
    return engine, {**cast(who, people, found, default), **(chosen or {})}


def _samples(path: Path, speed: float = 1.0):
    """Đọc file tiếng thành mảng int16 mono, bỏ khoảng lặng hai đầu."""
    import numpy

    raw = media.decode(path, RATE, f"atempo={speed:.4f}" if speed > 1.02 else "")
    data = numpy.frombuffer(raw, numpy.int16)
    loud = numpy.flatnonzero(numpy.abs(data.astype(numpy.int32)) > 300)
    if not len(loud):
        return data[:0]
    pad = int(0.03 * RATE)
    return data[max(0, loud[0] - pad):loud[-1] + pad]


def _clip(folder: Path, engine: str, choice: str, text: str) -> Path:
    return folder / (hashlib.sha1(f"{engine}|{choice}|{text}".encode()).hexdigest()[:20] + ".audio")


def say(folder: Path, engine: str, choice: str, text: str) -> Path:
    """Đọc một câu ra file, lưu lại để lần sau khỏi tạo."""
    path = _clip(folder, engine, choice, text)
    if path.exists():
        return path
    folder.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".wav" if engine == "piper" else ".mp3")
    name, _, pitch = choice.rpartition("@")
    ENGINES[engine](text, name, partial)
    if not partial.exists() or partial.stat().st_size < 100:
        raise RuntimeError("giọng đọc trả về file rỗng")
    if float(pitch) != 1:  # đổi trên máy vì dịch vụ miễn phí từ chối yêu cầu đổi cao độ
        partial = media.pitch(partial, partial.with_suffix(".pitch.wav"), float(pitch))
    partial.replace(path)
    return path


def speech(spoken: list[dict], target: str, people: list[dict], folder: Path, chosen: dict | None = None) -> list[Path]:
    """Tạo giọng cho mọi câu, lưu theo nội dung và giọng nên chạy lại chỉ làm phần còn thiếu."""
    engine, voice = voices_for(target, [u["who"] for u in spoken], people, chosen)
    paths = [_clip(folder, engine, voice[u["who"]], u["text"]) for u in spoken]
    todo = {p: u for p, u in zip(paths, spoken) if not p.exists()}

    # Một câu lỗi không làm hỏng cả lượt: để dành, làm nốt các câu khác rồi quay lại với nhịp chậm hơn.
    left, total, workers = list(todo.items()), len(todo), 1 if engine == "piper" else 4
    if left:
        log.info("Đang tạo giọng đọc cho %s câu", total)
    while left:
        failed, error = [], None
        with ThreadPoolExecutor(workers) as pool:
            jobs = {pool.submit(say, folder, engine, voice[u["who"]], u["text"]): (p, u) for p, u in left}
            for n, job in enumerate(as_completed(jobs), 1):
                try:
                    job.result()
                except Exception as problem:
                    failed.append(jobs[job])
                    error = problem
                try:
                    log.info("Đang tạo giọng đọc %s/%s câu", total - len(left) + n - len(failed), total)
                    stop.check()
                except stop.Stopped:
                    pool.shutdown(wait=False, cancel_futures=True)
                    raise
        if len(failed) == len(left):  # cả lượt không được câu nào thì lỗi thật, không phải chập chờn
            raise RuntimeError(f"Tạo giọng đọc lỗi ({type(error).__name__}), chạy lại sẽ làm tiếp phần còn thiếu") from error
        left, workers = failed, 1
    return paths


def track(spoken: list[dict], clips: list[Path], total: float, out: Path) -> int:
    """Ghi rãnh giọng đọc dài đúng bằng video. Trả số câu bị trễ hơn 1 giây so với hình."""
    import numpy

    sizes = [max(0.05, len(_samples(c)) / RATE) for c in clips]
    plan = schedule([u["start"] for u in spoken], sizes, total)
    end, late = int(total * RATE), 0
    with wave.open(str(out), "wb") as writer:
        writer.setparams((1, 2, RATE, 0, "NONE", ""))
        at = 0
        for item, clip, (begin, speed) in zip(spoken, clips, plan):
            late += begin - item["start"] > 1
            data = _samples(clip, speed)
            gap = max(0, int(begin * RATE) - at)
            data = data[:max(0, end - at - gap)]
            writer.writeframes(numpy.zeros(gap, numpy.int16).tobytes() + data.tobytes())
            at += gap + len(data)
        writer.writeframes(numpy.zeros(max(0, end - at), numpy.int16).tobytes())
    return late
