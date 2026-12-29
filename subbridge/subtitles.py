"""Đọc, ghi SRT / VTT / ASS."""

import re
from pathlib import Path

from .segment import LINE, width, wrap


def stamp(seconds: float, sep: str = ",") -> str:
    ms = max(0, round(seconds * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}{sep}{ms % 1000:03d}"


def _blocks(cues: list[dict], lines: list[str] | None, bilingual: bool):
    for i, cue in enumerate(cues):
        text = wrap(lines[i] if lines else cue["text"])
        if bilingual and lines:
            text += wrap(cue["text"], LINE * 2)
        if text:
            yield cue, text


def srt(cues, lines=None, bilingual=False) -> str:
    return "".join(f"{n}\n{stamp(c['start'])} --> {stamp(c['end'])}\n" + "\n".join(text) + "\n\n"
                   for n, (c, text) in enumerate(_blocks(cues, lines, bilingual), 1))


def vtt(cues, lines=None, bilingual=False) -> str:
    def safe(line: str) -> str:
        return line.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    return "WEBVTT\n\n" + "".join(f"{stamp(c['start'], '.')} --> {stamp(c['end'], '.')}\n" + "\n".join(map(safe, text)) + "\n\n"
                                  for c, text in _blocks(cues, lines, bilingual))


def read(path: Path) -> list[dict]:
    """Đọc phụ đề có sẵn (.srt, .vtt) để dịch."""
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-16", "cp1252"):
        if encoding == "utf-16" and not raw.startswith((b"\xff\xfe", b"\xfe\xff")):
            continue
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", errors="replace")
    time = r"(?:(\d+):)?(\d\d):(\d\d)[,.](\d{3})"
    cues = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        rows = block.strip().split("\n")
        for i, row in enumerate(rows):
            found = re.match(rf"\s*{time}\s*-->\s*{time}", row)
            if found:
                g = [int(x or 0) for x in found.groups()]
                start, end = (g[k] * 3600 + g[k + 1] * 60 + g[k + 2] + g[k + 3] / 1000 for k in (0, 4))
                body = " ".join(re.sub(r"<[^>]*>|\{\\[^}]*\}", "", r).strip() for r in rows[i + 1:]).strip()
                if body:
                    cues.append({"start": start, "end": end, "text": body, "words": []})
                break
    if not cues:
        raise RuntimeError("Không đọc được dòng phụ đề nào trong file")
    return cues


def _ass_time(seconds: float) -> str:
    cs = max(0, round(seconds * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def _escape(text: str) -> str:
    # Dấu ngoặc nhọn và gạch chéo ngược là lệnh của ASS.
    return text.replace("\\", "⧵").replace("{", "(").replace("}", ")")


LOOKS = {  # tên: (cỡ chữ theo chiều cao, màu chữ, kiểu nền 1=viền 3=hộp)
    "clean": (0.062, "&H00FFFFFF", 1),
    "bold": (0.068, "&H0000E5FF", 1),
    "box": (0.058, "&H00FFFFFF", 3),
    "karaoke": (0.064, "&H00FFFFFF", 1),
}


def ass(cues, width_px: int, height_px: int, lines=None, bilingual=False, look: str = "clean", font: str = "Segoe UI") -> str:
    """Phụ đề có kiểu dáng để gắn vào video. `karaoke` tô sáng từng từ, chỉ cho phụ đề tiếng gốc."""
    ratio, color, border = LOOKS.get(look, LOOKS["clean"])
    short = min(width_px, height_px)
    size = max(14, round(short * ratio * (1.15 if height_px > width_px else 1)))
    margin = round(height_px * (0.2 if height_px > width_px else 0.06))
    # Số đơn vị độ rộng vừa một dòng ở cỡ chữ này (chữ Latin rộng chừng nửa cỡ chữ).
    fit = max(12, min(LINE, int(width_px * 0.9 / (size * 0.52))))
    head = (
        "[Script Info]\nScriptType: v4.00+\nWrapStyle: 2\nScaledBorderAndShadow: yes\n"
        f"PlayResX: {width_px}\nPlayResY: {height_px}\n\n[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, "
        "MarginV, Encoding\n"
        f"Style: Main,{font},{size},{color},{color},{'&H80000000' if border == 3 else '&H00000000'},&H80000000,"
        f"{-1 if look != 'clean' else 0},0,0,0,100,100,0,0,{border},{max(1, round(size * 0.08))},{0 if border == 3 else 1},"
        f"2,{round(width_px * 0.04)},{round(width_px * 0.04)},{margin},1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")

    def event(start: float, end: float, text: str) -> str:
        return f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Main,,0,0,0,,{text}\n"

    out = []
    for i, cue in enumerate(cues):
        main = lines[i] if lines else cue["text"]
        words = cue.get("words") or []
        if look == "karaoke" and not lines and words and "".join(w[0] for w in words).strip() == main:
            out += _karaoke(cue, fit, event)
            continue
        # Dài quá hai dòng thì để libass tự xuống dòng tiếp, không cắt chữ.
        rows = wrap(main, fit)
        text = "\\N".join(_escape(r) for r in rows)
        if any(width(r) > fit * 1.3 for r in rows):
            text = "{\\q0}" + _escape(main)
        if bilingual and lines:
            text += f"\\N{{\\fs{round(size * 0.68)}\\c&H00D0D0D0&}}" + _escape(cue["text"])
        out.append(event(cue["start"], cue["end"], text))
    return head + "".join(out)


def _karaoke(cue: dict, fit: int, event) -> list[str]:
    words = cue["words"]
    rows = wrap(cue["text"], fit)
    used, breaks, count = 0, len(words), 0
    for k, word in enumerate(words):  # từ đầu tiên của dòng hai
        count += len(word[0].replace(" ", ""))
        if len(rows) > 1 and count >= len(rows[0].replace(" ", "")):
            breaks = k + 1
            break
    out = []
    for n, word in enumerate(words):
        text = ""
        for k, other in enumerate(words):
            piece = _escape(other[0].lstrip() if k in (0, breaks) else other[0])
            if k == breaks:
                text += "\\N"
            text += f"{{\\c&H0000E5FF&}}{piece}{{\\c&H00FFFFFF&}}" if k == n else piece
        start = cue["start"] if n == 0 else word[1]
        end = words[n + 1][1] if n + 1 < len(words) else cue["end"]
        if end > start:
            out.append(event(start, end, text))
    return out
