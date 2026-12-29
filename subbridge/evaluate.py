"""Chấm phụ đề máy làm so với phụ đề chuẩn, để biết một thay đổi làm tốt lên hay kém đi."""

import re
import unicodedata

from .segment import LINE, SPEED, width

GOOD_START = 0.5  # lệch dưới mức này (giây) coi là đúng lúc


def tokens(text: str) -> list[str]:
    """Từ thường, bỏ dấu câu. Chữ Hán, Kana, Thái... không cách từ nên tính từng chữ."""
    text = "".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in unicodedata.normalize("NFC", text.lower()))
    return re.findall(r"[\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff]|"
                      r"[^\s\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff]+", text)


def distance(a: list, b: list) -> int:
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        previous, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (x != y))
    return row[-1]


def error_rate(got: str, wanted: str) -> float:
    """Tỉ lệ từ sai, thiếu, thừa so với bản chuẩn (0 là khớp hoàn toàn)."""
    right = tokens(wanted)
    return distance(right, tokens(got)) / max(1, len(right))


def _windows(cues: list[dict], reference: list[dict], seconds: float = 60):
    """Chia theo thời gian để phim dài vẫn chấm nhanh: mỗi phụ đề thuộc cửa sổ chứa điểm giữa của nó."""
    def bucket(items):
        out: dict[int, list[str]] = {}
        for c in items:
            out.setdefault(int((c["start"] + c["end"]) / 2 // seconds), []).append(c["text"])
        return out

    a, b = bucket(cues), bucket(reference)
    for key in sorted(set(a) | set(b)):
        yield tokens(" ".join(a.get(key, []))), tokens(" ".join(b.get(key, [])))


def compare(cues: list[dict], reference: list[dict]) -> dict:
    """words: tỉ lệ sai chữ; starts: tỉ lệ câu chuẩn có phụ đề bắt đầu đúng lúc;
    hard: tỉ lệ dòng đọc không kịp; wide: tỉ lệ dòng dài quá hai hàng."""
    wrong = total = 0
    for got, right in _windows(cues, reference):
        wrong += distance(right, got)
        total += len(right)
    starts = [c["start"] for c in cues]
    near = sum(any(abs(s - r["start"]) <= GOOD_START for s in starts) for r in reference)
    count = max(1, len(cues))
    return {"words": wrong / max(1, total), "starts": near / max(1, len(reference)),
            "hard": sum(width(c["text"]) / max(0.1, c["end"] - c["start"]) > SPEED * 1.5 for c in cues) / count,
            "wide": sum(width(c["text"]) > LINE * 2 for c in cues) / count,
            "cues": len(cues), "reference": len(reference)}


def report(result: dict) -> str:
    return "\n".join((
        f"Sai chữ so với bản chuẩn   {result['words']:.1%}   (thấp hơn là tốt)",
        f"Bắt đầu đúng lúc (±{GOOD_START}s)   {result['starts']:.1%}   (cao hơn là tốt)",
        f"Dòng đọc không kịp         {result['hard']:.1%}",
        f"Dòng dài quá hai hàng      {result['wide']:.1%}",
        f"Số phụ đề                  {result['cues']} (bản chuẩn {result['reference']})"))
