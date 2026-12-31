"""Khớp phụ đề với chỗ chuyển cảnh: chữ còn vương vài khung hình sang cảnh sau trông như bị nháy."""

import bisect
import re
from pathlib import Path

from . import media

GAP = 0.08     # hết chữ trước khi sang cảnh, khoảng hai khung hình
LATE = 0.5     # chữ kết thúc lệch chỗ cắt trong tầm này thì kéo về chỗ cắt
EARLY = 0.35   # chữ được hiện sớm hơn lời tối đa chừng này
MISS = 0.12    # và chậm hơn lời tối đa chừng này
SHORTEST = 0.7


def cuts(source: Path) -> list[float]:
    """Mốc giây các chỗ chuyển cảnh."""
    done = media._run(["-i", source, "-an", "-sn", "-vf", "scale=160:-2,select='gt(scene,0.3)',showinfo", "-f", "null", "-"])
    return sorted(float(t) for t in re.findall(r"pts_time:([\d.]+)", done.stderr))


def snap(cues: list[dict], at: list[float]) -> list[dict]:
    """Chỉ dời mép phụ đề, không đổi mốc từng từ. Không cắt vào lúc còn đang nói và không làm phụ đề đè nhau."""
    if not at:
        return cues

    def between(a: float, b: float) -> list[float]:
        return at[bisect.bisect_left(at, a):bisect.bisect_right(at, b)]

    for i, cue in enumerate(cues):
        said = cue.get("words") or []
        first, last = (said[0][1], said[-1][2]) if said else (cue["start"], cue["end"])
        before = cues[i - 1]["end"] if i else 0.0
        after = cues[i + 1]["start"] if i + 1 < len(cues) else float("inf")
        start, end = cue["start"], cue["end"]
        near = [t for t in between(first - EARLY, first + MISS) if t >= before]
        if near:
            start = min(near, key=lambda t: abs(t - first))
        # Lời đã dứt mà chữ còn vương sang cảnh sau, hoặc chữ tắt ngay trước khi hết cảnh.
        near = [t for t in between(max(last, end - LATE), end + LATE) if t <= after and t > start]
        if near:
            end = min(near, key=lambda t: abs(t - end)) - GAP
        if end - start >= min(SHORTEST, cue["end"] - cue["start"]):
            cue["start"], cue["end"] = round(start, 3), round(end, 3)
    return cues
