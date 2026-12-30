"""Một job = một file nguồn. Mỗi bước lưu kết quả trong data/jobs/<id> nên chạy lại không làm lại từ đầu."""

import hashlib
import json
import logging
import re
import shutil
from pathlib import Path

from . import config, doubt, dub, media, segment, separate, speakers as voices, subtitles, transcribe, translate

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
    if saved and all((saved.get(k) or 0) == (v or 0) for k, v in wanted.items()):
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
    if config.get("PUNCTUATE", "1") != "0" and "punctuated" not in heard and segment.unpunctuated(heard["words"]):
        log.info("Lời nghe được thiếu dấu câu, AI đang thêm dấu để ngắt câu đúng chỗ")
        marked = translate.punctuate(heard["words"])
        if marked != heard["words"]:
            heard.update(words=marked, punctuated=True)
            write_json(folder / "heard.json", heard)
    if config.get("PUNCTUATE", "1") != "0" and "split" not in heard:
        heard.update(words=translate.split_long(heard["words"]), split=True)
        write_json(folder / "heard.json", heard)
    words = segment.rejoin(heard["words"])
    if speakers and words:
        log.info("Đang phân biệt người nói")
        words = voices.assign(words, voices.turns(transcribe.load_wav(audio), speakers))
    audio.unlink(missing_ok=True)
    cues = segment.segment(words)
    if not cues:
        raise RuntimeError("Không nghe thấy lời nói nào trong file")
    return _replace_cues(folder, cues, {"language": heard["language"], **wanted}), heard["language"], info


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


def _overlay(cues: list[dict], lines: list[str], kept: dict) -> list[str]:
    """Đủ một dòng cho mỗi phụ đề (chưa dịch tới thì để câu gốc), dòng sửa tay luôn thắng."""
    out = lines[:len(cues)] + [c["text"] for c in cues[len(lines):]]
    for key, text in kept.items():
        if int(key) < len(out):
            out[int(key)] = text
    return out


def _translate(folder: Path, cues: list[dict], to: str, style: str, note: str, review: bool, see=None) -> list[str]:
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
            context = {"for": [to, note], "data": clean_profile(translate.analyze(cues, to, note))}
        write_json(context_path, context)
        lines = translate.translate(cues, to, style, note, context["data"], lines, keep, see)
        if review and not reviewed:
            log.info("AI đang soát lại bản dịch")
            lines = translate.review(cues, lines, to, context["data"], note)
            reviewed = True
        lines = translate.shorten(cues, lines, to)
        lines = _overlay(cues, lines, kept)
        keep(lines, complete=True)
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
               _eyes(Path(data["source"]), data["info"], cues) if saved.get("vision") else None)
    return export(ident)


def _eyes(source: Path, info: dict, cues: list[dict]):
    """Hàm lấy ảnh lúc nói câu i, None nếu file không có hình."""
    if not info["width"] or not source.exists():
        return None
    return lambda i: media.frame(source, (cues[i]["start"] + cues[i]["end"]) / 2)


def make(source: Path, to: str = "", source_language: str = "", style: str = "natural", note: str = "",
         bilingual: bool = False, fix: bool = False, look: str = "clean", burn: bool = False, speakers: int = 0,
         review: bool = False, music: bool = False, vision: bool = False, voice: str = "", track: str = "", soft: bool = False) -> dict:
    """Trả về {id, language, files, warnings}. `to` rỗng thì chỉ tạo phụ đề tiếng gốc.
    vision: cho AI xem hình những câu khó hiểu. voice: "over" (thuyết minh) hoặc "replace" (thay hẳn giọng gốc).
    track: "auto" hoặc mã tiếng để dùng phụ đề có sẵn trong file. soft: xuất thêm MKV có phụ đề bật tắt được."""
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
        lines = _translate(folder, cues, to, style, note, review, _eyes(source, info, cues) if vision else None)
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

    project = {"id": ident, "name": source.stem, "source": str(source.resolve()), "to": to, "language": language,
               "bilingual": bilingual, "look": look, "info": info, "files": []}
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
                                            config.get("FONT", "Segoe UI"))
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
    clips = dub.speech(spoken, data["to"], people, folder / "voice")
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
    media.mix(source, speech, out, info, music, folder / "burn.ass" if burned and info["width"] else None)
    speech.unlink(missing_ok=True)
    data = read_json(folder / "project.json")
    data["files"] = [*[f for f in data["files"] if f != out.name], out.name]
    write_json(folder / "project.json", data)
    return str(out)


def edit(ident: str, edits: dict[int, str]) -> None:
    """Lưu các dòng người dùng sửa tay rồi xuất lại."""
    data, cues, lines = project(ident)
    folder = job_dir(ident)
    edits = {i: " ".join(t.split()) for i, t in edits.items() if 0 <= i < len(cues) and t.split()}
    if lines is None:
        for i, text in edits.items():
            cues[i]["text"] = text
        write_json(folder / "cues.json", {**read_json(folder / "cues.json"), "cues": cues})
    else:
        path = folder / f"lines-{tag(data['to'])}.json"
        saved = read_json(path)
        for i, text in edits.items():
            saved.setdefault("kept", {})[str(i)] = text
            if i < len(saved["lines"]):
                saved["lines"][i] = text
        write_json(path, saved)
    export(ident)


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
