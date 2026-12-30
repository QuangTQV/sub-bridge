"""Tải video từ link bằng yt-dlp. Chỉ dùng với video bạn được phép tải."""

import hashlib
import json
import logging
import re
import shutil
from pathlib import Path

import imageio_ffmpeg

from . import config, pipeline, segment, stop, subtitles, translate

log = logging.getLogger("subbridge.fetch")


def is_link(text: str) -> bool:
    return text.lower().startswith(("http://", "https://"))


def _library(url: str):
    if not is_link(url):
        raise RuntimeError("Link phải bắt đầu bằng http:// hoặc https://")
    try:
        import yt_dlp
    except ImportError:
        raise RuntimeError("Cần cài thêm yt-dlp để tải từ link: pip install yt-dlp") from None
    return yt_dlp


def _runtimes() -> dict:
    # YouTube cần một bộ chạy JavaScript trên máy, thiếu thì thường bị từ chối (403).
    return {name: {} for name in ("deno", "node") if shutil.which(name)}


def _pick(info: dict, wanted: str) -> tuple[str, dict, bool] | None:
    """(mã tiếng, bản phụ đề, do máy nghe). Ưu tiên bản người làm ở đúng tiếng gốc, rồi tới bản máy nghe, cuối cùng là tiếng khác."""
    def usable(tracks):
        out = {}
        for code, formats in (tracks or {}).items():
            best = next((f for ext in ("json3", "vtt", "srt") for f in formats or [] if f.get("ext") == ext and f.get("url")), None)
            if best and code != "live_chat":
                out[code] = best
        return out

    def match(tracks, language):
        base = language.split("-")[0].lower()
        return next((c for c in sorted(tracks, key=len) if base and c.split("-")[0].lower() == base), None)

    manual, auto = usable(info.get("subtitles")), usable(info.get("automatic_captions"))
    original = next((c for c in auto if c.endswith("-orig")), "")
    spoken = wanted or info.get("language") or original
    if code := match(manual, spoken):
        return code, manual[code], False
    if original and (not wanted or match({original: 1}, wanted)):
        return original.removesuffix("-orig"), auto[original], True
    if not spoken and (code := match(manual, "en") or next(iter(manual), None)):
        return code, manual[code], False
    return None


def _timed(events: list, spaced: bool) -> list:
    """Phụ đề máy nghe của YouTube (json3) -> từng từ có mốc giờ, dạng giống kết quả nhận diện."""
    out = []
    for event in events:
        start = event.get("tStartMs", 0) / 1000
        for n, seg in enumerate(event.get("segs") or []):
            text = seg.get("utf8", "")
            if not text.strip() or re.fullmatch(r"\s*(>>|\[[^\]]*\])\s*", text):
                continue
            text = text.replace("\n", " ").rstrip()
            out.append([" " + text.lstrip() if spaced and n == 0 else text, round(start + seg.get("tOffsetMs", 0) / 1000, 3), 0.0, None, 1.0])
    out.sort(key=lambda w: w[1])
    for i, word in enumerate(out):
        word[2] = round(min(word[1] + 0.6, out[i + 1][1] if i + 1 < len(out) else word[1] + 0.6), 3)
    return out


def _cues(raw: bytes, kind: str, language: str, heard: bool, folder: Path) -> list[dict]:
    if kind != "json3":
        path = folder / f"raw.{kind}"
        path.write_bytes(raw)
        return subtitles.read(path)
    events = json.loads(raw).get("events") or []
    if heard:
        words = _timed(events, language.split("-")[0] not in ("ja", "zh", "th", "lo", "km", "my"))
        if config.get("PUNCTUATE", "1") != "0":
            if segment.unpunctuated(words):
                log.info("Lời nghe được thiếu dấu câu, AI đang thêm dấu để ngắt câu đúng chỗ")
                words = translate.punctuate(words)
            words = translate.split_long(words)
        return segment.segment(segment.rejoin(words))
    cues = []
    for event in events:
        text = " ".join("".join(s.get("utf8", "") for s in event.get("segs") or []).split())
        if text and event.get("dDurationMs"):
            start = event["tStartMs"] / 1000
            cues.append({"start": start, "end": round(start + event["dDurationMs"] / 1000, 3), "text": text, "words": []})
    return cues


def captions(url: str, language: str = "") -> tuple[Path, str] | None:
    """(file .srt, mã tiếng) từ phụ đề có sẵn của trang, không tải video. None nếu trang không có."""
    yt_dlp = _library(url)
    folder = config.data_dir() / "uploads" / hashlib.sha1(f"{url} {language}".encode()).hexdigest()[:12]
    ready = pipeline.read_json(folder / "captions.json")
    if ready and (folder / ready["file"]).is_file():
        return folder / ready["file"], ready["language"]
    log.info("Đang tìm phụ đề có sẵn của video")
    try:
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True, "js_runtimes": _runtimes()}) as loader:
            info = loader.extract_info(url, download=False)
            found = _pick(info, language)
            raw = loader.urlopen(found[1]["url"]).read() if found else b""
    except (yt_dlp.utils.YoutubeDLError, OSError) as error:
        log.warning("Không lấy được phụ đề có sẵn: %s", str(error)[-200:])
        return None
    if found:
        folder.mkdir(parents=True, exist_ok=True)
        try:
            cues = _cues(raw, found[1]["ext"], found[0], found[2], folder)
        except (ValueError, RuntimeError) as error:
            log.warning("Không lấy được phụ đề có sẵn: %s", error)
            return None
        if cues:
            name = (re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", info.get("title") or "video").strip(". ")[:100] or "video") + ".srt"
            (folder / name).write_text(subtitles.srt(cues), encoding="utf-8")
            pipeline.write_json(folder / "captions.json", {"file": name, "language": found[0]})
            return folder / name, found[0]
    log.info("Video không có phụ đề dùng được nên sẽ nghe từ đầu")
    return None


def download(url: str) -> Path:
    """Đường dẫn file đã tải; link đã tải rồi thì dùng lại."""
    yt_dlp = _library(url)
    folder = config.data_dir() / "uploads" / hashlib.sha1(url.encode()).hexdigest()[:12]
    ready = folder / "ready.txt"
    if ready.exists() and (folder / ready.read_text(encoding="utf-8")).is_file():
        return folder / ready.read_text(encoding="utf-8")
    shown = [-10]

    def progress(state):
        stop.check()
        total = state.get("total_bytes") or state.get("total_bytes_estimate")
        percent = int(100 * state.get("downloaded_bytes", 0) / total) if total else 0
        if percent >= shown[0] + 10 or percent < shown[0]:
            shown[0] = percent
            log.info("Đang tải video %s%%", percent)

    options = {"format": "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080]/bv*+ba/b", "noplaylist": True, "quiet": True,
               "no_warnings": True, "noprogress": True, "windowsfilenames": True, "progress_hooks": [progress],
               "outtmpl": str(folder / "%(title).100s.%(ext)s"), "ffmpeg_location": imageio_ffmpeg.get_ffmpeg_exe()}
    options["js_runtimes"] = _runtimes()
    log.info("Đang mở link")
    try:
        with yt_dlp.YoutubeDL(options) as loader:
            info = loader.extract_info(url)
    except yt_dlp.utils.DownloadError as error:
        hint = "" if options["js_runtimes"] else " (YouTube cần máy có cài Node.js hoặc Deno)"
        raise RuntimeError(f"Không tải được video{hint}: {str(error)[-300:]}") from None
    done = info.get("requested_downloads") or []
    if not done:
        raise RuntimeError("Link này không có một video cụ thể để tải")
    path = Path(done[0]["filepath"])
    ready.write_text(path.name, encoding="utf-8")
    return path
