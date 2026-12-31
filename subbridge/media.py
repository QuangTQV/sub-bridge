"""Những việc cần ffmpeg: đọc thông tin, tách âm thanh, gắn phụ đề."""

import re
import subprocess
from functools import lru_cache
from pathlib import Path

import imageio_ffmpeg

from . import config, stop

TEXT_SUBS = ("subrip", "srt", "ass", "ssa", "mov_text", "webvtt", "text")  # dạng ảnh (PGS, VobSub) không lấy ra chữ được
QUIET = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _run(args: list, cwd: Path | None = None) -> subprocess.CompletedProcess:
    return stop.run([imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-y", *map(str, args)], cwd=cwd,
                    text=True, encoding="utf-8", errors="replace")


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
    subs = [{"stream": int(n), "language": lang or "", "text": codec in TEXT_SUBS}
            for n, lang, codec in re.findall(r"Stream #0:(\d+)(?:\[\w+\])?(?:\((\w+)\))?: Subtitle: (\w+)", info)]
    return {"duration": int(h) * 3600 + int(m) * 60 + float(s), "width": width, "height": height,
            "audio": "Audio:" in info, "subs": subs}


def extract_subtitle(source: Path, stream: int, out: Path) -> Path:
    """Lấy một phụ đề chữ có sẵn trong file ra SRT."""
    done = _run(["-i", source, "-map", f"0:{stream}", "-c:s", "srt", out])
    if done.returncode:
        raise RuntimeError("Không lấy được phụ đề có sẵn: " + done.stderr.strip()[-300:])
    return out


def attach(source: Path, srt: Path, language: str, out: Path) -> Path:
    """Đóng phụ đề thành luồng bật tắt được trong MKV. Không nén lại nên nhanh và giữ nguyên chất lượng."""
    own = ["-map", "1:0", "-c", "copy", "-c:s", "srt", "-metadata:s:s:0", f"language={language}",
           "-metadata:s:s:0", f"title=SubBridge {language}", "-disposition:s", "0", "-disposition:s:0", "default"]
    # Giữ cả phụ đề và phông có sẵn; phụ đề dạng ảnh không đổi sang chữ được thì bỏ chúng.
    for old in (["-map", "0:s?", "-map", "0:t?"], []):
        done = _run(["-i", source, "-i", srt, "-map", "0:v?", "-map", "0:a?", *own[:2], *old, *own[2:], out])
        if not done.returncode:
            return out
    raise RuntimeError("Không đóng được phụ đề vào video: " + done.stderr.strip()[-300:])


def extract_audio(source: Path, out: Path, rate: int = 16000, channels: int = 1) -> Path:
    done = _run(["-i", source, "-vn", "-ac", channels, "-ar", rate, "-c:a", "pcm_s16le", out])
    if done.returncode:
        raise RuntimeError("Không tách được âm thanh: " + done.stderr.strip()[-300:])
    return out


def frame(source: Path, at: float) -> bytes:
    """Một khung hình JPEG nhỏ tại giây `at`; rỗng nếu không lấy được."""
    done = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-ss", f"{at:.2f}",
                           "-i", str(source), "-frames:v", "1", "-vf", "scale='min(640,iw)':-2", "-f", "mjpeg", "-q:v", "5", "-"],
                          capture_output=True, creationflags=QUIET)
    return done.stdout


def still(source: Path, ass: Path, at: float) -> bytes:
    """Khung hình JPEG tại giây `at` có vẽ phụ đề, đúng như khi gắn vào video. `ass` tính giờ từ 0."""
    done = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-ss", f"{at:.2f}",
                           "-i", str(source.resolve()), "-frames:v", "1", "-vf", f"ass={ass.name},scale='min(960,iw)':-2",
                           "-f", "mjpeg", "-q:v", "4", "-"], cwd=ass.parent, capture_output=True, creationflags=QUIET)
    if not done.stdout:
        raise RuntimeError("Không lấy được hình ở thời điểm này")
    return done.stdout


def proxy(source: Path, out: Path) -> Path:
    """Bản nhẹ mà trình duyệt nào cũng phát được, chỉ để xem khi sửa."""
    partial = out.with_name("proxy-part.mp4")
    done = _run(["-i", source, "-map", "0:v:0", "-map", "0:a:0?", "-vf", "scale=-2:'min(480,ih)'", "-c:v", "libx264", "-preset",
                 "ultrafast", "-crf", "27", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ac", "2", "-b:a", "128k",
                 "-movflags", "+faststart", partial])
    if done.returncode:
        raise RuntimeError("Không tạo được bản xem thử: " + done.stderr.strip()[-300:])
    partial.replace(out)
    return out


def decode(path: Path, rate: int, effect: str = "") -> bytes:
    """Tiếng của file, dạng int16 mono."""
    done = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-i", str(path), "-vn",
                           *(["-af", effect] if effect else []), "-ac", "1", "-ar", str(rate), "-f", "s16le", "-"],
                          capture_output=True, creationflags=QUIET)
    if done.returncode:
        raise RuntimeError("Không đọc được file tiếng: " + done.stderr.decode("utf-8", "replace").strip()[-300:])
    return done.stdout


def clip(source: Path, start: float, end: float, rate: int, channels: int):
    """Một đoạn tiếng, mảng (channels, n) từ -1 đến 1."""
    import numpy

    done = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-ss", f"{start:.3f}",
                           "-t", f"{end - start:.3f}", "-i", str(source), "-vn", "-ac", str(channels), "-ar", str(rate),
                           "-f", "s16le", "-"], capture_output=True, creationflags=QUIET)
    if done.returncode:
        raise RuntimeError("Không đọc được tiếng của file: " + done.stderr.decode("utf-8", "replace").strip()[-300:])
    return numpy.ascontiguousarray(numpy.frombuffer(done.stdout, numpy.int16).reshape(-1, channels).T, numpy.float32) / 32768


def pitch(source: Path, out: Path, factor: float) -> Path:
    """Đổi cao độ, giữ nguyên thời lượng. Xóa file nguồn."""
    done = _run(["-i", source, "-af", f"aresample=44100,asetrate={round(44100 * factor)},aresample=44100,atempo={1 / factor:.5f}",
                 "-ac", 1, out])
    if done.returncode:
        raise RuntimeError("Không đổi được cao độ giọng đọc: " + done.stderr.strip()[-300:])
    source.unlink()
    return out


X264 = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p"]
QUICK_SYNC = ["-c:v", "h264_qsv", "-preset", "medium", "-global_quality", "18", "-pix_fmt", "nv12"]


@lru_cache
def encoders() -> list[list]:
    """Các cách nén hình, thử lần lượt. Chip đồ họa Intel nhanh hơn mà hình không kém x264 ở mức này; không có thì dùng CPU."""
    if config.get("HARDWARE_VIDEO", "1") == "0":
        return [X264]
    trial = _run(["-f", "lavfi", "-i", "testsrc=size=640x360:rate=25:duration=0.2", *QUICK_SYNC, "-f", "null", "-"])
    return [X264] if trial.returncode else [QUICK_SYNC, X264]


def mix(source: Path, voice: Path, out: Path, info: dict, music: Path | None = None, ass: Path | None = None,
        bed: float = 1.0) -> Path:
    """Trộn giọng đọc với tiếng gốc (tự nhỏ lại khi có giọng đọc), hoặc với nhạc nền `music` đã tách sẵn.
    `bed`: độ to của tiếng gốc, 1 là giữ nguyên."""
    # Nền đã tách giọng vẫn có thể sót vài câu của giọng gốc, nên cũng nhỏ lại khi có giọng đọc.
    sound = (f"[1:a]asplit[say][key];[{'2:a' if music else '0:a:0'}]aresample=44100,volume={bed:.2f},apad[full];"
             f"[full][key]sidechaincompress=threshold=0.008:ratio={1.6 if music else 2.2}:attack=40:release=500[bed];")
    sound += "[bed][say]amix=inputs=2:duration=longest:normalize=0,alimiter=limit=0.95[out]"
    inputs = ["-i", source.resolve(), "-i", voice.resolve(), *(["-i", music.resolve()] if music else [])]
    end = ["-t", f"{info['duration']:.3f}", out.resolve()]
    if not info["width"]:
        attempts = [["-c:a", "libmp3lame", "-b:a", "192k"]]
    else:
        tail = ["-map", "0:v:0", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"]
        # Giữ nguyên hình nếu được; định dạng hình không cho vào MP4 được thì mới nén lại.
        attempts = [["-vf", f"ass={ass.name}", *e, *tail] for e in encoders()] if ass else [["-c:v", "copy", *tail], *([*e, *tail] for e in encoders())]
    for options in attempts:
        done = _run([*inputs, "-filter_complex", sound, "-map", "[out]", *options, *end], cwd=ass.parent if ass else None)
        if not done.returncode:
            return out
    raise RuntimeError("Trộn tiếng thất bại: " + done.stderr.strip()[-300:])


def burn(source: Path, ass: Path, out: Path) -> Path:
    # Chạy ngay trong thư mục chứa file .ass để khỏi phải thoát ký tự đường dẫn Windows trong bộ lọc.
    for encode in encoders():
        done = _run(["-i", source.resolve(), "-vf", f"ass={ass.name}", *encode, "-c:a", "aac", "-b:a", "192k",
                     "-movflags", "+faststart", out.resolve()], cwd=ass.parent)
        if not done.returncode:
            return out
    raise RuntimeError("Gắn phụ đề vào video thất bại: " + done.stderr.strip()[-300:])


PEAKS = 50  # số vạch sóng âm mỗi giây


def peaks(source: Path) -> bytes:
    """Độ to của tiếng, mỗi byte là 1/PEAKS giây, để vẽ sóng âm. Đọc cuốn chiếu nên phim dài không ngốn bộ nhớ."""
    import numpy

    step = 8000 // PEAKS
    process = subprocess.Popen([imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-i", str(source), "-vn", "-ac", "1",
                                "-ar", "8000", "-f", "s16le", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               stdin=subprocess.DEVNULL, creationflags=QUIET)
    found = []
    with process:
        while data := process.stdout.read(step * 2 * 2000):
            sound = numpy.abs(numpy.frombuffer(data[:len(data) // 2 * 2], numpy.int16).astype(numpy.float32))
            found.append(numpy.pad(sound, (0, -len(sound) % step)).reshape(-1, step).max(axis=1))
    if not found:
        raise RuntimeError("File không có tiếng để vẽ sóng âm")
    loud = numpy.concatenate(found)
    top = max(float(numpy.percentile(loud, 99.5)), 1.0)
    return (numpy.clip(loud / top, 0, 1) ** 0.6 * 255).astype(numpy.uint8).tobytes()
