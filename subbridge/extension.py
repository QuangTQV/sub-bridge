"""Các lệnh dành cho tiện ích trình duyệt (thư mục extension/): tìm, tạo và lấy phụ đề theo link trang đang xem."""

import re
import threading
from urllib.parse import parse_qs, urlsplit

from . import config, fetch, pipeline

LOCK = threading.RLock()
TASKS: dict[str, dict] = {}  # link -> việc gần nhất; chỉ giữ trong lúc máy chủ chạy


def canonical(url: str) -> str:
    """Cùng một video thì ra cùng một link, bỏ mốc giờ, danh sách phát và mã theo dõi."""
    url = str(url).strip()
    if not fetch.is_link(url) or len(url) > 2000:
        raise ValueError("Link phải bắt đầu bằng http:// hoặc https://")
    parts = urlsplit(url)
    host, path = (parts.hostname or "").lower(), parts.path
    found = None
    if host == "youtu.be":
        found = path[1:12]
    elif re.fullmatch(r"(.+\.)?youtube(-nocookie)?\.com", host):
        found = parse_qs(parts.query).get("v", [""])[0] or (re.match(r"/(?:shorts|embed|live)/([\w-]{11})", path) or ["", ""])[1]
    if found and re.fullmatch(r"[\w-]{11}", found):
        return f"https://www.youtube.com/watch?v={found}"
    return url.split("#")[0]


def _links():
    return config.data_dir() / "links.json"


def remember(url: str, ident: str, quick: bool = False) -> None:
    with LOCK:
        links = pipeline.read_json(_links(), {})
        old = [j for j in links.get(url, []) if j["id"] != ident]
        links[url] = [{"id": ident, "quick": quick}, *old][:10]
        pipeline.write_json(_links(), links)


def _same(a: str, b: str) -> bool:
    return pipeline.tag(a).split("-")[0] == pipeline.tag(b).split("-")[0]


def languages(ident: str) -> list[str]:
    """Các tiếng đã có của một job: tiếng gốc trước, rồi các bản dịch đã xong."""
    folder = pipeline.job_dir(ident)
    cues = pipeline.read_json(folder / "cues.json")
    if not cues:
        return []
    done = [pipeline.read_json(p) for p in sorted(folder.glob("lines-*.json"))]
    return [cues["language"], *(d["language"] for d in done if d.get("complete"))]


def find(url: str, to: str) -> dict:
    """{job, languages, task}: phụ đề đã có cho link này. Bản nghe cả video được ưu tiên hơn bản lấy phụ đề có sẵn."""
    url, best, have = canonical(url), None, []
    with LOCK:
        known, task = pipeline.read_json(_links(), {}).get(url, []), dict(TASKS.get(url, {}))
    for item in sorted(known, key=lambda j: j["quick"]):
        folder = pipeline.job_dir(item["id"])
        data, tongues = pipeline.read_json(folder / "project.json"), languages(item["id"])
        if not data or not tongues:
            continue  # job đã bị xóa
        have += [t for t in tongues if t not in have]
        if best is None and (not to or any(pipeline.tag(t) == pipeline.tag(to) for t in tongues[1:]) or _same(tongues[0], to)):
            best = {"id": item["id"], "name": data["name"], "quick": item["quick"], "version": _version(item["id"], to)}
    return {"job": best, "languages": have, "task": task or None}


def _lines_file(ident: str, to: str):
    return pipeline.job_dir(ident) / f"lines-{pipeline.tag(to)}.json"


def _version(ident: str, to: str) -> str:
    """Đổi khi phụ đề đổi, để tiện ích biết lúc nào cần lấy lại."""
    files = (pipeline.job_dir(ident) / "cues.json", _lines_file(ident, to))
    return "-".join(str(p.stat().st_mtime_ns) for p in files if p.exists())


def track(ident: str, to: str) -> dict:
    """Phụ đề để hiện đè lên video, kể cả khi mới dịch được một phần. text rỗng là chưa có bản dịch."""
    saved = pipeline.read_json(pipeline.job_dir(ident) / "cues.json")
    if not saved:
        return {"id": ident, "language": "", "translated": False, "version": "", "rows": []}
    version, cues, lines, kept = _version(ident, to), saved["cues"], [], {}
    mine = pipeline.read_json(_lines_file(ident, to)) if to else None
    if mine:
        lines, kept = mine["lines"], mine.get("kept", {})
    translated = bool(to) and (mine is not None or not _same(saved["language"], to))
    rows = []
    for i, cue in enumerate(cues):
        text = kept.get(str(i), lines[i] if i < len(lines) else None) if translated else cue["text"]
        rows.append({"start": cue["start"], "end": cue["end"], "source": cue["text"], "text": text or "", "who": cue.get("speaker") or ""})
    return {"id": ident, "language": saved["language"], "translated": translated, "version": version, "rows": rows}


def work(url: str, asked: dict):
    """Hàm chạy nền cho một yêu cầu tạo phụ đề; trả về mã job."""
    url = canonical(url)
    to, language = str(asked.get("to") or "").strip()[:40], str(asked.get("source") or "").strip()[:10]
    quick = asked.get("mode") != "full"
    note, style = str(asked.get("note") or "")[:4000], str(asked.get("style") or "natural")[:200]
    task = {"state": "queued", "error": "", "id": "", "to": to}

    def run() -> str:
        with LOCK:
            task["state"] = "running"
        try:
            found = fetch.captions(url, language) if quick else None
            if found:
                source, spoken = found
                target = "" if to and _same(spoken, to) else to
                task["id"] = pipeline.job_id(source)
                remember(url, task["id"], True)
                made = pipeline.make(source, target, spoken, style, note, review=bool(asked.get("review")))
            else:
                source = fetch.download(url)
                task["id"] = pipeline.job_id(source)
                made = pipeline.make(source, to, language, style, note, speakers=-1 if asked.get("speakers") else 0,
                                     review=bool(asked.get("review")), music=bool(asked.get("music")))
                remember(url, made["id"])
            task["state"] = "done"
            return made["id"]
        except Exception as error:
            task.update(state="error", error=str(error) or type(error).__name__)
            raise

    return url, task, run
