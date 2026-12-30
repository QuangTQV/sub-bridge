// Trình sửa phụ đề. Mỗi dòng là một object không bị sửa tại chỗ, nên lưu lịch sử chỉ là giữ lại mảng cũ.
const doc = JSON.parse($("doc").textContent), box = $("rows"), video = document.querySelector("video");
let rows = doc.rows, cur = 0, past = [], future = [], typing = "", dirty = false, names = doc.names;
const url = what => `/${what}/${doc.id}`;
unsaved = () => dirty;
addEventListener("beforeunload", e => { if (dirty) e.preventDefault(); });

// --- giờ ---
const show = t => {
  const ms = Math.round(t * 1000), h = Math.floor(ms / 3600000), pad = (n, k = 2) => String(n).padStart(k, "0");
  return (h ? h + ":" : "") + pad(Math.floor(ms / 60000) % 60) + ":" + pad(Math.floor(ms / 1000) % 60) + "." + pad(ms % 1000, 3);
};
const parse = text => {
  if (!/^\s*(\d+:){0,2}\d+([.,]\d+)?\s*$/.test(text)) return NaN;
  return text.replace(",", ".").split(":").reduce((all, part) => all * 60 + Number(part), 0);
};
const round = t => Math.round(t * 1000) / 1000;

// --- cảnh báo, cùng công thức với translate.too_long ---
const width = text => [...text.normalize("NFC")].reduce((n, c) => n + (/\p{M}/u.test(c) ? 0 : /[\u1100-\u115f\u2e80-\ua4cf\uac00-\ud7a3\uf900-\ufaff\ufe30-\ufe6f\uff00-\uff60\uffe0-\uffe6]/.test(c) ? 2 : 1), 0);
const out = row => doc.translated ? row.text : row.source;
const slow = row => {
  const w = width(out(row)), long = row.end - row.start;
  return w > Math.max(84, Math.max(16, Math.min(84, Math.floor(long * 17))) * 1.3) || w / Math.max(0.5, long) > 25.5;
};

// --- lịch sử ---
function change(next, at = cur) {
  past.push([rows, cur]); if (past.length > 300) past.shift();
  future = []; typing = ""; rows = next; cur = Math.max(0, Math.min(at, rows.length - 1)); dirty = true;
  draw();
}
function step(from, to) {
  if (!from.length) return;
  to.push([rows, cur]); [rows, cur] = from.pop(); typing = ""; dirty = true; draw();
}
const swap = (i, ...news) => [...rows.slice(0, i), ...news, ...rows.slice(i + 1)];
const sorted = list => list.map((r, i) => [r, i]).sort((a, b) => a[0].start - b[0].start || a[1] - b[1]).map(x => x[0]);

// --- vẽ ---
let track = null, shown = [];
function captions() {
  if (!video) return;
  if (!track) { track = video.addTextTrack("subtitles", "SubBridge", "und"); track.mode = "showing"; }
  shown.forEach(c => c && track.removeCue(c));
  shown = rows.map(r => {
    if (!out(r).trim() || r.end <= r.start) return null;
    const cue = new VTTCue(r.start, r.end, ""); cue.text = plain(out(r)); track.addCue(cue); return cue;
  });
}
const plain = text => text.replace(/&/g, "&amp;").replace(/</g, "&lt;");
const speakers = [...new Set(rows.map(r => r.who).filter(Boolean))].sort((a, b) => a.slice(1) - b.slice(1));

function mark(i) {
  const e = box.children[i], r = rows[i];
  if (!e) return;
  e.classList.toggle("doubt", !!r.why && !r.checked);
  e.classList.toggle("slow", slow(r));
  e.classList.toggle("over", r.end <= r.start || (i + 1 < rows.length && r.end > rows[i + 1].start + 0.001));
  e.title = e.classList.contains("over") ? tr("Giờ của dòng này đè lên dòng sau") : e.classList.contains("slow") ? tr("Có thể đọc không kịp") : "";
}
function draw() {
  const top = box.children[cur] && box.children[cur].getBoundingClientRect().top;
  box.replaceChildren(...rows.map((r, i) => {
    const e = document.createElement("div"); e.className = "row" + (doc.translated ? "" : " single"); e.dataset.i = i;
    const side = document.createElement("div");
    for (const k of ["start", "end"]) {
      const input = document.createElement("input"); input.className = "time"; input.dataset.k = k; input.value = show(r[k]);
      input.setAttribute("aria-label", k === "start" ? tr("Bắt đầu") : tr("Kết thúc")); side.append(input);
    }
    if (speakers.length) {
      const who = document.createElement("select"); who.dataset.k = "who"; who.setAttribute("aria-label", tr("Người nói"));
      who.append(new Option("—", ""), ...speakers.map(s => new Option(names[s] ? `${s} ${names[s]}` : s, s))); who.value = r.who; side.append(who);
    }
    e.append(side);
    for (const k of doc.translated ? ["source", "text"] : ["source"]) {
      const area = document.createElement("textarea"); area.dataset.k = k; area.value = r[k]; area.rows = 2;
      area.setAttribute("aria-label", k === "text" ? tr("Bản dịch") : tr("Câu gốc"));
      if (k === "text" || !doc.translated) area.className = "out";
      if (k === "text") area.placeholder = tr("trống: không hiện gì");
      e.append(area);
    }
    if (r.why && !r.checked) { const w = document.createElement("div"); w.className = "why"; w.textContent = tr(r.why); e.append(w); }
    return e;
  }));
  rows.forEach((_, i) => mark(i));
  captions(); select(cur); status();
  if (top !== undefined && box.children[cur]) scrollBy(0, box.children[cur].getBoundingClientRect().top - top);
}
function select(i) {
  box.querySelectorAll(".cur").forEach(e => e.classList.remove("cur"));
  cur = i; if (box.children[i]) box.children[i].classList.add("cur");
}
function status() {
  $("save").textContent = dirty ? tr("Lưu") + " *" : tr("Lưu"); $("undo").disabled = !past.length; $("redo").disabled = !future.length;
  const odd = rows.filter(r => r.why && !r.checked).length, fast = rows.filter(slow).length;
  $("count").textContent = tr("{} dòng, {} đáng ngờ (nền vàng), {} khó đọc kịp (viền cam)", rows.length, odd, fast);
}

// --- sửa trực tiếp ---
let caret = null;
box.addEventListener("focusin", e => { const row = e.target.closest(".row"); if (row) { typing = ""; if (+row.dataset.i !== cur) caret = null; select(+row.dataset.i); } });
box.addEventListener("click", e => { const row = e.target.closest(".row"); if (row && +row.dataset.i !== cur) { caret = null; select(+row.dataset.i); } });
box.addEventListener("input", e => {
  const k = e.target.dataset.k, i = +e.target.closest(".row").dataset.i;
  if (e.target.tagName !== "TEXTAREA") return;
  if (typing !== i + k) { past.push([rows, i]); if (past.length > 300) past.shift(); future = []; typing = i + k; }
  rows = swap(i, {...rows[i], [k]: e.target.value}); dirty = true;
  if (shown[i]) shown[i].text = plain(out(rows[i])); else if (out(rows[i]).trim()) captions();
  mark(i); status();
});
document.addEventListener("selectionchange", () => {
  const e = document.activeElement;
  if (e && e.tagName === "TEXTAREA" && box.contains(e)) caret = {k: e.dataset.k, at: e.selectionStart};
});
box.addEventListener("change", e => {
  const k = e.target.dataset.k, i = +e.target.closest(".row").dataset.i;
  if (k === "who") change(swap(i, {...rows[i], who: e.target.value}), i);
  if (k !== "start" && k !== "end") return;
  const t = parse(e.target.value);
  if (Number.isNaN(t)) { say("Giờ phải có dạng phút:giây, ví dụ 01:23.500"); e.target.value = show(rows[i][k]); return; }
  retime(i, {[k]: round(t)});
});
function retime(i, times) {
  const row = {...rows[i], ...times};
  if (row.end <= row.start) { say("Giờ kết thúc phải sau giờ bắt đầu"); draw(); return; }
  const next = sorted(swap(i, row)); change(next, next.indexOf(row));
}

// --- công cụ cho dòng đang chọn ---
const join = (a, b) => !a || !b ? a || b : width(a.slice(-1)) === 2 && width(b[0]) === 2 ? a + b : a + " " + b;
function cut(text, share) { // chỗ cách từ gần tỉ lệ này nhất; tiếng không cách từ thì cắt giữa hai chữ
  const want = Math.round(text.length * share), spots = [...text.matchAll(/\s+/g)].map(m => m.index);
  const at = spots.length ? spots.reduce((a, b) => Math.abs(b - want) < Math.abs(a - want) ? b : a) : want;
  return [text.slice(0, at).trim(), text.slice(at).trim()];
}
let stopAt = null;
const tools = {
  play() { if (!video) return; stopAt = rows[cur].end; video.currentTime = rows[cur].start; video.play(); },
  start() { if (video) retime(cur, {start: round(video.currentTime)}); },
  end() { if (video) retime(cur, {end: round(video.currentTime)}); },
  split() {
    const r = rows[cur], now = video ? video.currentTime : 0, main = doc.translated ? "text" : "source", long = r.end - r.start;
    const typed = caret && r[caret.k] && caret.at > 0 && caret.at < r[caret.k].length ? caret : null;
    const inside = now > r.start + 0.1 && now < r.end - 0.1;
    const share = typed ? typed.at / r[typed.k].length : inside ? (now - r.start) / long : 0.5;
    if (long < 0.2) { say("Dòng này quá ngắn để tách"); return; }
    const middle = round(inside ? now : Math.min(r.end - 0.1, Math.max(r.start + 0.1, r.start + long * share)));
    const part = k => typed && typed.k === k ? [r[k].slice(0, typed.at).trim(), r[k].slice(typed.at).trim()] : cut(r[k], share);
    const [s1, s2] = part("source"), [t1, t2] = doc.translated ? part("text") : ["", ""];
    if (main === "source" && (!s1 || !s2)) { say("Đặt con trỏ vào chỗ muốn tách trong câu"); return; }
    change(swap(cur, {...r, end: middle, source: s1, text: t1}, {...r, start: middle, source: s2, text: t2}));
  },
  merge() {
    const a = rows[cur], b = rows[cur + 1];
    if (!b) { say("Không có dòng sau để gộp"); return; }
    const row = {...a, from: [...new Set([...a.from, ...b.from])], end: Math.max(a.end, b.end), source: join(a.source, b.source),
      text: join(a.text, b.text), why: a.why || b.why, checked: false};
    change([...rows.slice(0, cur), row, ...rows.slice(cur + 2)]);
  },
  add() {
    const r = rows[cur], next = rows[cur + 1], now = video ? video.currentTime : 0, free = t => !rows.some(x => t >= x.start && t < x.end);
    const start = round(now > 0 && free(now) ? now : r.end), after = rows.find(x => x.start > start);
    const row = {from: [], start, end: round(Math.max(start + 0.3, Math.min(start + 2, after ? after.start : Infinity))), source: "", text: "", who: r.who, why: "", checked: false};
    const list = sorted([...rows.slice(0, cur + 1), row, ...rows.slice(cur + 1)]); change(list, list.indexOf(row));
    box.children[cur].querySelector("textarea").focus();
  },
  remove() { if (rows.length < 2) { say("Phải còn ít nhất một dòng"); return; } change(rows.filter((_, i) => i !== cur)); },
  checked() { change(swap(cur, {...rows[cur], checked: true})); },
  undo() { step(past, future); }, redo() { step(future, past); },
  shift() {
    const by = Number(($("by").value || "0").replace(",", ".")), from = $("shift-from").value === "here" ? cur : 0;
    if (!Number.isFinite(by) || !by) { say("Nhập số giây cần dời, ví dụ 0,5 hoặc -1"); return; }
    if (rows[from].start + by < 0) { say("Dời như vậy thì có dòng bắt đầu trước giây 0"); return; }
    change(sorted(rows.map((r, i) => i < from ? r : {...r, start: round(r.start + by), end: round(r.end + by)})));
  },
  async redo_ai() {
    const row = rows[cur], first = Math.max(0, cur - 8), near = rows.slice(first, cur + 9);
    if (!row.source.trim()) { say("Dòng này chưa có câu gốc để dịch"); return; }
    $("redo_ai").disabled = true; say("AI đang dịch lại dòng này…");
    const r = await call(url("suggest"), {rows: near, at: cur - first, hint: $("hint").value});
    $("redo_ai").disabled = false;
    if (!r) return;
    const at = rows.indexOf(row); // người dùng có thể đã sửa chỗ khác trong lúc chờ
    if (at < 0) { say("Dòng này đã đổi trong lúc chờ, bỏ qua bản dịch mới"); return; }
    change(swap(at, {...row, text: (await r.json()).text}), at); say("Đã thay bằng bản dịch mới, bấm Hoàn tác nếu không ưng.");
  },
};
Object.keys(tools).forEach(k => { const b = $(k); if (b) { b.onmousedown = e => e.preventDefault(); b.onclick = tools[k]; } });

async function save() {
  const sent = rows, r = await call(url("save"), {version: doc.version, rows});
  if (!r) return false;
  const fresh = await r.json();
  doc.version = fresh.version; names = fresh.names; $("files").innerHTML = fresh.files;
  if (rows !== sent) { // gõ tiếp trong lúc đang lưu: bản mới dựa trên bản vừa lưu không khớp số dòng nữa
    say("Đã lưu, nhưng bạn vừa sửa thêm trong lúc lưu. Hãy sao chép phần đó rồi tải lại trang."); return false;
  }
  rows = fresh.rows; past = []; future = []; typing = ""; dirty = false; cur = Math.min(cur, rows.length - 1); draw(); say("Đã lưu");
  return true;
}
async function guardedSave() { box.inert = true; try { return await save(); } finally { box.inert = false; } }
$("save").onclick = guardedSave;
const ready = async () => !dirty || await guardedSave();
addEventListener("keydown", e => {
  if (!(e.ctrlKey || e.metaKey)) return;
  const inText = /TEXTAREA|INPUT/.test(document.activeElement.tagName);
  const key = e.key.toLowerCase(), run = key === "s" ? guardedSave : key === "enter" ? tools.play
    : !inText && key === "z" ? (e.shiftKey ? tools.redo : tools.undo) : !inText && key === "y" ? tools.redo : null;
  if (run) { e.preventDefault(); run(); }
});
$("only").onchange = () => box.classList.toggle("only", $("only").checked);

if (video) {
  video.ontimeupdate = () => {
    const t = video.currentTime;
    if (stopAt !== null && t >= stopAt) { stopAt = null; video.pause(); }
    box.querySelectorAll(".now").forEach(e => e.classList.remove("now"));
    const i = rows.findIndex(r => t >= r.start && t < r.end);
    if (i >= 0) {
      box.children[i].classList.add("now");
      if ($("follow").checked && !video.paused) box.children[i].scrollIntoView({block: "center"});
    }
  };
  video.onseeking = () => { if (stopAt !== null && Math.abs(video.currentTime - rows[cur].start) > 0.5) stopAt = null; };
  video.onerror = () => { $("proxy").hidden = false; say("Trình duyệt không phát được định dạng này. Bấm \"Tạo bản xem thử\"."); };
  if (video.error) video.onerror();
}

// --- việc chạy nền ---
const on = (id, run) => { const b = $(id); if (b) b.onclick = run; };
on("proxy", async () => { if (await ready()) job(url("proxy")); });
on("burn", async () => { if (await applyStyle() && await ready()) job(url("burn")); });
on("soft", async () => { if (await ready()) job(url("soft")); });

const profile = $("profile");
if (profile) {
  profile.querySelectorAll("button.add").forEach(b => b.onclick = () => {
    const body = profile.querySelector(`tbody[data-list="${b.dataset.list}"]`);
    body.appendChild(body.querySelector("template").content.firstElementChild.cloneNode(true));
  });
  $("again").onclick = async () => {
    if (!await ready()) return;
    const data = {};
    profile.querySelectorAll("[data-key]").forEach(t => data[t.dataset.key] = t.value);
    profile.querySelectorAll("tbody[data-list]").forEach(body => data[body.dataset.list] =
      [...body.querySelectorAll("tr")].map(line => Object.fromEntries([...line.querySelectorAll("[data-f]")].map(i => [i.dataset.f, i.value]))));
    box.inert = true;
    await job(url("retranslate"), {profile: data, review: $("again-review").checked});
    if (!seen) box.inert = false;
  };
}

// --- kiểu chữ ---
const looks = $("looks");
let styled = false;
function styleNow() {
  const custom = {}, base = doc.looks[looks.look.value];
  for (const [k, v] of Object.entries(base)) {
    const e = looks[k], now = typeof v === "boolean" ? e.checked : typeof v === "number" ? Number(e.value) : e.value;
    if (String(now).toLowerCase() !== String(v).toLowerCase()) custom[k] = now; // chỉ gửi phần khác với mẫu
  }
  return {look: looks.look.value, custom, bilingual: looks.bilingual.checked};
}
function fill(values) {
  for (const [k, v] of Object.entries(values)) if (typeof v === "boolean") looks[k].checked = v; else looks[k].value = typeof v === "string" && v[0] === "#" ? v.toLowerCase() : v;
}
async function applyStyle(asDefault = false) {
  if (!looks || (!styled && !asDefault)) return true;
  const r = await call(url("style"), {...styleNow(), default: asDefault});
  if (r) styled = false;
  return !!r;
}
if (looks) {
  let timer, asked = 0, last;
  const preview = async () => {
    const r = rows[cur], at = video && video.currentTime > 0 ? video.currentTime : (r.start + r.end) / 2, mine = ++asked;
    const got = await call(url("preview"), {...styleNow(), at, text: out(r), source: r.source});
    if (!got || mine !== asked) return;
    const next = URL.createObjectURL(await got.blob());
    $("shot").src = next; $("shot").hidden = false; if (last) URL.revokeObjectURL(last); last = next;
  };
  const later = () => { clearTimeout(timer); timer = setTimeout(preview, 400); };
  looks.look.value = doc.look; fill({...doc.looks[doc.look], ...doc.custom});
  looks.oninput = e => { styled = true; if (e.target.name === "look") fill(doc.looks[looks.look.value]); later(); };
  looks.onsubmit = e => e.preventDefault();
  looks.closest("details").ontoggle = e => { if (e.target.open) later(); };
  $("shoot").onclick = preview;
  $("reset").onclick = () => { fill(doc.looks[looks.look.value]); styled = true; later(); };
  $("style-save").onclick = async () => { styled = true; if (await applyStyle()) say("Đã lưu kiểu chữ cho video này. Bấm \"Gắn vào video\" để xuất."); };
  $("style-default").onclick = async () => { if (await applyStyle(true)) say("Đã lưu. Video mới chọn \"Kiểu đã lưu\" sẽ dùng kiểu này."); };
}

// --- lồng tiếng ---
const cast = $("cast");
if (cast) {
  let info = null;
  const pitches = [["0.9", tr("trầm hơn")], ["1", tr("thường")], ["1.13", tr("cao hơn")], ["1.22", tr("cao nhất")]];
  const short = name => name.replace(/^[a-z]{2,3}-[A-Za-z]+-/, "").replace(/Neural$/, ""); // vi-VN-HoaiMyNeural -> HoaiMy
  const player = new Audio();
  const pick = line => { const [v, p] = line.querySelectorAll("select"); return v.value ? `${v.value}@${p.value}` : ""; };
  const load = async () => {
    if (!await ready()) return;
    say("Đang lấy danh sách giọng…");
    const r = await call(url("voices"), {});
    if (!r) return;
    info = await r.json(); say("");
    $("bed").value = Math.round(info.bed * 100);
    cast.replaceChildren(...info.speakers.map(s => {
      const line = document.createElement("tr"), voice = document.createElement("select"), tone = document.createElement("select"), hear = document.createElement("button");
      const [name, pitch] = (s.chosen || "@1").split("@");
      voice.append(new Option(tr("Tự chọn ({})", short(s.auto.split("@")[0])), ""), ...info.voices.map(v => new Option(v.gender ? `${short(v.name)} (${tr(v.gender)})` : short(v.name), v.name)));
      voice.value = name; tone.append(...pitches.map(([v, t]) => new Option(t, v))); tone.value = pitch; if (!tone.value) tone.value = "1";
      voice.setAttribute("aria-label", tr("Giọng của {}", tr(s.name))); tone.setAttribute("aria-label", tr("Cao độ của {}", tr(s.name)));
      const sync = () => { tone.disabled = !voice.value; }; voice.onchange = sync; sync();
      hear.type = "button"; hear.textContent = tr("Nghe thử");
      hear.onclick = async () => {
        hear.disabled = true; say("Đang tạo giọng thử… Dịch vụ miễn phí có lúc chập chờn, có thể mất tới một phút.");
        const got = await call(url("try-voice"), {voice: pick(line) || s.auto, text: s.sample});
        hear.disabled = false;
        if (got) { say(""); player.src = URL.createObjectURL(await got.blob()); player.play(); }
      };
      const who = document.createElement("td"); who.textContent = tr(s.name) + (s.labels[0] && s.labels[0] !== s.name ? ` (${s.labels.join(", ")})` : "");
      line.append(who, ...[voice, tone, hear].map(e => { const td = document.createElement("td"); td.append(e); return td; }));
      return line;
    }));
  };
  cast.closest("details").ontoggle = e => { if (e.target.open && !info) load(); };
  $("dub").onclick = async () => {
    if (!await applyStyle() || !await ready()) return;
    const body = {voice: $("dub-voice").value, burned: $("dub-burn").checked};
    if (info) {
      body.bed = Number($("bed").value) / 100; body.voices = {};
      info.speakers.forEach((s, i) => s.labels.forEach(l => { body.voices[l] = pick(cast.children[i]); }));
    }
    job(url("dub"), body);
  };
}
draw();
