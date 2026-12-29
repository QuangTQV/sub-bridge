"""Một job = một file nguồn. Mỗi bước lưu kết quả trong data/jobs/<id> nên chạy lại không làm lại từ đầu."""

import hashlib
import json
import logging
import re
import shutil
from pathlib import Path

from . import config, media, segment, separate, speakers as voices, subtitles, transcribe, translate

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


def load_cues(source: Path, folder: Path, language: str = "", speakers: int = 0,
              music: bool = False) -> tuple[list[dict], str, dict]:
    """(phụ đề gốc, mã ngôn ngữ, thông tin file). File .srt/.vtt thì đọc thẳng.
    speakers: 0 = không phân biệt, -1 = tự đoán số người, N = đúng N người. music: tách giọng khỏi nhạc trước khi nghe."""
    saved = read_json(folder / "cues.json")
    if source.suffix.lower() in SUBTITLE_FILES:
        if speakers:
            raise RuntimeError("File phụ đề không có tiếng nên không phân biệt được người nói")
        if saved is None:
            saved = {"language": language or "auto", "asked": language, "cues": subtitles.read(source)}
            write_json(folder / "cues.json", saved)
        return saved["cues"], saved["language"], {"duration": 0, "width": 0, "height": 0, "audio": False}

    info = media.probe(source)
    model = config.get("WHISPER_MODEL", "large-v3-turbo")
    wanted = {"model": model, "asked": language, "speakers": speakers, "music": music}
    if saved and all(saved.get(k, 0) == v for k, v in wanted.items()):
        return saved["cues"], saved["language"], info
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
        heard = {**transcribe.transcribe(audio, language, info["duration"]), "model": model, "asked": language, "music": music}
        write_json(folder / "heard.json", heard)
    if config.get("PUNCTUATE", "1") != "0" and "punctuated" not in heard and segment.unpunctuated(heard["words"]):
        log.info("Lời nghe được thiếu dấu câu, AI đang thêm dấu để ngắt câu đúng chỗ")
        marked = translate.punctuate(heard["words"])
        if marked != heard["words"]:
            heard.update(words=marked, punctuated=True)
            write_json(folder / "heard.json", heard)
    words = segment.rejoin(heard["words"])
    if speakers and words:
        log.info("Đang phân biệt người nói")
        words = voices.assign(words, voices.turns(transcribe.load_wav(audio), speakers))
    audio.unlink(missing_ok=True)
    cues = segment.segment(words)
    if not cues:
        raise RuntimeError("Không nghe thấy lời nói nào trong file")
    saved = {"language": heard["language"], **wanted, "cues": cues}
    # Phụ đề gốc đổi thì bản dịch và bản sửa cũ không còn khớp.
    for old in [*folder.glob("lines-*.json"), *folder.glob("context*.json"), folder / "fixed.json"]:
        old.unlink(missing_ok=True)
    write_json(folder / "cues.json", saved)
    return cues, saved["language"], info


PROFILE_FIELDS = {"people": ("name", "label", "role", "address"), "glossary": ("source", "target")}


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


def _translate(folder: Path, cues: list[dict], to: str, style: str, note: str, review: bool) -> list[str]:
    saved_path = folder / f"lines-{tag(to)}.json"
    saved = read_json(saved_path, {})
    kept = saved.get("kept", {})
    if saved.get("style") != style or saved.get("note") != note:
        saved = {}
    lines = saved.get("lines", [])[:len(cues)]
    reviewed = saved.get("reviewed", False)

    def keep(done, complete=False):
        write_json(saved_path, {"language": to, "style": style, "note": note, "lines": done, "complete": complete,
                                "reviewed": reviewed, "kept": kept})

    if len(lines) < len(cues) or not saved.get("complete") or (review and not reviewed):
        context = load_context(folder, to)
        # Hồ sơ người dùng đã sửa thì không để AI lập lại đè lên.
        if not context or (not context.get("edited") and context.get("for") != [to, note]):
            log.info("AI đang đọc cả video để nắm ngữ cảnh")
            context = {"for": [to, note], "data": translate.analyze(cues, to, note)}
        write_json(folder / f"context-{tag(to)}.json", context)
        lines = translate.translate(cues, to, style, note, context["data"], lines, keep)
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
    _translate(folder, cues, to, saved["style"], saved["note"], review or saved.get("reviewed", False))
    return export(ident)


def make(source: Path, to: str = "", source_language: str = "", style: str = "natural", note: str = "",
         bilingual: bool = False, fix: bool = False, look: str = "clean", burn: bool = False, speakers: int = 0,
         review: bool = False, music: bool = False) -> dict:
    """Trả về {id, language, files, warnings}. `to` rỗng thì chỉ tạo phụ đề tiếng gốc."""
    source = Path(source)
    if not source.is_file():
        raise RuntimeError(f"Không thấy file {source}")
    ident = job_id(source)
    folder = job_dir(ident)
    cues, language, info = load_cues(source, folder, source_language, speakers, music)
    lines = None
    if to:
        lines = _translate(folder, cues, to, style, note, review)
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
    if burn:
        files.append(burn_in(ident))
    warnings = translate.too_long(cues, lines) if lines else []
    return {"id": ident, "language": language, "files": files, "warnings": len(warnings)}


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
