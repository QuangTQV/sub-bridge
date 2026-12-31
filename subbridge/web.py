"""Giao diện trên máy của bạn: tải file lên, xem tiến độ, sửa phụ đề, tải kết quả."""

import json
import logging
import os
import re
import secrets
import shutil
import threading
import webbrowser
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit
from urllib.request import urlopen

from . import config, desktop, dub, extension, fetch, i18n, live, llm, pipeline, series, settings, stop, subtitles
from .i18n import fill, tr
from .words import EN

log = logging.getLogger("subbridge.web")
TOKEN = secrets.token_urlsafe(16)  # chặn trang web khác gửi lệnh hộ
MAX_UPLOAD = 8 * 1024 ** 3
LOCK = threading.Lock()
QUEUE: list[tuple[str, dict, object]] = []  # (link, việc, hàm chạy) do tiện ích trình duyệt gửi, làm lần lượt
LIVE: dict[str, live.Session] = {}
STATE = {"running": False, "name": "", "message": "", "error": "", "done": "", "stopped": False}

STATIC = Path(__file__).with_name("static")
KINDS = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".ico": "image/x-icon"}

HOME = """<h1>SubBridge</h1><p><a href="/settings">[[Cài đặt]]</a></p>
<form id="new">
<p><input type="file" name="file" accept="video/*,audio/*,.mkv,.srt,.vtt"> [[hoặc]] <input name="link" type="url" placeholder="[[dán link video bạn được phép tải]]" size="34"></p>
<p><label>[[Dịch sang]] <input name="to" list="langs" placeholder="[[để trống = giữ tiếng gốc]]" size="28"></label>
<label>[[Tiếng gốc]] <input name="source" placeholder="[[tự nhận]]" size="8"></label></p>
<datalist id="langs"><option value="vi"><option value="en"><option value="ja"><option value="ko"><option value="zh-CN">
<option value="th"><option value="fr"><option value="de"><option value="es"><option value="pt-BR"><option value="ru"><option value="ar"></datalist>
<p><label>[[Văn phong]] <select name="style"><option value="natural">[[Tự nhiên]]</option><option value="engaging">[[Cuốn hút]]</option><option value="formal">[[Trang trọng]]</option></select></label>
<label>[[Kiểu chữ]] <select name="look"><option value="clean">[[Gọn]]</option><option value="bold">[[Đậm vàng]]</option><option value="box">[[Nền hộp]]</option><option value="karaoke">[[Sáng từng chữ (tiếng gốc)]]</option><option value="saved">[[Kiểu đã lưu]]</option></select></label></p>
<p><textarea name="note" rows="2" style="width:100%" placeholder="[[Bối cảnh, xưng hô, tên riêng, thuật ngữ (không bắt buộc)]]"></textarea></p>
<p><label>[[Bộ phim nhiều tập]] <input name="series" list="shows" maxlength="100" placeholder="[[tên phim, để tập sau giữ nhân vật và xưng hô]]" size="44"></label></p>
<p><label><input type="checkbox" name="speakers"> [[Phân biệt người nói]]</label>
<label>[[Số người]] <input name="people" type="number" min="1" max="20" placeholder="[[tự đoán]]" size="6"></label>
<label><input type="checkbox" name="review"> [[AI soát lại bản dịch]]</label></p>
<p><label><input type="checkbox" name="track"> [[Dùng phụ đề có sẵn trong file nếu có (nhanh hơn, không nghe lại)]]</label></p>
<p><label><input type="checkbox" name="music"> [[Nhạc to, tách giọng trước khi nghe (chậm hơn, chỉ bật khi thấy mất chữ)]]</label></p>
<p><label><input type="checkbox" name="vision"> [[Cho AI xem hình những câu khó hiểu (gửi vài ảnh chụp từ video tới nguồn AI)]]</label></p>
<p><label>[[Lồng tiếng]] <select name="dub"><option value="">[[Không]]</option><option value="over">[[Thuyết minh, tiếng gốc nhỏ lại]]</option><option value="replace">[[Thay giọng gốc, giữ nhạc (chậm hơn)]]</option></select></label></p>
<p><label><input type="checkbox" name="bilingual"> [[Song ngữ]]</label>
<label><input type="checkbox" name="fix"> [[Soát lỗi tiếng gốc]]</label>
<label><input type="checkbox" name="burn"> [[Gắn vào video]]</label>
<label><input type="checkbox" name="soft"> [[MKV bật tắt được phụ đề]]</label></p>
<p><button id="go" class="job">[[Tạo phụ đề]]</button></p></form>"""

class Progress(logging.Handler):
    def __init__(self, ident: int):
        super().__init__(logging.INFO)
        self.ident = ident

    def emit(self, record):
        if record.thread == self.ident:
            STATE["message"] = record.getMessage()
            stop.check()  # mỗi lần báo tiến độ cũng là một chỗ dừng được


def claim(name: str) -> bool:
    with LOCK:
        if STATE["running"]:
            return False
        STATE.update(running=True, name=name, message="Đang chuẩn bị", error="", done="", stopped=False)
        return True


def start(work) -> None:
    """Chạy nền; `work` trả về mã job."""
    def run():
        handler = Progress(threading.get_ident())
        logger = logging.getLogger("subbridge")
        logger.addHandler(handler)
        stop.begin()
        try:
            STATE.update(done=work(), running=False)
        except stop.Stopped:
            STATE.update(stopped=True, running=False)
        except Exception as error:  # hiện lỗi lên trang thay vì chết lặng trong luồng nền
            log.exception("Xử lý lỗi")
            STATE.update(error=str(error) or type(error).__name__, running=False)
        finally:
            logger.removeHandler(handler)
            stop.end()
            advance()

    threading.Thread(target=run, daemon=True).start()


def enqueue(url: str, task: dict, run) -> None:
    with extension.LOCK:
        extension.TASKS[url] = task
        QUEUE.append((url, task, run))
    advance()


def advance() -> None:
    """Rảnh thì làm việc kế tiếp trong hàng đợi."""
    with extension.LOCK:
        if not QUEUE or not claim(QUEUE[0][0][:80]):
            return
        _, task, run = QUEUE.pop(0)
        task["state"] = "running"
    start(run)


def jobs() -> list[dict]:
    found = (config.data_dir() / "jobs").glob("*/project.json")
    return [pipeline.read_json(p) for p in sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)]


CHATS = {"ChatGPT": "https://chatgpt.com/", "Claude": "https://claude.ai/new", "Gemini": "https://gemini.google.com/app", "DeepSeek": "https://chat.deepseek.com/"}


def page(body: str, wide: bool = False, scripts: tuple = ("app.js",)) -> bytes:
    other = "vi" if i18n.language() == "en" else "en"
    return (f'<!doctype html><html lang="{i18n.language()}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta name="token" content="{TOKEN}"><title>SubBridge</title><link rel="icon" href="/static/icon.ico"><link rel="stylesheet" href="/static/style.css">'
            f'<body{" class=wide" if wide else ""}><p id="language"><button type="button" lang="{other}" value="{other}">{"English" if other == "en" else "Tiếng Việt"}</button></p>'
            f'{body}<p id="state" role="status"></p><button type="button" id="stop" hidden>{tr("Dừng")}</button>'
            + fill('<section id="paste" hidden><h2>[[Dán tay vào ứng dụng AI]]</h2><p>[[1. Chép lời nhắc rồi dán vào ChatGPT, Claude, Gemini, Copilot hoặc ứng dụng AI bất kỳ. 2. Chép trọn câu trả lời và dán vào ô dưới.]]</p>'
                   '<p><button type="button" id="copy">[[Chép lời nhắc]]</button> <span class="help" id="round"></span></p><p id="chats">[[Chép và mở:]] ' + " ".join(
                       f'<button type="button" value="{url}">{name}</button>' for name, url in CHATS.items()) + '</p><textarea id="prompt" rows="4" readonly aria-label="[[Lời nhắc]]"></textarea>'
                   '<textarea id="reply" rows="6" placeholder="[[Dán câu trả lời vào đây]]" aria-label="[[Câu trả lời của AI]]"></textarea><p><button type="button" id="paste-send">[[Dán và gửi]]</button> <button type="button" id="send">[[Gửi câu trả lời]]</button></p></section>')
            + f'{embed("words", EN if other == "vi" else {})}'
            + "".join(f'<script src="/static/{name}"></script>' for name in scripts)).encode()


def embed(ident: str, data) -> str:
    """Dữ liệu cho JavaScript. Thoát dấu < để lời thoại không đóng được thẻ script."""
    return f'<script type="application/json" id="{ident}">{json.dumps(data, ensure_ascii=False).replace("<", chr(92) + "u003c")}</script>'


def windows_form() -> str:
    if not desktop.supported():
        return ""
    return fill('<details open><summary>[[Mở SubBridge]]</summary><p><button type="button" id="desktop">[[Đặt biểu tượng trên màn hình nền]]</button></p>'
                f'<p><label><input type="checkbox" id="startup"{" checked" if desktop.starts_with_windows() else ""}> [[Chạy ngầm cùng Windows, để tiện ích trình duyệt luôn dùng được]]</label></p>'
                '<p><button type="button" id="quit">[[Tắt SubBridge]]</button></p></details>')


def settings_page() -> bytes:
    return page(fill('<p><a href="/">[[← Trang chính]]</a></p><h1>[[Cài đặt]]</h1><p>[[Lưu trong file <code>.env</code> trên máy này. '
                     'Khóa đã lưu không hiện lại ở đây.]]</p>') + embed("data", settings.current())
                + fill('<p><button type="button" id="find">[[Tìm AI dùng được]]</button> <span class="help">[[Dò công cụ đã cài, máy chủ AI trên máy này và dịch vụ đã có khóa.]]</span></p><div id="found"></div>')
                + '<div id="settings"></div>'
                + windows_form() + fill('<p><button id="keep">[[Lưu]]</button> <button id="check">[[Thử các nguồn AI]]</button></p><p style="height:3em"></p>'))


def home() -> bytes:
    items = "".join(f'<li><a href="/job/{j["id"]}">{escape(j["name"])}</a> · {escape(j["language"])} → {escape(j["to"] or tr("giữ nguyên"))}</li>'
                    for j in jobs())
    shows = "".join(f'<option value="{escape(name)}">' for name in series.names())
    return page(fill(HOME) + f'<datalist id="shows">{shows}</datalist>' + (f"<h2>{tr('Đã làm')}</h2><ul>{items}</ul>" if items else ""))


HEADS = {"people": ("Người trong video", ("Tên", "Nhãn (S1, S2…)", "Vai trò, quan hệ", "Xưng và gọi", "Giọng (nam, nữ)")),
         "glossary": ("Thuật ngữ, tên riêng", ("Gốc", "Viết trong bản dịch"))}


def profile_form(profile: dict) -> str:
    """Bảng sửa tên, xưng hô, thuật ngữ rồi dịch lại."""
    parts = []
    for key, label in (("summary", tr("Nội dung, bối cảnh")), ("tone", tr("Giọng điệu"))):
        parts.append(f'<p>{label}</p><textarea rows="2" data-key="{key}">{escape(profile[key])}</textarea>')
    for key, fields in pipeline.PROFILE_FIELDS.items():
        title, heads = HEADS[key]

        def row(values, fields=fields):
            return "<tr>" + "".join(f'<td><input data-f="{f}" value="{escape(values.get(f, ""))}"></td>' for f in fields) + "</tr>"

        parts.append(f'<p>{tr(title)}</p><table><thead><tr>{"".join(f"<td>{tr(h)}</td>" for h in heads)}</tr></thead>'
                     f'<tbody data-list="{key}"><template>{row({})}</template>{"".join(map(row, profile[key]))}</tbody></table>'
                     f'<button type="button" class="add" data-list="{key}">{tr("+ Thêm dòng")}</button>')
    return (f'<details id="profile"><summary>{tr("Tên, xưng hô và thuật ngữ (sửa rồi dịch lại)")}</summary>{"".join(parts)}'
            f'<p><label><input type="checkbox" id="again-review"> {tr("AI soát lại")}</label>'
            f'<button class="job" id="again">{tr("Dịch lại theo hồ sơ này")}</button></p>'
            f'<p>{tr("Các dòng bạn đã sửa tay và lưu được giữ nguyên.")}</p></details>')


TOOLS = (("play", "Phát dòng", "Phát riêng dòng đang chọn (Ctrl+Enter)"), ("start", "Bắt đầu = lúc này", "Lấy vị trí video làm giờ bắt đầu"),
         ("end", "Kết thúc = lúc này", "Lấy vị trí video làm giờ kết thúc"),
         ("split", "Tách", "Tách tại con trỏ trong câu; video đang dừng giữa dòng thì lấy giờ ở đó"), ("merge", "Gộp dòng sau", ""),
         ("add", "Thêm dòng", "Thêm ở vị trí video nếu chỗ đó trống, không thì ngay sau dòng đang chọn"), ("remove", "Xóa dòng", ""),
         ("checked", "Đã xem", "Bỏ đánh dấu đáng ngờ"), ("undo", "Hoàn tác", "Ctrl+Z khi không ở trong ô chữ"), ("redo", "Làm lại", ""))
LOOK_NAMES = {"clean": "Gọn", "bold": "Đậm vàng", "box": "Nền hộp", "karaoke": "Sáng từng chữ (tiếng gốc)"}


def file_links(ident: str, files: list[str]) -> str:
    return " · ".join(f'<a href="/file/{ident}/{quote(f)}" download>{escape(f)}</a>' for f in files)


def style_form(bilingual: bool, translated: bool) -> str:
    def number(name, label):
        low, high = subtitles.RANGES[name]
        return f'<label>{tr(label)}<input type="number" name="{name}" min="{low}" max="{high}" step="any"></label>'

    return fill('<details><summary>[[Kiểu chữ khi gắn vào video]]</summary><form id="looks"><div class="pair">'
            '<label>[[Mẫu]]<select name="look">' + "".join(f'<option value="{k}">[[{v}]]</option>' for k, v in LOOK_NAMES.items()) + "</select></label>"
            '<label>Font<input name="font" list="fonts"></label>' + number("size", "Cỡ chữ (% khung hình)") + number("margin", "Cách mép (%)")
            + '<label>[[Vị trí]]<select name="place"><option value="bottom">[[Dưới]]</option><option value="middle">[[Giữa]]</option><option value="top">[[Trên]]</option></select></label>'
            '<label>[[Nền]]<select name="border"><option value="outline">[[Viền chữ]]</option><option value="box">[[Hộp]]</option></select></label>'
            '<label>[[Màu chữ]]<input type="color" name="color"></label><label>[[Màu viền hoặc hộp]]<input type="color" name="edge"></label>'
            '<label>[[Màu từ đang nói]]<input type="color" name="accent"></label>' + number("thick", "Độ dày viền hoặc hộp")
            + '<label><input type="checkbox" name="bold"> [[Đậm]]</label><label><input type="checkbox" name="italic"> [[Nghiêng]]</label>'
            f'<label{"" if translated else " hidden"}><input type="checkbox" name="bilingual"{" checked" if bilingual else ""}> [[Song ngữ (cả file SRT, VTT)]]</label></div>'
            '<datalist id="fonts">' + "".join(f'<option value="{f}">' for f in ("Segoe UI", "Arial", "Tahoma", "Verdana", "Times New Roman", "Georgia", "Impact", "Comic Sans MS", "Noto Sans"))
            + '</datalist><img id="shot" alt="[[Khung hình có phụ đề theo kiểu đang chọn]]" hidden>'
            '<p><button type="button" id="shoot">[[Xem trước dòng đang chọn]]</button> <button type="button" id="reset">[[Về mẫu gốc]]</button> '
            '<button type="button" id="style-save">[[Dùng cho video này]]</button> <button type="button" id="style-default">[[Lưu làm kiểu mặc định]]</button></p></form></details>')


DUB = """<details><summary>[[Lồng tiếng]]</summary>
<p><select id="dub-voice" aria-label="[[Kiểu lồng tiếng]]"><option value="over">[[Thuyết minh, tiếng gốc nhỏ lại]]</option><option value="replace">[[Thay giọng gốc, giữ nhạc]]</option></select>
<label>[[Tiếng gốc hoặc nhạc nền]] <input id="bed" type="number" min="0" max="200" value="100" style="width:5em">%</label></p>
<table><tbody id="cast"></tbody></table>
<p class="help">[[Câu bạn sửa trong bản dịch sẽ được đọc lại, câu khác dùng lại giọng đã tạo.]]</p>
<p><label><input type="checkbox" id="dub-burn"> [[Gắn cả phụ đề vào hình]]</label> <button class="job" id="dub">[[Lồng tiếng]]</button></p></details>"""


def job_page(ident: str) -> bytes:
    data, _, lines = pipeline.project(ident)
    source, info = Path(data["source"]), data["info"]
    here, sides = source.exists(), []
    if here and (info["width"] or info["audio"]):
        sides.append(f'<video controls src="/media/{ident}"></video>'
                     + (f'<canvas id="wave" tabindex="0" aria-label="{tr("Sóng âm: kéo mép khối để chỉnh giờ")}"></canvas><p class="help">'
                        f'{tr("Kéo mép khối để chỉnh giờ, kéo giữa khối để dời, bấm chỗ trống để tua, lăn chuột để thu phóng.")}</p>' if info["audio"] else "") + f'<p><label><input type="checkbox" id="follow" checked> {tr("Cuộn theo video")}</label> '
                     f'<button class="job" id="proxy"{"" if source.suffix.lower() in (".mkv", ".avi", ".wmv", ".flv", ".ts") else " hidden"}>{tr("Tạo bản xem thử")}</button></p>')
    sides.append(f'<p>{tr("Tải về:")} <span id="files">{file_links(ident, data["files"])}</span></p>')
    if info["width"] and here:
        sides.append(fill('<p><button class="job" id="burn">[[Gắn vào video]]</button> <button class="job" id="soft">[[MKV bật tắt được phụ đề]]</button></p>'))
        sides.append(style_form(data["bilingual"], lines is not None))
    if lines is not None and info["audio"] and here:
        sides.append(fill(DUB))
    if data["to"]:
        sides.append(profile_form(pipeline.clean_profile(pipeline.load_context(pipeline.job_dir(ident), data["to"]).get("data"))))
    tools = "".join(f'<button type="button" id="{i}" title="{tr(t)}">{tr(label)}</button>' for i, label, t in TOOLS)
    if lines is not None:
        tools += fill('<span><input id="hint" placeholder="[[yêu cầu riêng, ví dụ: ngắn hơn]]" aria-label="[[Yêu cầu khi dịch lại dòng]]" size="22"> '
                      '<button type="button" id="redo_ai" title="[[AI dịch lại riêng dòng đang chọn]]">[[AI dịch lại dòng]]</button></span>')
    tools += fill('<span><input id="by" placeholder="[[giây]]" aria-label="[[Số giây cần dời]]" size="4"> <select id="shift-from" aria-label="[[Dời những dòng nào]]">'
                  '<option value="all">[[mọi dòng]]</option><option value="here">[[từ dòng này]]</option></select> <button type="button" id="shift">[[Dời giờ]]</button></span>'
                  '<button type="button" id="save" title="Ctrl+S">[[Lưu]]</button>')
    doc = {**editor_data(ident), "look": data["look"], "custom": data.get("custom") or {},
           "looks": {k: subtitles.design(k, None, info["width"], info["height"], config.get("FONT", "Segoe UI")) for k in subtitles.LOOKS}}
    return page(f'<p><a href="/">{tr("← Trang chính")}</a></p><h2>{escape(data["name"])}</h2>{embed("doc", doc)}<div id="work"><div id="side">{"".join(sides)}</div>'
                f'<div><div id="tools">{tools}</div><p><span id="count"></span> <label><input type="checkbox" id="only"> {tr("Chỉ hiện dòng cần xem")}</label></p>'
                '<div id="rows"></div></div></div><p style="height:3em"></p>', True, ("app.js", "editor.js", "wave.js"))


def editor_data(ident: str) -> dict:
    data = pipeline.project(ident)[0]
    people = pipeline.clean_profile(pipeline.load_context(pipeline.job_dir(ident), data["to"]).get("data"))["people"] if data["to"] else []
    names = {label: people[i]["name"] for label, i in dub.owners(people).items() if people[i]["name"]}
    return {**pipeline.document(ident), "names": names, "files": file_links(ident, data["files"])}


class Handler(BaseHTTPRequestHandler):
    def _local(self) -> bool:
        # Chặn DNS rebinding: chỉ nhận yêu cầu gửi tới địa chỉ máy này.
        ok = self.headers.get("Host", "").split(":")[0] in ("127.0.0.1", "localhost")
        if not ok:
            self.send_error(403)
        return ok

    def _send(self, body: bytes, kind: str, code: int = 200) -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _reply(self, code: int, text: str) -> None:
        self._send(quote(tr(text)).encode(), "text/plain", code)

    def _file(self, path: Path) -> None:
        """Hỗ trợ Range để trình duyệt tua được video."""
        size = path.stat().st_size
        start_at, end = 0, size - 1
        wanted = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        if wanted and int(wanted.group(1)) < size:
            start_at = int(wanted.group(1))
            end = min(end, int(wanted.group(2) or end))
        kinds = {".mp4": "video/mp4", ".webm": "video/webm", ".mkv": "video/webm", ".wav": "audio/wav", ".mp3": "audio/mpeg", ".vtt": "text/vtt; charset=utf-8",
                 ".srt": "text/plain; charset=utf-8"}
        self.send_response(206 if wanted else 200)
        self.send_header("Content-Type", kinds.get(path.suffix.lower(), "application/octet-stream"))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start_at + 1))
        if wanted:
            self.send_header("Content-Range", f"bytes {start_at}-{end}/{size}")
        self.end_headers()
        with path.open("rb") as handle:
            handle.seek(start_at)
            left = end - start_at + 1
            while left > 0 and (chunk := handle.read(min(left, 1 << 20))):
                self.wfile.write(chunk)
                left -= len(chunk)

    def do_GET(self):
        if not self._local():
            return
        parts = unquote(urlsplit(self.path).path).strip("/").split("/")
        try:
            i18n.guess(self.headers.get("Accept-Language", ""))
            if parts == [""]:
                return self._send(home(), "text/html; charset=utf-8")
            if parts == ["settings"]:
                return self._send(settings_page(), "text/html; charset=utf-8")
            if len(parts) == 2 and parts[0] == "static" and parts[1] in ("app.js", "editor.js", "wave.js", "style.css", "icon.ico"):
                path = STATIC / parts[1]
                return self._send(path.read_bytes(), KINDS[path.suffix])
            if parts == ["ext", "hello"]:  # trang web khác không đọc được câu trả lời này vì không có CORS
                return self._json({"app": "SubBridge", "api": 1, "token": TOKEN})
            if parts == ["status"]:
                return self._send(json.dumps({**STATE, "message": tr(STATE["message"]), "error": tr(STATE["error"]),
                                              "ask": llm.ASKING["id"] if llm.ASKING["prompt"] else 0}).encode(), "application/json")
            if len(parts) == 2 and parts[0] == "job":
                return self._send(job_page(parts[1]), "text/html; charset=utf-8")
            if len(parts) == 2 and parts[0] == "peaks":
                return self._send(pipeline.peaks(parts[1]).read_bytes(), "application/octet-stream")
            if len(parts) == 2 and parts[0] == "media":
                light = pipeline.job_dir(parts[1]) / "proxy.mp4"
                return self._file(light if light.exists() else Path(pipeline.project(parts[1])[0]["source"]))
            if len(parts) == 3 and parts[0] == "file":
                # Chỉ phục vụ file có trong danh sách kết quả của job, không nhận đường dẫn tùy ý.
                if parts[2] in pipeline.project(parts[1])[0]["files"]:
                    return self._file(pipeline.job_dir(parts[1]) / parts[2])
        except (ValueError, RuntimeError, FileNotFoundError):
            pass  # không có thì trả 404 bên dưới
        except (BrokenPipeError, ConnectionError):
            return
        self.send_error(404)

    def _drain(self, length: int) -> None:
        # Đọc bỏ phần thân trước, nếu không trình duyệt chỉ thấy đứt kết nối.
        while length > 0 and (chunk := self.rfile.read(min(length, 1 << 20))):
            length -= len(chunk)

    def do_POST(self):
        if not self._local():
            return
        url = urlsplit(self.path)
        length = int(self.headers.get("Content-Length", 0))
        if length > MAX_UPLOAD:
            self.close_connection = True
            return self._reply(413, "File quá lớn")
        if self.headers.get("X-Token") != TOKEN:
            self._drain(length)
            return self._reply(403, "Hãy tải lại trang rồi thử lại")
        parts = url.path.strip("/").split("/")
        if parts == ["create"]:
            return self._create(url.query, length)
        if parts == ["live"] and length <= 4_000_000:
            return self._live(parse_qs(url.query), self.rfile.read(length))
        if length > 30_000_000:
            self.close_connection = True
            return self._reply(413, "Dữ liệu quá lớn")
        try:
            asked = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(asked, dict):
                raise ValueError("Dữ liệu không hợp lệ")
            if parts == ["language"]:  # đổi được cả khi đang xử lý video
                if asked.get("to") not in i18n.LANGUAGES:
                    raise ValueError("Dữ liệu không hợp lệ")
                config.save({"UI_LANG": asked["to"]})
                return self._reply(200, "Đã lưu")
            if parts == ["stop"]:
                for session in LIVE.values():
                    session.close()
                if not STATE["running"] or not (stop.request() or LIVE):
                    return self._reply(409, "Không có việc nào đang chạy")
                return self._reply(202, "Đang dừng")
            if parts == ["prompt"]:
                return self._json(dict(llm.ASKING))
            if parts == ["answer"]:
                llm.answer(asked.get("id"), asked.get("text"))
                return self._reply(202, "Đã nhận")
            if parts == ["find-ai"]:
                return self._json([{**found, "title": tr(found["title"])} for found in llm.discover()])
            if parts == ["windows"]:
                return self._windows(asked)
            if parts == ["quit"]:
                if STATE["running"] or QUEUE:
                    return self._reply(409, "Đang xử lý video, hãy dừng trước khi tắt SubBridge")
                self._reply(200, "SubBridge đã tắt")
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return
            if len(parts) == 1 and parts[0] in ("settings", "check-ai"):
                if parts[0] == "check-ai":
                    return self._json([(name, tr(result)) for name, result in llm.check()])
                if STATE["running"]:
                    return self._reply(409, "Đang xử lý video, chờ xong rồi hãy đổi cài đặt")
                settings.save(asked)
                return self._reply(200, "Đã lưu")
            if len(parts) == 2 and parts[0] == "ext":
                return self._extension(parts[1], asked)
            action = getattr(self, f"_do_{parts[0].replace('-', '_')}", None) if len(parts) == 2 else None
            if action:
                return action(parts[1], asked)
        except pipeline.Stale as error:
            return self._reply(409, str(error))
        except (ValueError, RuntimeError, AttributeError, TypeError, KeyError) as error:
            return self._reply(400, str(error) if isinstance(error, (ValueError, RuntimeError)) else "Dữ liệu không hợp lệ")
        except Exception as error:  # dịch vụ giọng đọc, ffmpeg...
            log.exception("Yêu cầu lỗi")
            return self._reply(502, f"{type(error).__name__}, hãy thử lại")
        self.send_error(404)

    def _windows(self, asked: dict) -> None:
        if not desktop.supported():
            return self._reply(400, "Chỉ có trên Windows")
        if asked.get("do") == "desktop":
            desktop.on_desktop()
            return self._reply(200, "Đã đặt biểu tượng SubBridge trên màn hình nền")
        desktop.start_with_windows(bool(asked.get("on")))
        self._reply(200, "Đã lưu")

    def _json(self, data) -> None:
        self._send(json.dumps(data, ensure_ascii=False).encode(), "application/json")

    def _extension(self, name: str, asked: dict) -> None:
        to = str(asked.get("to") or "")
        if name == "find":
            found = extension.find(asked.get("url"), to)
            task = found["task"]
            if task:
                with extension.LOCK:
                    waiting = [t is extension.TASKS.get(extension.canonical(asked["url"])) for _, t, _ in QUEUE]
                task.update(message=tr(STATE["message"]) if task["state"] == "running" else "", error=tr(task["error"]),
                            position=waiting.index(True) + 1 if True in waiting else 0)
            return self._json({**found, "busy": STATE["name"] if STATE["running"] else ""})
        if name == "track":
            return self._json(extension.track(str(asked.get("id")), to))
        if name == "create":
            url, task, run = extension.work(asked.get("url"), asked)
            if extension.TASKS.get(url, {}).get("state") in ("queued", "running"):
                return self._reply(409, "Video này đang được xử lý")
            enqueue(url, task, run)
            return self._json({"queued": task["state"] == "queued"})
        if name == "cancel":
            url = extension.canonical(asked.get("url"))
            with extension.LOCK:
                before = len(QUEUE)
                QUEUE[:] = [q for q in QUEUE if q[0] != url]
                if len(QUEUE) < before:
                    extension.TASKS.pop(url, None)
                    return self._reply(200, "Đã hủy")
                if extension.TASKS.get(url, {}).get("state") == "running" and stop.request():
                    return self._reply(202, "Đang dừng")
            return self._reply(409, "Việc này đã xong nên không hủy được")
        if name == "explain":
            return self._json(extension.explain(asked.get("word"), asked.get("sentence"), asked.get("translation"), to))
        if name == "live-start":
            if not claim("Phụ đề trực tiếp"):
                return self._reply(409, "Đang xử lý video khác, chờ xong rồi hãy bật phụ đề trực tiếp")
            ident = secrets.token_hex(6)

            def finished():
                STATE.update(running=False, message="", done="")
                advance()

            LIVE.clear()
            LIVE[ident] = live.Session(to[:40], str(asked.get("source") or "")[:10], str(asked.get("note") or "")[:4000], finished)
            STATE["message"] = "Đang nghe trực tiếp"
            return self._json({"session": ident})
        if name == "live-stop":
            if session := LIVE.get(str(asked.get("session"))):
                session.close()
            return self._reply(200, "Đã dừng")
        self.send_error(404)

    def _live(self, query: dict, sound: bytes) -> None:
        session = LIVE.get(query.get("session", [""])[0])
        if not session:
            return self._reply(404, "Phiên trực tiếp đã kết thúc")
        session.push(sound)
        found = session.rows(int(query.get("since", ["0"])[0]))
        self._json({**found, "error": tr(found["error"])})

    def _background(self, ident: str, work, message: str) -> None:
        if not claim(pipeline.project(ident)[0]["name"]):
            return self._reply(409, "Đang làm việc khác, chờ xong đã")
        start(lambda: (work(), ident)[1])
        self._reply(202, message)

    def _do_save(self, ident: str, asked: dict) -> None:
        if STATE["running"]:
            return self._reply(409, "Đang làm việc khác, chờ xong đã rồi lưu")
        with LOCK:
            pipeline.rewrite(ident, asked.get("rows"), str(asked.get("version")))
        self._json(editor_data(ident))

    def _do_suggest(self, ident: str, asked: dict) -> None:
        self._json({"text": pipeline.suggest(ident, asked["rows"][:40], int(asked["at"]), str(asked.get("hint") or ""))})

    def _do_style(self, ident: str, asked: dict) -> None:
        if STATE["running"]:
            return self._reply(409, "Đang làm việc khác, chờ xong đã")
        pipeline.restyle(ident, asked.get("look"), asked.get("custom"), bool(asked.get("bilingual")), bool(asked.get("default")))
        self._reply(200, "Đã lưu")

    def _do_preview(self, ident: str, asked: dict) -> None:
        self._send(pipeline.preview(ident, asked.get("look"), asked.get("custom") or {}, bool(asked.get("bilingual")), float(asked.get("at") or 0),
                                    str(asked.get("text") or "")[:1000], str(asked.get("source") or "")[:1000]), "image/jpeg")

    def _do_voices(self, ident: str, asked: dict) -> None:
        self._json(pipeline.casting(ident))

    def _do_try_voice(self, ident: str, asked: dict) -> None:
        sound = pipeline.try_voice(ident, str(asked.get("voice")), str(asked.get("text") or ""))
        self._send(sound, "audio/wav" if sound[:4] == b"RIFF" else "audio/mpeg")

    def _do_retranslate(self, ident: str, asked: dict) -> None:
        profile, review = asked.get("profile"), bool(asked.get("review"))
        if not pipeline.project(ident)[0]["to"] or not isinstance(profile, dict):
            return self._reply(400, "Job này không có bản dịch để làm lại")
        self._background(ident, lambda: pipeline.retranslate(ident, profile, review), "Đang dịch lại")

    def _do_burn(self, ident: str, asked: dict) -> None:
        self._background(ident, lambda: pipeline.burn_in(ident), "Đang gắn")

    def _do_soft(self, ident: str, asked: dict) -> None:
        self._background(ident, lambda: pipeline.attach(ident), "Đang đóng phụ đề")

    def _do_proxy(self, ident: str, asked: dict) -> None:
        self._background(ident, lambda: pipeline.make_proxy(ident), "Đang tạo bản xem thử")

    def _do_dub(self, ident: str, asked: dict) -> None:
        voice, burned = asked.get("voice"), bool(asked.get("burned"))
        if pipeline.project(ident)[2] is None or voice not in ("over", "replace"):
            return self._reply(400, "Lồng tiếng cần có bản dịch")
        if STATE["running"]:
            return self._reply(409, "Đang làm việc khác, chờ xong đã")
        if "voices" in asked:
            pipeline.set_voices(ident, asked["voices"], float(asked.get("bed", 1)))
        self._background(ident, lambda: pipeline.dub_in(ident, voice, burned), "Đang lồng tiếng")

    def _create(self, query: str, length: int) -> None:
        options = {k: v[0] for k, v in parse_qs(query).items()}
        link = options.get("link", "").strip()
        if link:
            self._drain(length)
            if not fetch.is_link(link):
                return self._reply(400, "Link phải bắt đầu bằng http:// hoặc https://")
            if not claim(link[:80]):
                return self._reply(409, "Đang làm việc khác, chờ xong đã")
            return self._begin(options, lambda: fetch.download(link), link)
        name = Path(options.get("name", "").replace("\\", "/")).name
        safe = re.sub(r'[<>:"|?*\x00-\x1f]', "_", name).strip(". ")[-120:]
        if not safe or length <= 0:
            self._drain(length)
            return self._reply(400, "Chưa chọn file")
        if not claim(safe):
            self._drain(length)
            return self._reply(409, "Đang làm việc khác, chờ xong đã")
        partial = config.data_dir() / "uploads" / "incoming.part"
        try:
            partial.parent.mkdir(parents=True, exist_ok=True)
            with partial.open("wb") as handle:
                left = length
                while left > 0:
                    chunk = self.rfile.read(min(left, 1 << 20))
                    if not chunk:
                        raise OSError("Tải lên bị ngắt giữa chừng")
                    handle.write(chunk)
                    left -= len(chunk)
            folder = partial.parent / pipeline.job_id(partial)
            folder.mkdir(exist_ok=True)
            source = folder / safe
            shutil.move(partial, source)
        except OSError as error:
            STATE.update(running=False, error=str(error))
            return self._reply(400, str(error))
        self._begin(options, lambda: source)

    def _begin(self, options: dict, locate, link: str = "") -> None:
        try:
            speakers = max(-1, min(20, int(options.get("speakers", 0))))
        except ValueError:
            speakers = -1

        def work():
            made = pipeline.make(locate(), options.get("to", "").strip()[:40], options.get("source", "").strip()[:10],
                                 options.get("style", "natural"), options.get("note", "")[:4000],
                                 bool(options.get("bilingual")), bool(options.get("fix")), options.get("look", "clean"),
                                 bool(options.get("burn")), speakers, bool(options.get("review")), bool(options.get("music")),
                                 bool(options.get("vision")), options.get("dub", ""),
                                 "auto" if options.get("track") else "", bool(options.get("soft")),
                                 options.get("series", "").strip()[:100])["id"]
            if link:  # để tiện ích trình duyệt tìm thấy khi mở lại trang video
                extension.remember(extension.canonical(link), made)
            return made

        start(work)
        self._reply(202, "Đã nhận")

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    # Windows cho hai chương trình mở chung một cổng nếu để True, và yêu cầu sẽ rơi vào bản nào không biết trước.
    allow_reuse_address = os.name != "nt"


def running(port: int) -> bool:
    """SubBridge đã chạy ở cổng này chưa."""
    try:
        with urlopen(f"http://127.0.0.1:{port}/ext/hello", timeout=2) as reply:
            return json.load(reply).get("app") == "SubBridge"
    except (OSError, ValueError, AttributeError):
        return False


def serve(port: int = 8766, open_page: bool = False, host: str = "127.0.0.1") -> None:
    address = f"http://127.0.0.1:{port}"
    if running(port):
        print(tr(f"SubBridge đang chạy sẵn ở {address}"))
        if open_page:
            webbrowser.open(address)
        return
    server = Server((host, port), Handler)
    print(tr(f"Mở {address}  (Ctrl+C để dừng)"))
    if open_page:
        threading.Timer(0.3, webbrowser.open, (address,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
