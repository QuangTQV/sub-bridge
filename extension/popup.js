const $ = id => document.getElementById(id);
document.documentElement.lang = chrome.i18n.getUILanguage();
document.querySelectorAll("[data-t]").forEach(e => { e.textContent = t(e.dataset.t); });
let tab = null, o, reachable = false;
const tell = message => chrome.tabs.sendMessage(tab.id, message, {frameId: 0}).catch(() => null);
const set = change => { Object.assign(o, change); return chrome.storage.local.set(change); };

function show(s, note = "") {
  const busy = s && s.task && (s.task.state === "queued" || s.task.state === "running");
  let text = note, bad = !!note;
  if (!note && s) {
    if (!s.hasVideo) text = t("noVideo");
    else if (busy) text = s.task.state === "queued" && s.task.position ? t("inQueue", s.task.position) : (s.task.message || t("working")) + "…";
    else if (s.task && s.task.state === "error") { text = t("failed", s.task.error); bad = true; }
    else if (s.problem && reachable) { text = s.problem; bad = true; }
    else if (s.rows) text = t(s.job && s.job.quick ? "haveQuick" : "have", s.rows);
  }
  if (!s) text = note || t("unsupported");
  $("state").textContent = text; $("state").className = bad ? "bad" : "";
  $("create").disabled = !s || !s.hasVideo || !reachable || busy;
  $("create").textContent = t(s && s.job ? "again" : "create");
  $("made").hidden = !s || (!s.rows && !busy);
  $("edit").hidden = !s || !s.job; $("panel").hidden = $("download").hidden = !s || !s.rows;
  $("cancel").hidden = !busy; $("cancel").textContent = t(busy && s.task.state === "running" ? "stop" : "cancel");
  $("offset").value = s ? (s.offset > 0 ? "+" : "") + s.offset + " s" : "0 s";
  $("earlier").disabled = $("later").disabled = !s || !s.rows;
  $("live").className = s && s.live ? "on" : ""; $("live").textContent = t(s && s.live ? "liveStop" : "live");
  $("live").disabled = !s || !reachable;
}
async function refresh(note) { show(await tell({do: "state"}), note); }

async function countWords() {
  const {words = []} = await chrome.storage.local.get("words");
  $("words").hidden = !words.length; $("count").textContent = t("savedWords", words.length);
  return words;
}
// Ô bắt đầu bằng = + - @ bị Excel hiểu là công thức, nên chặn bằng dấu nháy.
const cell = x => { x = String(x || ""); return '"' + (/^[=+\-@\t]/.test(x) ? "'" + x : x).replace(/"/g, '""') + '"'; };
const COLUMNS = ["word", "reading", "kind", "meaning", "note", "sentence", "translation", "link"];
const csv = words => "\uFEFF" + [COLUMNS.join(","), ...words.map(w => COLUMNS.map(k => cell(w[k])).join(","))].join("\r\n");

async function connect() {
  const r = await api("find", {url: "http://127.0.0.1/", to: ""});
  reachable = !!(r && !r.offline);
  $("server").textContent = t(reachable ? "connected" : "disconnected"); $("server").className = reachable ? "on" : "";
  $("offline").hidden = reachable;
}

async function main() {
  o = await loadOptions();
  [tab] = await chrome.tabs.query({active: true, currentWindow: true});
  const names = new Intl.DisplayNames([chrome.i18n.getUILanguage()], {type: "language"});
  const codes = ["vi", "en", "zh-CN", "zh-TW", "ja", "ko", "th", "id", "fr", "de", "es", "pt-BR", "it", "ru", "uk", "pl", "nl", "tr", "ar", "hi"];
  if (o.to && !codes.includes(o.to)) codes.push(o.to);
  $("to").append(...codes.map(c => new Option(names.of(c), c)).sort((a, b) => a.text.localeCompare(b.text)), new Option(t("original"), ""));
  for (const id of ["to", "style", "note", "size", "bottom"]) { $(id).value = o[id]; }
  $("to").onchange = $("style").onchange = $("note").onchange = e => set({[e.target.id]: e.target.value});
  $("size").oninput = $("bottom").oninput = e => set({[e.target.id]: Number(e.target.value)});
  for (const id of ["shown", "bilingual", "box", "speak", "review", "speakers", "music", "autoShow", "autoMake", "learn", "autoPause"]) { $(id).checked = o[id]; $(id).onchange = e => set({[id]: e.target.checked}); }
  for (const r of document.querySelectorAll("[name=mode]")) { r.checked = r.value === o.mode; r.onchange = () => set({mode: r.value}); }
  $("server-url").value = o.server;
  $("server-url").onchange = async e => { await set({server: e.target.value.trim().replace(/\/+$/, "") || DEFAULTS.server}); await connect(); refresh(); };

  $("web").onclick = () => chrome.runtime.sendMessage({open: "/"});
  $("retry").onclick = async () => { await connect(); await tell({do: "check"}); refresh(); };
  $("create").onclick = async () => {
    $("create").disabled = true; await set({note: $("note").value});
    const r = await tell({do: "create"}); refresh(r && !r.ok ? r.error : "");
  };
  $("cancel").onclick = async () => { const s = await tell({do: "state"}), r = await api("cancel", {url: s.url}); await tell({do: "check"}); await tell({do: "say", text: r.ok ? r.data : r.error}); refresh(); };
  $("edit").onclick = async () => { const s = await tell({do: "state"}); if (s.job) chrome.runtime.sendMessage({open: "/job/" + s.job.id}); };
  $("panel").onclick = async () => { await tell({do: "panel"}); window.close(); };
  $("download").onclick = async () => {
    const f = await tell({do: "srt"}), a = Object.assign(document.createElement("a"), {href: URL.createObjectURL(new Blob([f.text], {type: "text/plain"})), download: f.name}); a.click();
  };
  $("earlier").onclick = async () => show(await tell({do: "offset", by: -.5}));
  $("later").onclick = async () => show(await tell({do: "offset", by: .5}));
  $("offset").onclick = async () => show(await tell({do: "offset"}));
  $("file").onchange = async e => {
    const f = e.target.files[0]; if (!f) return;
    const r = await tell({do: "load", text: await f.text(), name: f.name}); r && r.error ? refresh(r.error) : show(r);
  };
  $("live").onclick = async () => {
    const s = await tell({do: "state"});
    if (s && s.live) { await chrome.runtime.sendMessage({liveStop: true}); return refresh(); }
    $("live").disabled = true;
    try {
      const stream = await chrome.tabCapture.getMediaStreamId({targetTabId: tab.id});
      const r = await chrome.runtime.sendMessage({liveStart: {tab: tab.id, stream}}); refresh(r.ok ? "" : r.error);
    } catch (e) { refresh(String(e.message || e)); }
  };
  $("export").onclick = async () => Object.assign(document.createElement("a"), {href: URL.createObjectURL(new Blob([csv(await countWords())], {type: "text/csv"})), download: "subbridge-words.csv"}).click();
  $("clear").onclick = async () => { if (confirm(t("clearSure"))) { await chrome.storage.local.remove("words"); countWords(); } };
  countWords();
  $("keys").onclick = () => chrome.tabs.create({url: "chrome://extensions/shortcuts"});

  await chrome.runtime.sendMessage({ensure: tab.id});
  await connect();
  const s = await tell({do: "state"});
  show(s && s.hasVideo && !s.rows && !s.task && reachable ? await tell({do: "check"}) : s);
  setInterval(() => { if (!$("state").classList.contains("bad")) refresh(); }, 1500);
}
main();
