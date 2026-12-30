"""Giao diện trên máy của bạn: tải file lên, xem tiến độ, sửa phụ đề, tải kết quả."""

import json
import logging
import re
import secrets
import shutil
import threading
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

from . import config, doubt, dub, fetch, pipeline, translate

log = logging.getLogger("subbridge.web")
TOKEN = secrets.token_urlsafe(16)  # chặn trang web khác gửi lệnh hộ
MAX_UPLOAD = 8 * 1024 ** 3
LOCK = threading.Lock()
STATE = {"running": False, "name": "", "message": "", "error": "", "done": ""}

STYLE = """<style>body{font:15px system-ui;max-width:960px;margin:auto;padding:16px;color:#1b1b1f}
input,select,textarea{font:inherit;padding:6px;box-sizing:border-box}button{font:inherit;padding:8px 18px;cursor:pointer}
table{width:100%;border-collapse:collapse}td{border-bottom:1px solid #ddd;padding:6px;vertical-align:top}
td textarea{width:100%}video{width:100%;max-height:60vh;background:#000}.long textarea{border:2px solid #d9822b}.doubt{background:#fff3cd}.why{color:#8a5a00;font-size:13px}
label{margin-right:14px;white-space:nowrap}details{margin:12px 0}td input,td textarea,details>textarea{width:100%}#state{min-height:1.4em;color:#555}</style>"""

HOME = """<h1>SubBridge</h1>
<form id="new">
<p><input type="file" name="file" accept="video/*,audio/*,.mkv,.srt,.vtt"> hoặc <input name="link" type="url" placeholder="dán link video bạn được phép tải" size="34"></p>
<p><label>Dịch sang <input name="to" list="langs" placeholder="để trống = giữ tiếng gốc" size="28"></label>
<label>Tiếng gốc <input name="source" placeholder="tự nhận" size="8"></label></p>
<datalist id="langs"><option value="vi"><option value="en"><option value="ja"><option value="ko"><option value="zh-CN">
<option value="th"><option value="fr"><option value="de"><option value="es"><option value="pt-BR"><option value="ru"><option value="ar"></datalist>
<p><label>Văn phong <select name="style"><option value="natural">Tự nhiên</option><option value="engaging">Cuốn hút</option><option value="formal">Trang trọng</option></select></label>
<label>Kiểu chữ <select name="look"><option value="clean">Gọn</option><option value="bold">Đậm vàng</option><option value="box">Nền hộp</option><option value="karaoke">Sáng từng chữ (tiếng gốc)</option></select></label></p>
<p><textarea name="note" rows="2" style="width:100%" placeholder="Bối cảnh, xưng hô, tên riêng, thuật ngữ (không bắt buộc)"></textarea></p>
<p><label><input type="checkbox" name="speakers"> Phân biệt người nói</label>
<label>Số người <input name="people" type="number" min="1" max="20" placeholder="tự đoán" size="6"></label>
<label><input type="checkbox" name="review"> AI soát lại bản dịch</label></p>
<p><label><input type="checkbox" name="track"> Dùng phụ đề có sẵn trong file nếu có (nhanh hơn, không nghe lại)</label></p>
<p><label><input type="checkbox" name="music"> Nhạc to, tách giọng trước khi nghe (chậm hơn, chỉ bật khi thấy mất chữ)</label></p>
<p><label><input type="checkbox" name="vision"> Cho AI xem hình những câu khó hiểu (gửi vài ảnh chụp từ video tới nguồn AI)</label></p>
<p><label>Lồng tiếng <select name="dub"><option value="">Không</option><option value="over">Thuyết minh, tiếng gốc nhỏ lại</option><option value="replace">Thay giọng gốc, giữ nhạc (chậm hơn)</option></select></label></p>
<p><label><input type="checkbox" name="bilingual"> Song ngữ</label>
<label><input type="checkbox" name="fix"> Soát lỗi tiếng gốc</label>
<label><input type="checkbox" name="burn"> Gắn vào video</label>
<label><input type="checkbox" name="soft"> MKV bật tắt được phụ đề</label></p>
<p><button id="go">Tạo phụ đề</button></p></form>"""

SCRIPT = """<script>
const token = "TOKEN_HERE", state = document.getElementById("state");
let seen = false;
async function poll() {
  let s;
  try { s = await (await fetch("/status")).json(); } catch (e) { setTimeout(poll, 3000); return; }
  document.querySelectorAll("button.job").forEach(b => b.disabled = s.running);
  const go = document.getElementById("go"); if (go) go.disabled = s.running;
  if (s.running) { seen = true; state.textContent = s.name + ": " + s.message + "…"; setTimeout(poll, 1500); }
  else if (s.error) state.textContent = "Lỗi: " + s.error + " (chạy lại sẽ làm tiếp từ chỗ dở)";
  else if (seen) location.href = "/job/" + s.done;
}
async function send(url, body) {
  const r = await fetch(url, {method: "POST", headers: {"X-Token": token}, body});
  const text = decodeURIComponent(await r.text());
  if (!r.ok) state.textContent = "Lỗi: " + text;
  return r.ok;
}
const form = document.getElementById("new");
if (form) form.onsubmit = e => {
  e.preventDefault();
  const f = form.file.files[0], link = f ? "" : form.link.value.trim();
  if (!f && !link) { state.textContent = "Hãy chọn file hoặc dán link."; return; }
  const q = new URLSearchParams({name: f ? f.name : "", link, to: form.to.value, source: form.source.value, style: form.style.value,
    look: form.look.value, note: form.note.value, dub: form.dub.value});
  if (form.speakers.checked) q.set("speakers", form.people.value || "-1");
  for (const k of ["bilingual", "fix", "burn", "review", "music", "vision", "track", "soft"]) if (form[k].checked) q.set(k, "1");
  const x = new XMLHttpRequest();
  x.open("POST", "/create?" + q);
  x.setRequestHeader("X-Token", token);
  x.upload.onprogress = p => state.textContent = "Đang tải lên " + Math.round(100 * p.loaded / p.total) + "%";
  x.onload = () => { if (x.status === 202) { seen = true; poll(); } else state.textContent = "Lỗi: " + decodeURIComponent(x.responseText); };
  x.onerror = () => state.textContent = "Lỗi: mất kết nối tới máy chủ";
  x.send(f || null);
};
const save = document.getElementById("save");
if (save) {
  const changed = new Set();
  document.querySelectorAll("textarea[data-i]").forEach(t => t.oninput = () => { changed.add(t); t.classList.add("dirty"); });
  save.onclick = async () => {
    const edits = {};
    changed.forEach(t => edits[t.dataset.i] = t.value);
    if (await send("/save/" + save.dataset.job, JSON.stringify(edits))) location.reload();
  };
  const video = document.querySelector("video");
  document.querySelectorAll("[data-at]").forEach(a => a.onclick = e => { e.preventDefault(); if (video) { video.currentTime = a.dataset.at; video.play(); } });
}
const again = document.getElementById("again");
if (again) {
  const box = document.getElementById("profile");
  box.querySelectorAll("button.add").forEach(b => b.onclick = () => {
    const body = box.querySelector(`tbody[data-list="${b.dataset.list}"]`);
    const row = body.querySelector("template").content.firstElementChild.cloneNode(true);
    body.appendChild(row);
  });
  again.onclick = async () => {
    if (document.querySelector("textarea[data-i].dirty")) { state.textContent = "Hãy bấm Lưu chỉnh sửa trước khi dịch lại."; return; }
    const profile = {};
    box.querySelectorAll("[data-key]").forEach(t => profile[t.dataset.key] = t.value);
    box.querySelectorAll("tbody[data-list]").forEach(body => profile[body.dataset.list] =
      [...body.querySelectorAll("tr")].map(tr => Object.fromEntries([...tr.querySelectorAll("[data-f]")].map(i => [i.dataset.f, i.value]))));
    const body = JSON.stringify({profile, review: document.getElementById("again-review").checked});
    if (await send("/retranslate/" + again.dataset.job, body)) { seen = true; poll(); }
  };
}
const burn = document.getElementById("burn");
if (burn) burn.onclick = async () => { if (await send("/burn/" + burn.dataset.job)) { seen = true; poll(); } };
const soft = document.getElementById("soft");
if (soft) soft.onclick = async () => { if (await send("/soft/" + soft.dataset.job)) { seen = true; poll(); } };
const dub = document.getElementById("dub");
if (dub) dub.onclick = async () => {
  if (document.querySelector("textarea[data-i].dirty")) { state.textContent = "Hãy bấm Lưu chỉnh sửa trước khi lồng tiếng."; return; }
  if (await send("/dub/" + dub.dataset.job + "?voice=" + document.getElementById("dub-voice").value)) { seen = true; poll(); }
};
const only = document.getElementById("only");
if (only) only.onchange = () => document.querySelectorAll("tr[data-row]").forEach(r => r.hidden = only.checked && !r.matches(".doubt,.long"));
poll();
</script>"""


class Progress(logging.Handler):
    def __init__(self, ident: int):
        super().__init__(logging.INFO)
        self.ident = ident

    def emit(self, record):
        if record.thread == self.ident:
            STATE["message"] = record.getMessage()


def claim(name: str) -> bool:
    with LOCK:
        if STATE["running"]:
            return False
        STATE.update(running=True, name=name, message="Đang chuẩn bị", error="", done="")
        return True


def start(work) -> None:
    """Chạy nền; `work` trả về mã job."""
    def run():
        handler = Progress(threading.get_ident())
        logger = logging.getLogger("subbridge")
        logger.addHandler(handler)
        try:
            STATE.update(done=work(), running=False)
        except Exception as error:  # hiện lỗi lên trang thay vì chết lặng trong luồng nền
            log.exception("Xử lý lỗi")
            STATE.update(error=str(error) or type(error).__name__, running=False)
        finally:
            logger.removeHandler(handler)

    threading.Thread(target=run, daemon=True).start()


def jobs() -> list[dict]:
    found = (config.data_dir() / "jobs").glob("*/project.json")
    return [pipeline.read_json(p) for p in sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)]


def page(body: str) -> bytes:
    return ('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>SubBridge</title>{STYLE}{body}<p id="state"></p>{SCRIPT.replace("TOKEN_HERE", TOKEN)}').encode()


def home() -> bytes:
    items = "".join(f'<li><a href="/job/{j["id"]}">{escape(j["name"])}</a> · {escape(j["language"])} → {escape(j["to"] or "giữ nguyên")}</li>'
                    for j in jobs())
    return page(HOME + (f"<h2>Đã làm</h2><ul>{items}</ul>" if items else ""))


HEADS = {"people": ("Người trong video", ("Tên", "Nhãn (S1, S2…)", "Vai trò, quan hệ", "Xưng và gọi", "Giọng (nam, nữ)")),
         "glossary": ("Thuật ngữ, tên riêng", ("Gốc", "Viết trong bản dịch"))}


def profile_form(ident: str, profile: dict) -> str:
    """Bảng sửa tên, xưng hô, thuật ngữ rồi dịch lại."""
    parts = []
    for key, label in (("summary", "Nội dung, bối cảnh"), ("tone", "Giọng điệu")):
        parts.append(f'<p>{label}</p><textarea rows="2" data-key="{key}">{escape(profile[key])}</textarea>')
    for key, fields in pipeline.PROFILE_FIELDS.items():
        title, heads = HEADS[key]

        def row(values, fields=fields):
            return "<tr>" + "".join(f'<td><input data-f="{f}" value="{escape(values.get(f, ""))}"></td>' for f in fields) + "</tr>"

        parts.append(f'<p>{title}</p><table><thead><tr>{"".join(f"<td>{h}</td>" for h in heads)}</tr></thead>'
                     f'<tbody data-list="{key}"><template>{row({})}</template>{"".join(map(row, profile[key]))}</tbody></table>'
                     f'<button type="button" class="add" data-list="{key}">+ Thêm dòng</button>')
    return (f'<details id="profile"><summary>Tên, xưng hô và thuật ngữ (sửa rồi dịch lại)</summary>{"".join(parts)}'
            f'<p><label><input type="checkbox" id="again-review"> AI soát lại</label>'
            f'<button class="job" id="again" data-job="{ident}">Dịch lại theo hồ sơ này</button></p>'
            "<p>Các dòng bạn đã sửa tay và lưu được giữ nguyên.</p></details>")


def job_page(ident: str) -> bytes:
    data, cues, lines = pipeline.project(ident)
    source = Path(data["source"])
    player = ""
    if source.exists() and source.suffix.lower() in (".mp4", ".webm", ".mov", ".m4v", ".mp3", ".m4a", ".wav", ".ogg"):
        track = next((f for f in data["files"] if f.endswith(".vtt")), "")
        player = (f'<video controls src="/media/{ident}"><track default kind="subtitles" '
                  f'src="/file/{ident}/{quote(track)}"></video>')
    links = " · ".join(f'<a href="/file/{ident}/{quote(f)}" download>{escape(f)}</a>' for f in data["files"])
    hard = set(translate.too_long(cues, lines)) if lines else set()
    odd = doubt.reasons(cues)
    profile, names = "", {}
    if data["to"]:
        context = pipeline.clean_profile(pipeline.load_context(pipeline.job_dir(ident), data["to"]).get("data"))
        profile = profile_form(ident, context)
        names = {label: context["people"][i]["name"] for label, i in dub.owners(context["people"]).items() if context["people"][i]["name"]}
    rows = "".join(
        f'<tr data-row class="{"long " if i in hard else ""}{"doubt" if i in odd else ""}"><td><a href="#" data-at="{c["start"]}">{int(c["start"] // 60):02d}:{c["start"] % 60:04.1f}</a> {escape(names.get(c.get("speaker"), c.get("speaker", "")))}'
        + (f'<br><span class="why">{escape(odd[i])}</span>' if i in odd else "") + "</td>"
        + (f"<td>{escape(c['text'])}</td>" if lines else "")
        + f'<td><textarea rows="2" data-i="{i}">{escape(lines[i] if lines else c["text"])}</textarea></td></tr>'
        for i, c in enumerate(cues))
    burn = (f' <button class="job" id="burn" data-job="{ident}">Gắn vào video</button>'
            f' <button class="job" id="soft" data-job="{ident}">MKV bật tắt được phụ đề</button>') if data["info"]["width"] else ""
    if lines and data["info"]["audio"]:
        burn += (f' <select id="dub-voice"><option value="over">Thuyết minh, tiếng gốc nhỏ lại</option>'
                 f'<option value="replace">Thay giọng gốc, giữ nhạc</option></select> '
                 f'<button class="job" id="dub" data-job="{ident}">Lồng tiếng</button>')
    note = f"<p>{len(hard)} dòng viền cam có thể khó đọc kịp.</p>" if hard else ""
    if odd:
        note += f"<p>{len(odd)} dòng nền vàng đáng ngờ, nên nghe lại: bấm mốc giờ để tua tới.</p>"
    if note:
        note += '<p><label><input type="checkbox" id="only"> Chỉ hiện dòng cần xem</label></p>'
    return page(f'<p><a href="/">← Trang chính</a></p><h2>{escape(data["name"])}</h2>{player}<p>Tải về: {links}</p>'
                f'<p><button class="job" id="save" data-job="{ident}">Lưu chỉnh sửa</button>{burn}</p>{profile}{note}<table>{rows}</table>')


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
        self.end_headers()
        self.wfile.write(body)

    def _reply(self, code: int, text: str) -> None:
        self._send(quote(text).encode(), "text/plain", code)

    def _file(self, path: Path) -> None:
        """Hỗ trợ Range để trình duyệt tua được video."""
        size = path.stat().st_size
        start_at, end = 0, size - 1
        wanted = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        if wanted and int(wanted.group(1)) < size:
            start_at = int(wanted.group(1))
            end = min(end, int(wanted.group(2) or end))
        kinds = {".mp4": "video/mp4", ".webm": "video/webm", ".mp3": "audio/mpeg", ".vtt": "text/vtt; charset=utf-8",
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
            if parts == [""]:
                return self._send(home(), "text/html; charset=utf-8")
            if parts == ["status"]:
                return self._send(json.dumps(STATE).encode(), "application/json")
            if len(parts) == 2 and parts[0] == "job":
                return self._send(job_page(parts[1]), "text/html; charset=utf-8")
            if len(parts) == 2 and parts[0] == "media":
                return self._file(Path(pipeline.project(parts[1])[0]["source"]))
            if len(parts) == 3 and parts[0] == "file":
                # Chỉ phục vụ file có trong danh sách kết quả của job, không nhận đường dẫn tùy ý.
                if parts[2] in pipeline.project(parts[1])[0]["files"]:
                    return self._file(pipeline.job_dir(parts[1]) / parts[2])
        except (ValueError, RuntimeError, FileNotFoundError):
            pass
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
        try:
            if len(parts) == 2 and parts[0] == "save" and length < 5_000_000:
                edits = json.loads(self.rfile.read(length) or b"{}")
                if STATE["running"]:
                    return self._reply(409, "Đang làm việc khác, chờ xong đã")
                pipeline.edit(parts[1], {int(k): str(v) for k, v in edits.items()})
                return self._reply(200, "Đã lưu")
            if len(parts) == 2 and parts[0] == "retranslate" and length < 1_000_000:
                asked = json.loads(self.rfile.read(length) or b"{}")
                profile, review = asked.get("profile"), bool(asked.get("review"))
                data = pipeline.project(parts[1])[0]
                if not data["to"] or not isinstance(profile, dict):
                    return self._reply(400, "Job này không có bản dịch để làm lại")
                if not claim(data["name"]):
                    return self._reply(409, "Đang làm việc khác, chờ xong đã")
                start(lambda: (pipeline.retranslate(parts[1], profile, review), parts[1])[1])
                return self._reply(202, "Đang dịch lại")
            if len(parts) == 2 and parts[0] in ("burn", "soft"):
                self._drain(length)
                name = pipeline.project(parts[1])[0]["name"]
                if not claim(name):
                    return self._reply(409, "Đang làm việc khác, chờ xong đã")
                work = pipeline.burn_in if parts[0] == "burn" else pipeline.attach
                start(lambda: (work(parts[1]), parts[1])[1])
                return self._reply(202, "Đang gắn")
            if len(parts) == 2 and parts[0] == "dub":
                self._drain(length)
                voice = parse_qs(url.query).get("voice", ["over"])[0]
                data, _, lines = pipeline.project(parts[1])
                if lines is None or voice not in ("over", "replace"):
                    return self._reply(400, "Lồng tiếng cần có bản dịch")
                if not claim(data["name"]):
                    return self._reply(409, "Đang làm việc khác, chờ xong đã")
                start(lambda: (pipeline.dub_in(parts[1], voice), parts[1])[1])
                return self._reply(202, "Đang lồng tiếng")
        except (ValueError, RuntimeError, AttributeError) as error:
            return self._reply(400, str(error))
        self.send_error(404)

    def _create(self, query: str, length: int) -> None:
        options = {k: v[0] for k, v in parse_qs(query).items()}
        link = options.get("link", "").strip()
        if link:
            self._drain(length)
            if not fetch.is_link(link):
                return self._reply(400, "Link phải bắt đầu bằng http:// hoặc https://")
            if not claim(link[:80]):
                return self._reply(409, "Đang làm việc khác, chờ xong đã")
            return self._begin(options, lambda: fetch.download(link))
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

    def _begin(self, options: dict, locate) -> None:
        try:
            speakers = max(-1, min(20, int(options.get("speakers", 0))))
        except ValueError:
            speakers = -1

        def work():
            return pipeline.make(locate(), options.get("to", "").strip()[:40], options.get("source", "").strip()[:10],
                                 options.get("style", "natural"), options.get("note", "")[:4000],
                                 bool(options.get("bilingual")), bool(options.get("fix")), options.get("look", "clean"),
                                 bool(options.get("burn")), speakers, bool(options.get("review")), bool(options.get("music")),
                                 bool(options.get("vision")), options.get("dub", ""),
                                 "auto" if options.get("track") else "", bool(options.get("soft")))["id"]

        start(work)
        self._reply(202, "Đã nhận")

    def log_message(self, *args):
        pass


def serve(port: int = 8766) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"Mở http://127.0.0.1:{port}  (Ctrl+C để dừng)")
    server.serve_forever()
