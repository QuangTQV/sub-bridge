"""Tải video từ link bằng yt-dlp. Chỉ dùng với video bạn được phép tải."""

import hashlib
import logging
import shutil
from pathlib import Path

import imageio_ffmpeg

from . import config

log = logging.getLogger("subbridge.fetch")


def is_link(text: str) -> bool:
    return text.lower().startswith(("http://", "https://"))


def download(url: str) -> Path:
    """Đường dẫn file đã tải; link đã tải rồi thì dùng lại."""
    if not is_link(url):
        raise RuntimeError("Link phải bắt đầu bằng http:// hoặc https://")
    try:
        import yt_dlp
    except ImportError:
        raise RuntimeError("Cần cài thêm yt-dlp để tải từ link: pip install yt-dlp") from None

    folder = config.data_dir() / "uploads" / hashlib.sha1(url.encode()).hexdigest()[:12]
    ready = folder / "ready.txt"
    if ready.exists() and (folder / ready.read_text(encoding="utf-8")).is_file():
        return folder / ready.read_text(encoding="utf-8")
    shown = [-10]

    def progress(state):
        total = state.get("total_bytes") or state.get("total_bytes_estimate")
        percent = int(100 * state.get("downloaded_bytes", 0) / total) if total else 0
        if percent >= shown[0] + 10 or percent < shown[0]:
            shown[0] = percent
            log.info("Đang tải video %s%%", percent)

    options = {"format": "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080]/bv*+ba/b", "noplaylist": True, "quiet": True,
               "no_warnings": True, "noprogress": True, "windowsfilenames": True, "progress_hooks": [progress],
               "outtmpl": str(folder / "%(title).100s.%(ext)s"), "ffmpeg_location": imageio_ffmpeg.get_ffmpeg_exe()}
    # YouTube cần một bộ chạy JavaScript trên máy, thiếu thì thường bị từ chối (403).
    options["js_runtimes"] = {name: {} for name in ("deno", "node") if shutil.which(name)}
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
