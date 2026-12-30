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


LOOKS = {  # khác với BASE ở những gì; size và margin tính theo % khung hình
    "clean": {"size": 6.2},
    "bold": {"size": 6.8, "color": "#FFE500", "bold": True},
    "box": {"size": 5.8, "border": "box", "bold": True},
    "karaoke": {"size": 6.4, "bold": True},
}
BASE = {"color": "#FFFFFF", "accent": "#FFE500", "edge": "#000000", "border": "outline", "thick": 8, "bold": False, "italic": False,
        "place": "bottom"}
RANGES = {"size": (2, 20), "margin": (0, 45), "thick": (0, 25)}
CHOICES = {"border": ("outline", "box"), "place": ("bottom", "middle", "top")}


def design(look: str, custom: dict | None, width_px: int, height_px: int, font: str = "Segoe UI") -> dict:
    """Kiểu chữ đầy đủ: mẫu có sẵn, đè lên bằng những gì người dùng chỉnh (giá trị sai thì bỏ qua)."""
    tall = height_px > width_px
    out = {**BASE, "font": font, "margin": 20 if tall else 6, **LOOKS.get(look, LOOKS["clean"])}
    if tall:
        out["size"] = round(out["size"] * 1.15, 2)
    for key, value in (custom or {}).items():
        if key in RANGES and isinstance(value, (int, float)) and RANGES[key][0] <= value <= RANGES[key][1]:
            out[key] = value
        elif key in CHOICES and value in CHOICES[key]:
            out[key] = value
        elif key in ("bold", "italic") and isinstance(value, bool):
            out[key] = value
        elif key in ("color", "accent", "edge") and re.fullmatch(r"#[0-9a-fA-F]{6}", str(value)):
            out[key] = value.upper()
        elif key == "font" and re.sub(r"[^\w .-]", "", str(value)).strip():  # dấu phẩy sẽ làm vỡ dòng Style
            out[key] = re.sub(r"[^\w .-]", "", str(value)).strip()[:60]
    return out


def _color(value: str, clear: str = "00") -> str:
    return f"&H{clear}{value[5:7]}{value[3:5]}{value[1:3]}"


def ass(cues, width_px: int, height_px: int, lines=None, bilingual=False, look: str = "clean", font: str = "Segoe UI",
        custom: dict | None = None) -> str:
    """Phụ đề có kiểu dáng để gắn vào video. `karaoke` tô sáng từng từ, chỉ cho phụ đề tiếng gốc."""
    d = design(look, custom, width_px, height_px, font)
    box = d["border"] == "box"
    color, accent = _color(d["color"]), _color(d["accent"])
    size = max(14, round(min(width_px, height_px) * d["size"] / 100))
    # Số đơn vị độ rộng vừa một dòng ở cỡ chữ này (chữ Latin rộng chừng nửa cỡ chữ).
    fit = max(12, min(LINE, int(width_px * 0.9 / (size * 0.52))))
    head = (
        "[Script Info]\nScriptType: v4.00+\nWrapStyle: 2\nScaledBorderAndShadow: yes\n"
        f"PlayResX: {width_px}\nPlayResY: {height_px}\n\n[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, "
        "MarginV, Encoding\n"
        f"Style: Main,{d['font']},{size},{color},{color},{_color(d['edge'], '80' if box else '00')},&H80000000,"
        f"{-1 if d['bold'] else 0},{-1 if d['italic'] else 0},0,0,100,100,0,0,{3 if box else 1},{round(size * d['thick'] / 100)},"
        f"{0 if box or not d['thick'] else 1},{ {'bottom': 2, 'middle': 5, 'top': 8}[d['place']]},"
        f"{round(width_px * 0.04)},{round(width_px * 0.04)},{round(height_px * d['margin'] / 100)},1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")

    def event(start: float, end: float, text: str) -> str:
        return f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Main,,0,0,0,,{text}\n"

    out = []
    for i, cue in enumerate(cues):
        main = lines[i] if lines else cue["text"]
        words = cue.get("words") or []
        if look == "karaoke" and not lines and words and "".join(w[0] for w in words).strip() == main:
            out += _karaoke(cue, fit, event, color, accent)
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


def _karaoke(cue: dict, fit: int, event, color: str, accent: str) -> list[str]:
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
            text += f"{{\\c{accent}&}}{piece}{{\\c{color}&}}" if k == n else piece
        start = cue["start"] if n == 0 else word[1]
        end = words[n + 1][1] if n + 1 < len(words) else cue["end"]
        if end > start:
            out.append(event(start, end, text))
    return out
