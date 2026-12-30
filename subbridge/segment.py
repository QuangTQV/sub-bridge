"""Gom từ thành phụ đề dễ đọc, dùng được cho mọi ngôn ngữ.

Mỗi từ: [chữ, bắt đầu, kết thúc, người nói, độ tin, nên ngắt sau từ này]; ba phần đầu là bắt buộc."""

import unicodedata

LINE = 42          # độ rộng một dòng (chữ Hán, Kana, Hangul tính 2)
MAX_SECONDS = 7.0
MIN_SECONDS = 1.0
PAUSE = 0.6        # nghỉ dài hơn thì sang phụ đề mới
BLINK = 0.5        # khoảng trống ngắn hơn giữa hai phụ đề gây nháy, kéo liền lại
SPEED = 17         # số đơn vị độ rộng đọc được mỗi giây
ENDS = ".?!。？！…؟।"
SOFT = ",;:，、；：،"


# Dấu chấm sau những từ này không phải hết câu.
ABBREVIATIONS = {"mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "vs", "etc", "e.g", "i.e", "mt", "gen", "no", "tp", "ths", "ts"}


def sentence_end(word: str) -> bool:
    word = word.strip()
    if not word or word[-1] not in ENDS:
        return False
    stem = word[:-1].lower()
    # Bỏ qua viết tắt và chữ cái đầu tên riêng (J. K.).
    return not (word[-1] == "." and (stem in ABBREVIATIONS or (len(stem) == 1 and stem.isalpha())))


def width(text: str) -> int:
    return sum(0 if unicodedata.category(c).startswith("M") else 2 if unicodedata.east_asian_width(c) in "WF" else 1
               for c in text)


def _join(words: list) -> str:
    return "".join(w[0] for w in words).strip()


def _breaks_after(word: list) -> bool:
    return len(word) > 5 and bool(word[5])


def _split_point(words: list) -> int:
    """Chỗ ngắt đẹp nhất trong cụm quá dài: sau dấu câu hoặc chỗ nghỉ, càng gần cuối càng tốt."""
    total = width(_join(words))
    best, score = len(words) - 1, -1.0
    for k in range(1, len(words)):
        before = width(_join(words[:k]))
        if before < total * 0.4 or before > LINE * 2:
            continue
        last = words[k - 1][0].strip()[-1:]
        value = before / total + (3 if sentence_end(words[k - 1][0]) else 2 if (last and last in SOFT) or _breaks_after(words[k - 1]) else 0)
        value += min(2.0, (words[k][1] - words[k - 1][2]) * 4)
        if value > score:
            best, score = k, value
    return best


def rejoin(words: list) -> list:
    """Máy nghe hay dán một, hai từ đầu câu vào sát đuôi câu trước dù câu đó vài giây sau mới nói.
    Dời chúng về ngay trước phần còn lại của câu, nếu không sẽ có phụ đề cụt hiện quá sớm."""
    out = [list(w) for w in words]
    for i in range(1, len(out)):
        if not sentence_end(out[i - 1][0]) or out[i][1] - out[i - 1][2] > 0.5:
            continue
        for last in range(i, min(i + 2, len(out) - 1)):
            if out[last][0].strip()[-1:] in tuple(ENDS + SOFT):
                break
            if out[last + 1][1] - out[last][2] > 1.0:
                shift = out[last + 1][1] - out[last][2]
                for word in out[i:last + 1]:
                    word[1], word[2] = round(word[1] + shift, 3), round(word[2] + shift, 3)
                break
    return out


def segment(words: list) -> list[dict]:
    cues, buffer = [], []

    def flush(count: int) -> None:
        nonlocal buffer
        part, buffer = buffer[:count], buffer[count:]
        text = _join(part)
        if text:
            cue = {"start": part[0][1], "end": part[-1][2], "text": text, "words": [list(w[:3]) for w in part]}
            if len(part[0]) > 3 and part[0][3]:
                cue["speaker"] = part[0][3]
            sure = [w[4] for w in part if len(w) > 4 and w[4] is not None]
            if sure:  # [trung bình, thấp nhất trong các từ đủ dài để có nghĩa]
                worst = [w[4] for w in part if len(w) > 4 and w[4] is not None and width(w[0].strip()) > 3]
                cue["sure"] = [round(sum(sure) / len(sure), 2), min(worst, default=1)]
            cues.append(cue)

    for word in words:
        other_voice = buffer and len(word) > 3 and word[3] and buffer[-1][3] and word[3] != buffer[-1][3]
        if buffer and (word[1] - buffer[-1][2] > PAUSE or other_voice):
            flush(len(buffer))
        buffer.append(word)
        while len(buffer) > 1 and (width(_join(buffer)) > LINE * 2 or buffer[-1][2] - buffer[0][1] > MAX_SECONDS):
            flush(_split_point(buffer))
        if sentence_end(word[0]) and width(_join(buffer)) >= 15:
            flush(len(buffer))
    flush(len(buffer))
    return retime(cues)


def unpunctuated(words: list) -> bool:
    """Có đoạn dài hơn một phụ đề mà không hề có dấu câu: máy nghe đã bỏ dấu, ngắt dòng sẽ cắt giữa ý."""
    run = 0
    for word in words:
        text = word[0].strip()
        run += width(word[0])
        if text and text[-1] in ENDS + SOFT:
            run = 0
        if run > LINE * 2.5:
            return True
    return False


def crowded(words: list) -> list[tuple[int, int]]:
    """Những đoạn [đầu, cuối) quá dài cho một phụ đề mà không có dấu câu ở giữa: cắt theo độ dài sẽ gãy ý."""
    out, first = [], 0
    for i in range(1, len(words) + 1):
        if i < len(words) and words[i - 1][0].strip()[-1:] not in tuple(ENDS + SOFT) and words[i][1] - words[i - 1][2] <= PAUSE:
            continue
        if width(_join(words[first:i])) > LINE * 2:
            out.append((first, i))
        first = i
    return out


def retime(cues: list[dict]) -> list[dict]:
    """Kéo dài phụ đề ngắn cho kịp đọc, nhưng không đè lên câu sau, và bỏ khoảng trống chớp nháy."""
    for i, cue in enumerate(cues):
        wanted = cue["start"] + max(MIN_SECONDS, width(cue["text"]) / SPEED)
        limit = cues[i + 1]["start"] - 0.05 if i + 1 < len(cues) else wanted
        end = max(cue["end"], min(wanted, limit))
        if i + 1 < len(cues) and end < limit and cues[i + 1]["start"] - end < BLINK:
            end = limit
        cue["end"] = round(end, 3)
    return cues


def wrap(text: str, line: int = LINE) -> list[str]:
    """Chia tối đa hai dòng cân nhau. Ngắt ở khoảng trắng, hoặc giữa các chữ với ngôn ngữ không cách từ."""
    text = " ".join(text.split())
    total = width(text)
    if total <= line:
        return [text] if text else []
    spaced = " " in text
    options = []
    for i in range(1, len(text)):
        before, after = text[i - 1], text[i]
        wide = "W" in (unicodedata.east_asian_width(before), unicodedata.east_asian_width(after))
        if not (after == " " or wide or (not spaced and not unicodedata.category(after).startswith("M"))):
            continue
        if after in ENDS + SOFT:
            continue
        first = width(text[:i].strip())
        cost = abs(total - 2 * first) - (8 if before in ENDS + SOFT else 0)
        options.append((cost, i))
    if not options:
        return [text]
    cut = min(options)[1]
    return [text[:cut].strip(), text[cut:].strip()]
