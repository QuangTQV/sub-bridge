"""Các lệnh dành cho tiện ích trình duyệt (thư mục extension/): tìm, tạo và lấy phụ đề theo link trang đang xem."""

import json
import logging
import re
import threading
from urllib.parse import parse_qs, urlsplit

from . import config, fetch, llm, pipeline, stop, translate

log = logging.getLogger("subbridge.extension")
LOCK = threading.RLock()
MEANINGS: dict[tuple, dict] = {}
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


def _draft_file(ident: str, to: str):
    return pipeline.job_dir(ident) / f"draft-{pipeline.tag(to)}.json"


def _version(ident: str, to: str) -> str:
    """Đổi khi phụ đề đổi, để tiện ích biết lúc nào cần lấy lại."""
    files = (pipeline.job_dir(ident) / "cues.json", _lines_file(ident, to), _draft_file(ident, to))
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
    early = pipeline.read_json(_draft_file(ident, to), {}) if translated else {}
    rows = []
    for i, cue in enumerate(cues):
        text = kept.get(str(i), lines[i] if i < len(lines) else None) or early.get(str(i)) if translated else cue["text"]
        rows.append({"start": cue["start"], "end": cue["end"], "source": cue["text"], "text": text or "", "who": cue.get("speaker") or ""})
    return {"id": ident, "language": saved["language"], "translated": translated, "version": version, "rows": rows}


def _early(source, to: str, style: str, note: str, at, task: dict) -> None:
    path = _draft_file(pipeline.job_id(source), to)
    try:
        pipeline.draft(source, to, style, note, float(at or 0))
    except Exception as error:  # chỉ là bản xem tạm, bản chính vẫn đang chạy
        log.warning("Bỏ qua bản dịch tạm: %s", error)
    if task["state"] != "running":
        path.unlink(missing_ok=True)


def explain(word: str, sentence: str, translation: str, to: str) -> dict:
    """Nghĩa của một từ đúng trong câu đang xem, cho người học ngoại ngữ."""
    word, sentence, translation = (" ".join(str(x or "").split())[:n] for x, n in ((word, 80), (sentence, 600), (translation, 600)))
    if not word:
        raise ValueError("Dữ liệu không hợp lệ")
    key = (word.lower(), sentence, to)
    if key not in MEANINGS:
        system = (f"Bạn là từ điển cho người học ngoại ngữ, giải thích bằng ngôn ngữ: {to or 'vi'}. {translate.DATA_RULE}\n"
                  "Giải thích từ được hỏi theo đúng nghĩa trong câu; nếu nó thuộc một cụm từ hoặc thành ngữ thì giải thích cả cụm.\n"
                  'Chỉ trả về JSON: {"word": "từ hoặc cụm ở dạng từ điển", "reading": "phiên âm", "kind": "từ loại", '
                  '"meaning": "nghĩa trong câu này, ngắn gọn", "note": "cách dùng đáng nhớ, một câu, hoặc rỗng"}')
        reply = llm.complete(system, json.dumps({"word": word, "sentence": sentence, "translation": translation}, ensure_ascii=False))
        if reply is None:
            raise RuntimeError("Không gọi được AI nào. Kiểm tra LLM_CHAIN và đăng nhập / khóa API trong .env")
        found = translate._json(reply)
        if len(MEANINGS) > 500:
            MEANINGS.clear()
        MEANINGS[key] = {k: str(found.get(k) or "")[:500] for k in ("word", "reading", "kind", "meaning", "note")}
    return MEANINGS[key]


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
                if target and target not in languages(task["id"]):
                    threading.Thread(target=_early, args=(source, target, style, note, asked.get("at"), task), daemon=True).start()
                made = pipeline.make(source, target, spoken, style, note, review=bool(asked.get("review")))
            else:
                source = fetch.download(url)
                task["id"] = pipeline.job_id(source)
                made = pipeline.make(source, to, language, style, note, speakers=-1 if asked.get("speakers") else 0,
                                     review=bool(asked.get("review")), music=bool(asked.get("music")))
                remember(url, made["id"])
            task["state"] = "done"
            if to:
                _draft_file(made["id"], to).unlink(missing_ok=True)
            return made["id"]
        except stop.Stopped:
            with LOCK:
                TASKS.pop(url, None)
            raise
        except Exception as error:
            task.update(state="error", error=str(error) or type(error).__name__)
            raise

    return url, task, run
