"""Hồ sơ dùng chung cho nhiều tập của một bộ phim: nhân vật, cách xưng hô, thuật ngữ. Tập sau dịch theo tập trước."""

import json
import re
import unicodedata
from pathlib import Path

from . import config


def _file(name: str) -> Path:
    plain = unicodedata.normalize("NFC", name).strip().lower()
    safe = re.sub(r"[^\w-]+", "-", plain).strip("-")[:60] or "series"
    return config.data_dir() / "series" / f"{safe}.json"


def _read(name: str) -> dict:
    try:
        data = json.loads(_file(name).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def names() -> list[str]:
    found = []
    for path in (config.data_dir() / "series").glob("*.json"):
        try:
            found.append(str(json.loads(path.read_text(encoding="utf-8"))["name"]))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return sorted(found)


def load(name: str, to: str) -> dict:
    """{people, glossary} đã biết khi dịch sang tiếng này, rỗng nếu là tập đầu."""
    return _read(name).get("languages", {}).get(to.strip().lower(), {})


def merge(known: dict, new: dict, edited: bool = False) -> dict:
    """Bổ sung điều mới gặp. Điều đã có được giữ, trừ khi người dùng vừa tự sửa."""
    out = {}
    for key, ident in (("people", "name"), ("glossary", "source")):
        rows = {str(r.get(ident, "")).strip().lower(): dict(r) for r in known.get(key, []) if r.get(ident)}
        for row in new.get(key, []):
            row = {k: v for k, v in row.items() if k != "label" and v}  # nhãn S1, S2 chỉ đúng trong một tập
            name = str(row.get(ident, "")).strip().lower()
            if name:
                old = rows.get(name, {})
                rows[name] = {**old, **row} if edited else {**row, **old}
        out[key] = list(rows.values())[-300:]
    return out


def learn(name: str, to: str, profile: dict, edited: bool = False) -> None:
    path = _file(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = _read(name)
    languages = data.get("languages", {})
    key = to.strip().lower()
    languages[key] = merge(languages.get(key, {}), profile, edited)
    partial = path.with_suffix(".part")
    partial.write_text(json.dumps({"name": data.get("name") or name.strip(), "languages": languages}, ensure_ascii=False, indent=1), encoding="utf-8")
    partial.replace(path)
