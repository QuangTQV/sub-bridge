"""Những việc cần ffmpeg: đọc thông tin, tách âm thanh, gắn phụ đề."""

import re
import subprocess
from pathlib import Path

import imageio_ffmpeg

QUIET = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _run(args: list, cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-y", *map(str, args)], cwd=cwd,
                          capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=QUIET)


def probe(path: Path) -> dict:
    """{duration, width, height, audio}; width = 0 nghĩa là file chỉ có tiếng."""
    info = _run(["-i", path]).stderr
    length = re.search(r"Duration: (\d+):(\d+):([\d.]+)", info)
    if not length:
        raise RuntimeError("Không đọc được file, hãy chắc đây là video hoặc âm thanh")
    h, m, s = length.groups()
    # Ảnh bìa trong file mp3 cũng là luồng "Video", bỏ qua.
    video = next((line for line in info.splitlines() if "Video:" in line and "attached pic" not in line), "")
    size = re.search(r" (\d{2,5})x(\d{2,5})", video)
    width, height = (int(size.group(1)), int(size.group(2))) if size else (0, 0)
    if re.search(r"rotation of -?90", info):
        width, height = height, width
    return {"duration": int(h) * 3600 + int(m) * 60 + float(s), "width": width, "height": height,
            "audio": "Audio:" in info}


def extract_audio(source: Path, out: Path, rate: int = 16000, channels: int = 1) -> Path:
    done = _run(["-i", source, "-vn", "-ac", channels, "-ar", rate, "-c:a", "pcm_s16le", out])
    if done.returncode:
        raise RuntimeError("Không tách được âm thanh: " + done.stderr.strip()[-300:])
    return out


def burn(source: Path, ass: Path, out: Path) -> Path:
    # Chạy ngay trong thư mục chứa file .ass để khỏi phải thoát ký tự đường dẫn Windows trong bộ lọc.
    done = _run(["-i", source.resolve(), "-vf", f"ass={ass.name}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
                 "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out.resolve()],
                cwd=ass.parent)
    if done.returncode:
        raise RuntimeError("Gắn phụ đề vào video thất bại: " + done.stderr.strip()[-300:])
    return out
