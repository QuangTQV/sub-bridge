// Dùng chung cho mọi trang: gọi máy chủ, theo dõi tiến độ, trang chính, trang cài đặt.
const $ = id => document.getElementById(id);
const token = document.querySelector("meta[name=token]").content;
const words = JSON.parse($("words").textContent);
// Dịch câu tiếng Việt sang ngôn ngữ giao diện; {} lần lượt được thay bằng các tham số.
const tr = (text, ...values) => (words[text] || text).replace(/\{\}/g, () => values.shift());
let hide;
const say = text => { // báo xong thì tự ẩn, lỗi và tiến độ thì để lại
  clearTimeout(hide); $("state").textContent = tr(text);
  if (/^Đã /.test(text)) hide = setTimeout(() => { $("state").textContent = ""; }, 6000);
};
let closed = false, seen = false, unsaved = () => false;

async function call(url, body) {
  let r;
  try { r = await fetch(url, {method: "POST", headers: {"X-Token": token}, body: body === undefined ? undefined : JSON.stringify(body)}); }
  catch (e) { say("Lỗi: mất kết nối tới SubBridge, hãy xem cửa sổ dòng lệnh còn chạy không"); return null; }
  if (!r.ok) { say(tr("Lỗi: {}", decodeURIComponent(await r.text()))); return null; }
  return r;
}
// Việc chạy nền: gửi lệnh rồi theo dõi tới khi xong.
async function job(url, body) { if (await call(url, body)) { seen = true; poll(); } }

// Nguồn AI "dán tay": hiện lời nhắc để người dùng đem sang ứng dụng AI khác.
let asking = 0;
async function showPrompt(id) {
  if (id) {
    const r = await call("/prompt", {});
    if (!r) return;
    const ask = await r.json();
    if (!ask.prompt) return;
    $("prompt").value = ask.prompt; $("reply").value = "";
    $("round").textContent = tr("Lần {}, {} ký tự", ask.id, ask.prompt.length);
    id = ask.id;
  }
  asking = id; $("paste").hidden = !id;
  if (id) $("paste").scrollIntoView({block: "nearest"});
}
async function copyPrompt() {
  try { await navigator.clipboard.writeText($("prompt").value); } catch (e) { $("prompt").select(); document.execCommand("copy"); }
  $("copy").textContent = tr("Đã chép ✓"); setTimeout(() => { $("copy").textContent = tr("Chép lời nhắc"); }, 2000); $("reply").focus();
}
$("copy").onclick = copyPrompt;
$("chats").onclick = async e => { if (e.target.value) { await copyPrompt(); window.open(e.target.value, "_blank", "noopener"); } };
$("paste-send").onclick = async () => {
  let text;
  try { text = await navigator.clipboard.readText(); }
  catch (e) { say("Trình duyệt chưa cho đọc bộ nhớ tạm. Hãy bấm Ctrl+V vào ô trả lời rồi bấm Gửi câu trả lời."); $("reply").focus(); return; }
  const plain = t => t.replace(/\s+/g, " ").trim();
  if (plain(text) === plain($("prompt").value)) { say("Bộ nhớ tạm vẫn là lời nhắc. Hãy chép câu trả lời của AI trước."); return; }
  $("reply").value = text;
  await $("send").onclick();
};
$("send").onclick = async () => {
  $("send").disabled = true;
  if (await call("/answer", {id: asking, text: $("reply").value})) { $("paste").hidden = true; say("Đã nhận"); }
  $("send").disabled = false;
};

async function poll() {
  if (closed) return;
  let s;
  try { s = await (await fetch("/status")).json(); } catch (e) { setTimeout(poll, 3000); return; }
  document.querySelectorAll("button.job").forEach(b => b.disabled = s.running);
  $("stop").hidden = !s.running;
  if (s.ask !== asking) await showPrompt(s.ask);
  if (s.running) { seen = true; say(s.name + ": " + s.message + "…"); setTimeout(poll, 1500); return; }
  const locked = $("rows"); if (locked) locked.inert = false;
  if (s.stopped && seen) { seen = false; say("Đã dừng. Chạy lại sẽ làm tiếp từ chỗ dở."); return; }
  if (s.error && seen) say(tr("Lỗi: {} (chạy lại sẽ làm tiếp từ chỗ dở)", s.error));
  else if (seen) {
    seen = false;
    const here = "/job/" + s.done;
    if (location.pathname === "/" || (location.pathname === here && !unsaved())) location.href = here;
    else say(unsaved() ? "Đã xong. Hãy lưu chỉnh sửa rồi tải lại trang để thấy file mới." : "Đã xong. Kết quả có ở trang chính.");
  }
}

$("stop").onclick = async () => { $("stop").disabled = true; if (await call("/stop", {})) say("Đang dừng…"); setTimeout(() => { $("stop").disabled = false; }, 3000); };
$("language").onclick = async e => { if (e.target.value && await call("/language", {to: e.target.value})) location.reload(); };

const form = $("new");
if (form) form.onsubmit = e => {
  e.preventDefault();
  const f = form.file.files[0], link = f ? "" : form.link.value.trim();
  if (!f && !link) { say("Hãy chọn file hoặc dán link."); return; }
  const q = new URLSearchParams({name: f ? f.name : "", link});
  for (const k of ["to", "source", "style", "look", "note", "series", "dub"]) q.set(k, form[k].value);
  if (form.speakers.checked) q.set("speakers", form.people.value || "-1");
  for (const k of ["bilingual", "fix", "burn", "review", "music", "vision", "track", "soft"]) if (form[k].checked) q.set(k, "1");
  const x = new XMLHttpRequest();
  x.open("POST", "/create?" + q);
  x.setRequestHeader("X-Token", token);
  x.upload.onprogress = p => say(tr("Đang tải lên {}%", Math.round(100 * p.loaded / p.total)));
  x.onload = () => { if (x.status === 202) { seen = true; poll(); } else say(tr("Lỗi: {}", decodeURIComponent(x.responseText))); };
  x.onerror = () => say("Lỗi: mất kết nối tới máy chủ");
  x.send(f || null);
};

const settings = $("settings");
if (settings) {
  const changed = {};
  const make = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
  for (const group of JSON.parse($("data").textContent)) {
    const box = make("details", {open: !group.folded}, make("summary", {textContent: group.title}));
    for (const f of group.fields) {
      let input;
      if (f.kind === "choice" || f.kind === "switch") {
        const all = f.kind === "switch" ? [["1", tr("Bật")], ["0", tr("Tắt")]] : f.choices.map(c => [c, c]);
        input = make("select", {}, ...all.map(([v, t]) => new Option(t, v)));
        input.value = f.value || f.default;
      } else if (f.kind === "pick") {
        const own = f.value && !f.choices.some(c => c.value === f.value);
        input = make("select", {}, ...f.choices.map(c => new Option(c.name, c.value)), ...(own ? [new Option(f.value, f.value)] : []), new Option(tr("Khác…"), "\0"));
        input.value = f.value || f.default;
      } else {
        input = make("input", {type: f.kind === "key" ? "password" : "text", value: f.value, autocomplete: f.kind === "key" ? "new-password" : "off",
          placeholder: f.kind === "key" ? (f.set ? tr("đã có, nhập khóa mới để thay") : tr("chưa có")) : f.default});
      }
      input.id = f.key;
      const about = make("div", {className: "help", textContent: f.help});
      const explain = () => { if (f.kind === "pick") about.textContent = [(f.choices.find(c => c.value === input.value) || {}).about, f.help].filter(Boolean).join(" "); };
      explain();
      if (f.kind === "pick") input.addEventListener("change", () => {
        if (input.value === "\0") {
          const name = (prompt(tr("Tên model trên Hugging Face hoặc thư mục trên máy")) || "").trim();
          if (name) input.add(new Option(name, name), input.length - 1);
          input.value = name || f.value || f.default;
          changed[f.key] = input.value;
        }
        explain();
      });
      input.onchange = () => { changed[f.key] = input.value; if (f.kind === "key" && !input.value) delete changed[f.key]; };
      const cell = make("div", {}, input);
      if (f.kind !== "key") input.style.width = "100%";
      else if (f.set) cell.append(" ", make("button", {type: "button", textContent: tr("Xóa khóa"), onclick: () => {
        changed[f.key] = ""; input.value = ""; input.placeholder = tr("sẽ xóa khi bấm Lưu"); }}));
      const label = make("label", {textContent: f.label, htmlFor: f.key});
      box.append(make("div", {className: "field"}, label, cell, ...(f.help || f.kind === "pick" ? [about] : [])));
    }
    settings.append(box);
  }
  const fillIn = (key, value) => { const e = $(key); e.value = value; e.closest("details").open = true; e.onchange(); };
  $("find").onclick = async () => {
    say("Đang tìm…");
    const r = await call("/find-ai", {});
    if (!r) return;
    const all = await r.json();
    say("");
    $("found").replaceChildren(make("p", {textContent: tr("Bấm để thêm vào cuối thứ tự nguồn, rồi bấm Lưu:")}), ...all.map(f => {
      const pick = f.models && f.models.length ? make("select", {ariaLabel: tr("Model")}, ...f.models.map(m => new Option(m))) : "";
      const add = make("button", {type: "button", textContent: "+ " + f.title, onclick: () => {
        const order = ($("LLM_CHAIN").value || $("LLM_CHAIN").placeholder).split(",").map(n => n.trim()).filter(n => n && n !== f.name);
        fillIn("LLM_CHAIN", [...order, f.name].join(","));
        if (f.base) fillIn("LOCAL_BASE_URL", f.base);
        if (pick) fillIn(f.name.toUpperCase() + "_MODEL", pick.value);
      }});
      return make("p", {}, add, " ", pick);
    }));
  };
  $("keep").onclick = async () => {
    if (!Object.keys(changed).length) { say("Chưa đổi gì."); return; }
    if (await call("/settings", changed)) { sessionStorage.saved = "1"; location.reload(); }
  };
  if (sessionStorage.saved) { delete sessionStorage.saved; say("Đã lưu, có hiệu lực ngay."); }
  const windows = async (body, undo) => { const r = await call("/windows", body); if (r) say(decodeURIComponent(await r.text())); else if (undo) undo(); };
  if ($("desktop")) {
    $("desktop").onclick = () => windows({do: "desktop"});
    $("startup").onchange = e => windows({do: "startup", on: e.target.checked}, () => { e.target.checked = !e.target.checked; });
    $("quit").onclick = async () => { const r = await call("/quit", {}); if (r) { closed = true; document.body.replaceChildren(Object.assign(document.createElement("h2"), {textContent: tr("SubBridge đã tắt. Bạn có thể đóng trang này.")})); } };
  }
  $("check").onclick = async () => {
    if (Object.keys(changed).length) { say("Hãy bấm Lưu trước khi thử."); return; }
    say("Đang gọi thử từng nguồn AI…");
    const r = await call("/check-ai");
    if (r) say((await r.json()).map(([n, t]) => n + ": " + t).join(" · ") || "LLM_CHAIN đang trống");
  };
}
poll();
