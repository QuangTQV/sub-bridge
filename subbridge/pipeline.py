"""Một job = một file nguồn. Mỗi bước lưu kết quả trong data/jobs/<id> nên chạy lại không làm lại từ đầu."""

import hashlib
import json
import logging
import re
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import config, doubt, dub, llm, media, parakeet, segment, separate, series, shots, song, speakers as voices, subtitles, transcribe, translate

log = logging.getLogger("subbridge.pipeline")
SUBTITLE_FILES = (".srt", ".vtt")


def read_json(path: Path, default=None):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def write_json(path: Path, data) -> None:
    partial = path.with_suffix(".part")
    partial.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    partial.replace(path)


def job_id(source: Path) -> str:
    """Băm theo nội dung: đổi tên hay chuyển chỗ vẫn dùng lại được kết quả."""
    digest = hashlib.sha1(str(source.stat().st_size).encode())
    with source.open("rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()[:12]


def job_dir(ident: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{12}", ident):
        raise ValueError("Mã job không hợp lệ")
    path = config.data_dir() / "jobs" / ident
    path.mkdir(parents=True, exist_ok=True)
    return path


def tag(language: str) -> str:
    """Tên ngôn ngữ dùng làm đuôi file."""
    return re.sub(r"[^\w-]+", "-", language.strip().lower()).strip("-")[:30] or "sub"


def pick_track(info: dict, wanted: str) -> dict | None:
    """Phụ đề có sẵn trong file. wanted: "auto" (không có thì thôi) hoặc mã tiếng như vi, eng."""
    usable = [s for s in info["subs"] if s["text"]]
    if wanted == "auto":
        return usable[0] if usable else None
    short = {"en": "eng", "vi": "vie", "ja": "jpn", "ko": "kor", "zh": "chi", "fr": "fre", "de": "ger", "es": "spa", "ru": "rus",
             "th": "tha", "pt": "por", "it": "ita", "zho": "chi", "fra": "fre", "deu": "ger"}
    for sub in usable:
        if short.get(sub["language"], sub["language"]) == short.get(wanted, wanted):
            return sub
    have = ", ".join(s["language"] or "không ghi tiếng" for s in usable) or "không có phụ đề chữ nào"
    raise RuntimeError(f"File không có sẵn phụ đề '{wanted}' (đang có: {have})")


def load_cues(source: Path, folder: Path, language: str = "", speakers: int = 0,
              music: bool = False, track: str = "") -> tuple[list[dict], str, dict]:
    """(phụ đề gốc, mã ngôn ngữ, thông tin file). File .srt/.vtt thì đọc thẳng.
    speakers: 0 = không phân biệt, -1 = tự đoán số người, N = đúng N người. music: tách giọng khỏi nhạc trước khi nghe.
    track: dùng phụ đề có sẵn trong file thay vì nghe (xem pick_track)."""
    saved = read_json(folder / "cues.json")
    if source.suffix.lower() in SUBTITLE_FILES:
        if speakers:
            raise RuntimeError("File phụ đề không có tiếng nên không phân biệt được người nói")
        if saved is None:
            saved = {"language": language or "auto", "asked": language, "cues": subtitles.read(source)}
            write_json(folder / "cues.json", saved)
        return saved["cues"], saved["language"], {"duration": 0, "width": 0, "height": 0, "audio": False, "subs": []}

    info = media.probe(source)
    model = transcribe.model_name(language)
    found = pick_track(info, track) if track else None
    if found and speakers:
        raise RuntimeError("Dùng phụ đề có sẵn thì chưa phân biệt được người nói, hãy bỏ một trong hai")
    wanted = {"model": model, "asked": language, "speakers": speakers, "music": music, "track": found["stream"] if found else 0}
    if speakers:
        wanted["voices"] = voices.engine(speakers)
    # Job làm từ bản cũ không ghi model phân biệt người nói: giữ nguyên để không mất dòng người dùng đã sửa.
    if saved and all((saved.get(k, v if k == "voices" else 0) or 0) == (v or 0) for k, v in wanted.items()):
        return saved["cues"], saved["language"], info
    if found:
        log.info("Dùng phụ đề có sẵn trong file (%s)", found["language"] or "không ghi tiếng")
        cues = subtitles.read(media.extract_subtitle(source, found["stream"], folder / "track.srt"))
        return _replace_cues(folder, cues, {"language": language or found["language"] or "auto", **wanted}), \
            language or found["language"] or "auto", info
    if track:
        log.info("File không có sẵn phụ đề chữ nên sẽ nghe từ đầu")
    elif any(s["text"] for s in info["subs"]):
        log.info("File có sẵn phụ đề, chọn dùng phụ đề có sẵn (--embedded) sẽ nhanh và đúng hơn nghe lại")
    if not info["audio"]:
        raise RuntimeError("File không có tiếng nên không tạo được phụ đề")
    heard = read_json(folder / "heard.json")
    if heard and (heard.get("model"), heard.get("asked"), heard.get("music", False)) != (model, language, music):
        heard = None
    audio = folder / "audio.wav"
    if heard is None or speakers:
        log.info("Đang tách âm thanh")
        (separate.vocals if music else media.extract_audio)(source, audio)
    if heard is None:
        asked = {"model": model, "asked": language, "music": music}
        partial = folder / "heard-part.json"
        half = read_json(partial, {})
        heard = {**transcribe.transcribe(audio, language, info["duration"], half["so_far"] if half.get("for") == asked else None,
                                         lambda so_far: write_json(partial, {"for": asked, "so_far": so_far}),
                                         None if music or config.get("RESCUE", "1") == "0" else source), **asked}
        write_json(folder / "heard.json", heard)
        partial.unlink(missing_ok=True)
    turns = None
    if speakers and heard["words"]:  # chạy bằng CPU nên làm luôn trong lúc chờ AI trả lời ở các bước dưới
        log.info("Đang phân biệt người nói")
        pool = ThreadPoolExecutor(1)
        turns = pool.submit(lambda: voices.turns(transcribe.load_wav(audio), speakers))
        pool.shutdown(wait=False)
    polish = config.get("PUNCTUATE", "1") != "0" and not llm.by_hand()
    if polish and "punctuated" not in heard and segment.unpunctuated(heard["words"]):
        log.info("Lời nghe được thiếu dấu câu, AI đang thêm dấu để ngắt câu đúng chỗ")
        marked = translate.punctuate(heard["words"])
        if marked != heard["words"]:
            heard.update(words=marked, punctuated=True)
            write_json(folder / "heard.json", heard)
    if polish and "split" not in heard:
        heard.update(words=translate.split_long(heard["words"]), split=True)
        write_json(folder / "heard.json", heard)
    words = segment.rejoin(heard["words"])
    if turns:
        words = voices.assign(words, turns.result())
    cues = segment.segment(words)
    if not cues:
        raise RuntimeError("Không nghe thấy lời nói nào trong file")
    _inspect(source, folder, cues, info, heard, music)
    audio.unlink(missing_ok=True)
    return _replace_cues(folder, cues, {"language": heard["language"], **wanted}), heard["language"], info


def _inspect(source: Path, folder: Path, cues: list[dict], info: dict, heard: dict, music: bool) -> None:
    """Đánh dấu dòng đáng ngờ và khớp phụ đề với chỗ chuyển cảnh. Đều là phần thêm, hỏng thì bỏ qua chứ không dừng cả video."""
    def sound():
        audio = folder / "audio.wav"
        if not audio.exists():
            (separate.vocals if music else media.extract_audio)(source, audio)
        return transcribe.load_wav(audio)

    def mark(key: str, found: set[int]) -> None:
        for i in found:
            cues[i][key] = True

    def songs() -> None:
        if config.get("SONGS", "1") != "0" and not music:  # đã tách nhạc ra thì không còn gì để nhận
            log.info("Đang tìm đoạn nhạc và bài hát")
            mark("song", song.sung(sound(), cues))

    def second() -> None:
        if config.get("CROSS_CHECK", "0") == "1" and heard["model"] != parakeet.NAME and parakeet.knows(heard["language"]):
            log.info("Model thứ hai đang nghe đối chứng")
            mark("differs", parakeet.disagree(sound(), cues))

    def cut() -> None:
        if config.get("SHOTS", "1") != "0" and info["width"]:
            log.info("Đang khớp phụ đề với chỗ chuyển cảnh")
            shots.snap(cues, shots.cuts(source))

    for step in (songs, second, cut):
        try:
            step()
        except Exception as error:
            log.warning("Bỏ qua một bước kiểm tra: %s", str(error)[:200])


def _replace_cues(folder: Path, cues: list[dict], about: dict) -> list[dict]:
    # Phụ đề gốc đổi thì bản dịch và bản sửa cũ không còn khớp.
    for old in [*folder.glob("lines-*.json"), *folder.glob("context*.json"), folder / "fixed.json"]:
        old.unlink(missing_ok=True)
    write_json(folder / "cues.json", {**about, "cues": cues})
    return cues


PROFILE_FIELDS = {"people": ("name", "label", "role", "address", "voice"), "glossary": ("source", "target")}


def clean_profile(data) -> dict:
    """Hồ sơ video do AI lập hoặc người dùng sửa: giữ đúng khuôn, bỏ dòng trống."""
    data = data if isinstance(data, dict) else {}
    out = {key: str(data.get(key) or "").strip()[:4000] for key in ("summary", "tone")}
    for key, fields in PROFILE_FIELDS.items():
        rows = data.get(key) if isinstance(data.get(key), list) else []
        rows = [{f: str(r.get(f) or "").strip()[:500] for f in fields} for r in rows[:200] if isinstance(r, dict)]
        out[key] = [r for r in rows if any(r.values())]
    return out


def load_context(folder: Path, to: str) -> dict:
    saved = read_json(folder / f"context-{tag(to)}.json")
    if saved is None:  # job làm từ bản cũ
        saved = read_json(folder / "context.json", {})
        if saved.get("for", [None])[0] != to:
            saved = {}
    return saved


def _overlay(cues: list[dict], lines: list, kept: dict) -> list[str]:
    """Đủ một dòng cho mỗi phụ đề (chưa dịch tới thì để câu gốc), dòng sửa tay luôn thắng."""
    out = [c["text"] if i >= len(lines) or lines[i] is None else lines[i] for i, c in enumerate(cues)]
    for key, text in kept.items():
        if int(key) < len(out):
            out[int(key)] = text
    return out


def _translate(folder: Path, cues: list[dict], to: str, style: str, note: str, review: bool, see=None, show: str = "") -> list[str]:
    saved_path = folder / f"lines-{tag(to)}.json"
    saved = read_json(saved_path, {})
    kept = saved.get("kept", {})
    if saved.get("style") != style or saved.get("note") != note or (see and not saved.get("vision")):
        saved = {}
    lines = saved.get("lines", [])[:len(cues)]
    reviewed = saved.get("reviewed", False)

    context_path = folder / f"context-{tag(to)}.json"

    def keep(done, complete=False):
        write_json(saved_path, {"language": to, "style": style, "note": note, "lines": done, "complete": complete,
                                "reviewed": reviewed, "vision": bool(see or saved.get("vision")), "kept": kept})
        write_json(context_path, context)  # thuật ngữ mới gặp trong lúc dịch

    if len(lines) < len(cues) or not saved.get("complete") or (review and not reviewed):
        context = load_context(folder, to)
        # Hồ sơ người dùng đã sửa thì không để AI lập lại đè lên.
        if not context or (not context.get("edited") and context.get("for") != [to, note]):
            log.info("AI đang đọc cả video để nắm ngữ cảnh")
            context = {"for": [to, note], "data": clean_profile(translate.analyze(cues, to, note, series.load(show, to) if show else None))}
        write_json(context_path, context)
        lines = translate.translate(cues, to, style, note, context["data"], lines, keep, see)
        missing = [i for i, line in enumerate(lines) if line is None and str(i) not in kept]  # dòng vừa tách, gộp, thêm hoặc sửa câu gốc
        if missing:
            log.info("AI đang dịch %s dòng mới thay đổi", len(missing))
            found = translate.redo(cues, lines, missing, to, style, note, context["data"])
            lines = [found.get(i, line) for i, line in enumerate(lines)]
        lines = _overlay(cues, lines, kept)
        if review and not reviewed:
            log.info("AI đang soát lại bản dịch")
            lines = translate.review(cues, lines, to, context["data"], note)
            reviewed = True
        lines = translate.shorten(cues, lines, to)
        lines = _overlay(cues, lines, kept)
        keep(lines, complete=True)
        if show:
            series.learn(show, to, clean_profile(context["data"]), bool(context.get("edited")))
    return _overlay(cues, lines, kept)


def retranslate(ident: str, profile: dict, review: bool = False) -> list[str]:
    """Dịch lại theo hồ sơ người dùng sửa. Không nghe lại; các dòng sửa tay được giữ nguyên."""
    data, cues, _ = project(ident)
    to = data["to"]
    if not to:
        raise RuntimeError("Job này không có bản dịch")
    folder = job_dir(ident)
    saved_path = folder / f"lines-{tag(to)}.json"
    saved = read_json(saved_path)
    profile = clean_profile(profile)
    context = load_context(folder, to)
    if not context.get("edited") or context.get("data") != profile:  # hồ sơ không đổi thì làm tiếp chỗ dở
        write_json(folder / f"context-{tag(to)}.json", {"for": [to, saved["note"]], "data": profile, "edited": True})
        write_json(saved_path, {**saved, "lines": [], "complete": False, "reviewed": False})
    _translate(folder, cues, to, saved["style"], saved["note"], review or saved.get("reviewed", False),
               _eyes(Path(data["source"]), data["info"], cues) if saved.get("vision") else None, data.get("series", ""))
    return export(ident)


def _eyes(source: Path, info: dict, cues: list[dict]):
    """Hàm lấy ảnh lúc nói câu i, None nếu file không có hình."""
    if not info["width"] or not source.exists():
        return None
    return lambda i: media.frame(source, (cues[i]["start"] + cues[i]["end"]) / 2)


def make(source: Path, to: str = "", source_language: str = "", style: str = "natural", note: str = "",
         bilingual: bool = False, fix: bool = False, look: str = "clean", burn: bool = False, speakers: int = 0,
         review: bool = False, music: bool = False, vision: bool = False, voice: str = "", track: str = "", soft: bool = False, show: str = "") -> dict:
    """Trả về {id, language, files, warnings}. `to` rỗng thì chỉ tạo phụ đề tiếng gốc.
    vision: cho AI xem hình những câu khó hiểu. voice: "over" (thuyết minh) hoặc "replace" (thay hẳn giọng gốc).
    track: "auto" hoặc mã tiếng để dùng phụ đề có sẵn trong file. soft: xuất thêm MKV có phụ đề bật tắt được.
    show: tên bộ phim, để các tập dùng chung nhân vật, xưng hô và thuật ngữ."""
    if voice and not to:
        raise RuntimeError("Lồng tiếng cần chọn ngôn ngữ đích")
    if voice and Path(source).suffix.lower() in SUBTITLE_FILES:
        raise RuntimeError("File phụ đề không có hình hay tiếng để lồng tiếng")
    source = Path(source)
    if not source.is_file():
        raise RuntimeError(f"Không thấy file {source}")
    ident = job_id(source)
    folder = job_dir(ident)
    cues, language, info = load_cues(source, folder, source_language, speakers, music, track)
    lines = None
    if to:
        lines = _translate(folder, cues, to, style, note, review, _eyes(source, info, cues) if vision else None, show)
    elif fix:
        fixed_path = folder / "fixed.json"
        fixed = read_json(fixed_path)
        if fixed is None or len(fixed) != len(cues):
            log.info("AI đang soát lỗi phụ đề gốc")
            fixed = translate.fix(cues, language, note)
            write_json(fixed_path, fixed)
        for cue, text in zip(cues, fixed):
            cue["text"] = text
        write_json(folder / "cues.json", {**read_json(folder / "cues.json"), "cues": cues})

    old = read_json(folder / "project.json", {})
    if look == "saved":
        look, custom = saved_look()
    else:
        custom = old.get("custom") if old.get("look") == look else None
    project = {**{k: old[k] for k in ("voices", "bed") if k in old}, "custom": custom or {},
               "id": ident, "name": source.stem, "source": str(source.resolve()), "to": to, "language": language,
               "bilingual": bilingual, "look": look, "info": info, "files": [], "series": show}
    write_json(folder / "project.json", project)
    files = export(ident)
    if soft:
        files.append(attach(ident))
    if burn:
        files.append(burn_in(ident))
    if voice:
        files.append(dub_in(ident, voice, burn))
    warnings = translate.too_long(cues, lines) if lines else []
    return {"id": ident, "language": language, "files": files, "warnings": len(warnings), "doubts": len(doubt.reasons(cues))}


def saved_look() -> tuple[str, dict]:
    """Kiểu chữ người dùng lưu làm mặc định."""
    saved = read_json(config.data_dir() / "style.json", {})
    return saved.get("look", "clean"), saved.get("custom", {})


def restyle(ident: str, look: str, custom: dict, bilingual: bool, default: bool = False) -> None:
    """Đổi kiểu chữ sau khi đã tạo; có hiệu lực từ lần gắn vào video kế tiếp."""
    data = project(ident)[0]
    if look not in subtitles.LOOKS or not isinstance(custom, dict):
        raise ValueError("Kiểu chữ không hợp lệ")
    full = subtitles.design(look, custom, data["info"]["width"], data["info"]["height"], config.get("FONT", "Segoe UI"))
    custom = {k: full[k] for k in custom if k in full}
    write_json(job_dir(ident) / "project.json", {**data, "look": look, "custom": custom, "bilingual": bilingual})
    if default:
        write_json(config.data_dir() / "style.json", {"look": look, "custom": custom})
    export(ident)


def preview(ident: str, look: str, custom: dict, bilingual: bool, at: float, text: str, source_text: str = "") -> bytes:
    """Ảnh một khung hình có phụ đề, vẽ bằng đúng bộ vẽ dùng khi gắn vào video."""
    data, _, lines = project(ident)
    source, info = Path(data["source"]), data["info"]
    if not info["width"] or not source.exists():
        raise RuntimeError("Cần còn file video gốc để xem thử")
    words = text.split()
    cue = {"start": 0, "end": 10, "text": source_text if lines else text,
           "words": [[(" " if i else "") + w, i * 10 / len(words), (i + 1) * 10 / len(words)] for i, w in enumerate(words)]}
    with tempfile.TemporaryDirectory() as scratch:
        path = Path(scratch) / "preview.ass"
        path.write_text(subtitles.ass([cue], info["width"], info["height"], [text] if lines else None, bilingual, look,
                                      config.get("FONT", "Segoe UI"), custom), encoding="utf-8")
        return media.still(source, path, max(0.0, min(at, info["duration"] - 0.2)))


def make_proxy(ident: str) -> str:
    data = project(ident)[0]
    source = Path(data["source"])
    if not data["info"]["width"] or not source.exists():
        raise RuntimeError("Cần còn file video gốc để tạo bản xem thử")
    log.info("Đang tạo bản xem thử cho trình duyệt")
    return str(media.proxy(source, job_dir(ident) / "proxy.mp4"))


def project(ident: str) -> tuple[dict, list[dict], list[str] | None]:
    folder = job_dir(ident)
    data = read_json(folder / "project.json")
    if data is None:
        raise RuntimeError("Không thấy job này")
    cues = read_json(folder / "cues.json")["cues"]
    if not data["to"]:
        return data, cues, None
    saved = read_json(folder / f"lines-{tag(data['to'])}.json")
    return data, cues, _overlay(cues, saved["lines"], saved.get("kept", {}))


def export(ident: str) -> list[str]:
    """Ghi lại SRT, VTT, ASS từ dữ liệu đang lưu."""
    data, cues, lines = project(ident)
    folder = job_dir(ident)
    stem = f"{data['name']}.{tag(data['to'] or data['language'])}"
    info = data["info"]
    outputs = {f"{stem}.srt": subtitles.srt(cues, lines, data["bilingual"]),
               f"{stem}.vtt": subtitles.vtt(cues, lines, data["bilingual"])}
    if info["width"]:
        outputs["burn.ass"] = subtitles.ass(cues, info["width"], info["height"], lines, data["bilingual"], data["look"],
                                            config.get("FONT", "Segoe UI"), data.get("custom"))
    for name, text in outputs.items():
        (folder / name).write_text(text, encoding="utf-8")
    data["files"] = [n for n in outputs if n != "burn.ass"]
    write_json(folder / "project.json", data)
    return [str(folder / n) for n in data["files"]]


def attach(ident: str) -> str:
    """MKV có phụ đề bật tắt được, không nén lại hình."""
    data, _, _ = project(ident)
    folder, source = job_dir(ident), Path(data["source"])
    if not data["info"]["width"] or not source.exists():
        raise RuntimeError("Cần còn file video gốc để đóng phụ đề vào")
    log.info("Đang đóng phụ đề vào MKV")
    language = data["to"] or data["language"]
    srt = next(f for f in data["files"] if f.endswith(".srt"))
    out = folder / f"{data['name']}.{tag(language)}.mkv"
    media.attach(source, folder / srt, tag(language), out)
    data["files"] = [*[f for f in data["files"] if f != out.name], out.name]
    write_json(folder / "project.json", data)
    return str(out)


def burn_in(ident: str) -> str:
    data, _, _ = project(ident)
    folder = job_dir(ident)
    if not data["info"]["width"]:
        raise RuntimeError("Nguồn không có hình nên không gắn phụ đề vào video được")
    log.info("Đang gắn phụ đề vào video (bước này lâu)")
    out = folder / f"{data['name']}.{tag(data['to'] or data['language'])}.mp4"
    media.burn(Path(data["source"]), folder / "burn.ass", out)
    data["files"] = [*[f for f in data["files"] if f != out.name], out.name]
    write_json(folder / "project.json", data)
    return str(out)


def dub_in(ident: str, voice: str = "over", burned: bool = False) -> str:
    """Lồng tiếng bản dịch. over: tiếng gốc nhỏ lại dưới giọng đọc. replace: bỏ giọng gốc, giữ nhạc và tiếng động."""
    data, cues, lines = project(ident)
    folder, source, info = job_dir(ident), Path(data["source"]), data["info"]
    if voice not in ("over", "replace"):
        raise RuntimeError("Kiểu lồng tiếng phải là over hoặc replace")
    if lines is None or not info["audio"]:
        raise RuntimeError("Lồng tiếng cần có bản dịch và file nguồn có tiếng")
    if not source.exists():
        raise RuntimeError("Không còn thấy file nguồn để lồng tiếng")
    spoken = dub.utterances(cues, lines)
    if not spoken:
        raise RuntimeError("Bản dịch không có câu nào để đọc")
    people = clean_profile(load_context(folder, data["to"]).get("data"))["people"]
    chosen = {label or None: choice for label, choice in data.get("voices", {}).items()}
    clips = dub.speech(spoken, data["to"], people, folder / "voice", chosen)
    log.info("Đang xếp giọng đọc khớp thời gian")
    speech = folder / "dub.wav"
    late = dub.track(spoken, clips, info["duration"], speech)
    if late:
        log.warning("%s câu đọc trễ hơn 1 giây vì bản dịch dài hơn lời gốc", late)
    music = None
    if voice == "replace":
        music = folder / "background.wav"
        if not music.exists():
            separate.background(source, music)
    log.info("Đang trộn tiếng")
    out = folder / f"{data['name']}.{tag(data['to'])}.dub.{'mp4' if info['width'] else 'mp3'}"
    media.mix(source, speech, out, info, music, folder / "burn.ass" if burned and info["width"] else None,
              data.get("bed", 1.0))
    speech.unlink(missing_ok=True)
    data = read_json(folder / "project.json")
    data["files"] = [*[f for f in data["files"] if f != out.name], out.name]
    write_json(folder / "project.json", data)
    return str(out)


def casting(ident: str) -> dict:
    """Ai đang đọc giọng nào, để người dùng chọn lại: {voices, speakers: [{labels, name, sample, auto, chosen}]}."""
    data, cues, lines = project(ident)
    if lines is None:
        raise RuntimeError("Lồng tiếng cần có bản dịch")
    people = clean_profile(load_context(job_dir(ident), data["to"]).get("data"))["people"]
    spoken = dub.utterances(cues, lines)
    owner, groups = dub.owners(people), {}
    for item in spoken:  # một người bị tách thành nhiều nhãn thì chỉ hiện một dòng
        index = owner.get(item["who"], 0 if len(people) == 1 else None)
        group = groups.setdefault(item["who"] or "" if index is None else index, {
            "labels": [], "name": people[index]["name"] if index is not None else item["who"] or "Giọng đọc", "sample": item["text"]})
        if (item["who"] or "") not in group["labels"]:
            group["labels"].append(item["who"] or "")
    auto = dub.voices_for(data["to"], [u["who"] for u in spoken], people)[1] if spoken else {}
    voices, stored = dub.options(data["to"]), data.get("voices", {})
    names = [v["name"] for v in voices]
    for group in groups.values():
        choice = stored.get(group["labels"][0], "")
        group.update(auto=auto[group["labels"][0] or None], chosen=choice if dub.valid_choice(choice, names) else "")
    return {"voices": voices, "speakers": list(groups.values()), "bed": data.get("bed", 1.0)}


def set_voices(ident: str, voices: dict, bed: float) -> None:
    data = project(ident)[0]
    names = [v["name"] for v in dub.options(data["to"])]
    if not isinstance(voices, dict) or not 0 <= bed <= 2:
        raise ValueError("Lựa chọn giọng không hợp lệ")
    voices = {str(k): v for k, v in voices.items() if v}
    if not all(dub.valid_choice(v, names) for v in voices.values()):
        raise ValueError("Có giọng không dùng được cho ngôn ngữ này")
    write_json(job_dir(ident) / "project.json", {**data, "voices": voices, "bed": bed})


def try_voice(ident: str, choice: str, text: str) -> bytes:
    """Nghe thử một câu."""
    data = project(ident)[0]
    if not dub.valid_choice(choice, [v["name"] for v in dub.options(data["to"])]):
        raise ValueError("Không có giọng này")
    if not any(c.isalnum() for c in text):
        raise ValueError("Chưa có câu nào để đọc thử")
    return dub.say(job_dir(ident) / "voice", config.get("DUB_ENGINE", "edge"), choice, text[:300]).read_bytes()


class Stale(RuntimeError):
    pass


def peaks(ident: str) -> Path:
    """File sóng âm của video, tạo một lần rồi dùng lại."""
    out = job_dir(ident) / "peaks.bin"
    if not out.exists():
        source = Path(project(ident)[0]["source"])
        if not source.is_file():
            raise RuntimeError("Không còn thấy file nguồn")
        partial = out.with_suffix(".part")
        partial.write_bytes(media.peaks(source))
        partial.replace(out)
    return out


def draft(source: Path, to: str, style: str, note: str, at: float, count: int = 30) -> None:
    """Dịch tạm vài câu từ chỗ đang xem trong lúc AI còn đọc cả video. Bản dịch đủ ngữ cảnh sẽ thay thế sau."""
    folder, cues = job_dir(job_id(source)), subtitles.read(source)
    first = next((i for i, c in enumerate(cues) if c["end"] > at), 0)
    wanted = list(range(first, min(len(cues), first + count)))
    done = translate.redo(cues, [None] * len(cues), wanted, to, style, note, {})
    write_json(folder / f"draft-{tag(to)}.json", {str(i): text for i, text in done.items()})


def revision(ident: str) -> str:
    """Dấu vân tay của phụ đề đang lưu, để không lưu đè từ một trang đã cũ."""
    folder, to = job_dir(ident), project(ident)[0]["to"]
    digest = hashlib.sha1((folder / "cues.json").read_bytes())
    if to:
        digest.update((folder / f"lines-{tag(to)}.json").read_bytes())
    return digest.hexdigest()[:16]


def document(ident: str) -> dict:
    """Nội dung cho trình sửa. `from` là số thứ tự dòng đang lưu mà dòng này được tạo ra từ đó."""
    data, cues, lines = project(ident)
    odd = doubt.reasons(cues)
    return {"id": ident, "version": revision(ident), "translated": lines is not None, "rows": [
        {"from": [i], "start": c["start"], "end": c["end"], "source": c["text"], "text": lines[i] if lines else "",
         "who": c.get("speaker") or "", "why": odd.get(i, ""), "checked": bool(c.get("checked"))} for i, c in enumerate(cues)]}


def _clean_rows(rows, count: int, translated: bool) -> list[dict]:
    out = []
    if not isinstance(rows, list) or len(rows) > 50000:
        raise ValueError("Dữ liệu phụ đề không hợp lệ")
    for n, row in enumerate(rows, 1):
        start, end = round(float(row["start"]), 3), round(float(row["end"]), 3)
        if not 0 <= start < end < 360000:
            raise ValueError(f"Dòng {n}: giờ kết thúc phải sau giờ bắt đầu")
        source, text = (" ".join(str(row.get(k) or "").split())[:2000] for k in ("source", "text"))
        if not source and not (translated and text):
            continue
        out.append({"start": start, "end": end, "source": source, "text": text, "checked": bool(row.get("checked")),
                    "who": row["who"] if re.fullmatch(r"S\d{1,3}", str(row.get("who") or "")) else "",
                    "from": sorted({i for i in row.get("from") or [] if type(i) is int and 0 <= i < count})})
    if not out:
        raise ValueError("Phải còn ít nhất một dòng")
    return sorted(out, key=lambda r: r["start"])


def _words(row: dict, olds: list[dict]) -> list:
    """Mốc từng từ còn dùng được sau khi sửa dòng (cho kiểu sáng từng chữ); không khớp nữa thì trả rỗng."""
    words = [list(w) for c in olds for w in c.get("words") or []]
    wanted = "".join(row["source"].split())
    for i in range(len(words)):
        said = ""
        for j in range(i, len(words)):
            said += "".join(words[j][0].split())
            if len(said) >= len(wanted):
                break
        if said == wanted:
            words = words[i:j + 1]
            break
    else:
        return []
    if len(olds) == 1 and abs((row["end"] - row["start"]) - (olds[0]["end"] - olds[0]["start"])) < 0.002:  # dời cả dòng
        move = row["start"] - olds[0]["start"]
        for word in words:
            word[1], word[2] = round(word[1] + move, 3), round(word[2] + move, 3)
    if words[0][1] < row["start"] - 0.5 or words[-1][2] > row["end"] + 0.5:
        return []
    for word in words:
        word[1], word[2] = (min(max(t, row["start"]), row["end"]) for t in word[1:3])
    return words


def rewrite(ident: str, rows: list, version: str) -> None:
    """Lưu cả bản phụ đề từ trình sửa: đổi giờ, tách, gộp, thêm, xóa, sửa chữ.
    Bản dịch sang ngôn ngữ khác cũng được dời theo; dòng nào không còn khớp thì lần sau AI dịch bù riêng dòng đó."""
    data, cues, shown = project(ident)
    if version != revision(ident):
        raise Stale("Phụ đề đã thay đổi ở nơi khác. Hãy tải lại trang rồi sửa tiếp.")
    folder = job_dir(ident)
    rows = _clean_rows(rows, len(cues), shown is not None)
    uses = [0] * len(cues)
    for row in rows:
        for i in row["from"]:
            uses[i] += 1

    new = []
    for row in rows:
        olds = [cues[i] for i in row["from"]]
        same = len(olds) == 1 and uses[row["from"][0]] == 1 and olds[0]["text"] == row["source"]
        cue = {k: v for k, v in (olds[0] if same else {}).items() if k not in ("speaker", "checked")}
        cue.update(start=row["start"], end=row["end"], text=row["source"], words=_words(row, olds))
        cue.update({k: v for k, v in (("speaker", row["who"]), ("checked", row["checked"])) if v})
        new.append(cue)

    for path in folder.glob("lines-*.json"):
        saved = read_json(path)
        current = bool(data["to"]) and path.name == f"lines-{tag(data['to'])}.json"
        old, kept = saved["lines"] + [None] * (len(cues) - len(saved["lines"])), saved.get("kept", {})
        lines, hand = [], {}
        for n, row in enumerate(rows):
            ids = row["from"]
            whole = bool(ids) and all(uses[i] == 1 for i in ids)
            before = [kept.get(str(i), old[i]) for i in ids]
            touched = whole and any(str(i) in kept for i in ids)
            if current:
                if whole and len(ids) == 1 and row["text"] == shown[ids[0]]:
                    line = before[0]
                else:
                    line, touched = row["text"], True
            else:
                unchanged = whole and "".join(row["source"].split()) == "".join("".join(cues[i]["text"].split()) for i in ids)
                line = " ".join(before) if whole and None not in before and (unchanged or touched) else None
            lines.append(line)
            if touched and line is not None:
                hand[str(n)] = line
        write_json(path, {**saved, "lines": lines, "kept": hand, "complete": bool(saved.get("complete")) and None not in lines})
    if (folder / "fixed.json").exists():  # để lần chạy sau không đè bản cũ lên câu vừa sửa
        write_json(folder / "fixed.json", [c["text"] for c in new])
    write_json(folder / "cues.json", {**read_json(folder / "cues.json"), "cues": new})
    export(ident)


def suggest(ident: str, rows: list, at: int, hint: str = "") -> str:
    """AI dịch lại một dòng theo nội dung đang có trong trình sửa. Không lưu gì."""
    data = project(ident)[0]
    if not data["to"]:
        raise RuntimeError("Job này không có bản dịch")
    folder = job_dir(ident)
    saved = read_json(folder / f"lines-{tag(data['to'])}.json")
    cues = [{"start": float(r["start"]), "end": float(r["end"]), "text": str(r.get("source") or "")[:2000],
             **({"speaker": str(r["who"])} if r.get("who") else {})} for r in rows]
    if not 0 <= at < len(cues) or not cues[at]["text"].strip():
        raise ValueError("Dòng này chưa có câu gốc để dịch")
    context = clean_profile(load_context(folder, data["to"]).get("data"))
    return translate.redo(cues, [str(r.get("text") or "") for r in rows], [at], data["to"], saved["style"], saved["note"],
                          context, hint[:500])[at]


def copy_next_to(source: Path, files: list[str]) -> list[str]:
    """Đặt kết quả cạnh file gốc cho dễ tìm; không ghi đè file nguồn."""
    out = []
    for name in files:
        target = source.with_name(Path(name).name)
        if target.resolve() == source.resolve():
            target = source.with_name(f"sub-{target.name}")
        shutil.copy(name, target)
        out.append(str(target))
    return out
