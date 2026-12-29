"""Một job = một file nguồn. Mỗi bước lưu kết quả trong data/jobs/<id> nên chạy lại không làm lại từ đầu."""

import hashlib
import json
import logging
import re
import shutil
from pathlib import Path

from . import config, media, segment, subtitles, transcribe, translate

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


def load_cues(source: Path, folder: Path, language: str = "") -> tuple[list[dict], str, dict]:
    """(phụ đề gốc, mã ngôn ngữ, thông tin file). File .srt/.vtt thì đọc thẳng."""
    saved = read_json(folder / "cues.json")
    if source.suffix.lower() in SUBTITLE_FILES:
        info = {"duration": 0, "width": 0, "height": 0, "audio": False}
        if saved is None:
            saved = {"language": language or "auto", "asked": language, "cues": subtitles.read(source)}
    else:
        info = media.probe(source)
        model = config.get("WHISPER_MODEL", "large-v3-turbo")
        if saved is None or saved.get("model") != model or saved.get("asked") != language:
            if not info["audio"]:
                raise RuntimeError("File không có tiếng nên không tạo được phụ đề")
            log.info("Đang tách âm thanh")
            audio = media.extract_audio(source, folder / "audio.wav")
            heard = transcribe.transcribe(audio, language, info["duration"])
            audio.unlink(missing_ok=True)
            cues = segment.segment(heard["words"])
            if not cues:
                raise RuntimeError("Không nghe thấy lời nói nào trong file")
            saved = {"language": heard["language"], "asked": language, "model": model, "cues": cues}
            for old in folder.glob("lines-*.json"):  # phụ đề gốc đổi thì bản dịch cũ không còn khớp
                old.unlink()
            (folder / "context.json").unlink(missing_ok=True)
    write_json(folder / "cues.json", saved)
    return saved["cues"], saved["language"], info


def make(source: Path, to: str = "", source_language: str = "", style: str = "natural", note: str = "",
         bilingual: bool = False, fix: bool = False, look: str = "clean", burn: bool = False) -> dict:
    """Trả về {id, language, files, warnings}. `to` rỗng thì chỉ tạo phụ đề tiếng gốc."""
    source = Path(source)
    if not source.is_file():
        raise RuntimeError(f"Không thấy file {source}")
    ident = job_id(source)
    folder = job_dir(ident)
    cues, language, info = load_cues(source, folder, source_language)
    lines = None
    if to:
        saved_path = folder / f"lines-{tag(to)}.json"
        saved = read_json(saved_path, {})
        if saved.get("style") != style or saved.get("note") != note:
            saved = {}
        lines = saved.get("lines", [])
        if len(lines) < len(cues) or not saved.get("complete"):
            context_path = folder / "context.json"
            context = read_json(context_path, {})
            if context.get("for") != [to, note]:
                log.info("AI đang đọc cả video để nắm ngữ cảnh")
                context = {"for": [to, note], "data": translate.analyze(cues, to, note)}
                write_json(context_path, context)

            def keep(done, complete=False):
                write_json(saved_path, {"language": to, "style": style, "note": note, "lines": done, "complete": complete})

            lines = translate.translate(cues, to, style, note, context["data"], lines[:len(cues)], keep)
            lines = translate.shorten(cues, lines, to)
            keep(lines, complete=True)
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
    lines = read_json(folder / f"lines-{tag(data['to'])}.json")["lines"] if data["to"] else None
    return data, cues, lines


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
    for i, text in edits.items():
        text = " ".join(text.split())
        if 0 <= i < len(cues) and text:
            if lines is None:
                cues[i]["text"] = text
            else:
                lines[i] = text
    if lines is None:
        write_json(folder / "cues.json", {**read_json(folder / "cues.json"), "cues": cues})
    else:
        path = folder / f"lines-{tag(data['to'])}.json"
        write_json(path, {**read_json(path), "lines": lines})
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
