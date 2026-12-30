"""Ngôn ngữ giao diện web. Code viết tiếng Việt; EN dịch cả câu, `{}` khớp với phần thay đổi trong câu.
Có câu mới mà quên dịch thì test sẽ báo."""

import os
import re
from functools import lru_cache

from .words import EN

LANGUAGES = ("vi", "en")


def language() -> str:
    return "en" if os.environ.get("UI_LANG") == "en" else "vi"


def guess(accepted: str) -> None:
    """Chưa ai chọn thì theo ngôn ngữ trình duyệt; không lưu lại."""
    if not os.environ.get("UI_LANG") and accepted:
        os.environ["UI_LANG"] = "vi" if re.search(r"\bvi\b", accepted.lower()) else "en"


@lru_cache
def _patterns() -> list:
    # Câu có nhiều chữ cố định xét trước, để mẫu ngắn không nuốt mất câu dài.
    keys = sorted((k for k in EN if "{}" in k), key=lambda k: -len(k))
    return [(re.compile("(.*?)".join(map(re.escape, k.split("{}"))), re.S), EN[k]) for k in keys]


def tr(text: str) -> str:
    """Dịch một câu hoàn chỉnh (đã điền số liệu) sang ngôn ngữ giao diện; câu lạ thì giữ nguyên."""
    if language() == "vi" or not text:
        return text
    if text in EN:
        return EN[text]
    for pattern, target in _patterns():
        found = pattern.fullmatch(text)
        if found:
            parts = target.split("{}")
            return "".join(p + g for p, g in zip(parts, [*map(tr, found.groups()), ""]))
    return text


def fill(template: str) -> str:
    """Dịch các đoạn đặt trong [[...]] của một khuôn HTML cố định."""
    return re.sub(r"\[\[(.*?)\]\]", lambda m: tr(m.group(1)), template, flags=re.S)
