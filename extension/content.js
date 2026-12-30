// Hiện phụ đề đè lên video, theo dõi tiến độ, bảng lời thoại và nút trong trình phát YouTube.
(() => {
  if (window.subbridge) return;
  window.subbridge = true;
  const YOUTUBE = /(^|\.)youtube(-nocookie)?\.com$/.test(location.hostname);
  let o = {...DEFAULTS}, video = null, page = "", rows = [], job = null, task = null, translated = false, offset = 0;
  let live = null, shownKey = "", current = -1, lastPoll = 0, polling = false, version = "", spoken = -1, problem = "", loaded = "", stopped = -1;

  // --- khung hiển thị ---
  const make = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
  const host = make("div"), root = host.attachShadow({mode: "open"});
  host.style.cssText = "all:initial;position:fixed;left:0;top:0;width:0;height:0;z-index:2147483647;pointer-events:none";
  const style = make("style", {textContent: `
    #subs,#chip,#panel,#card{font-family:"Segoe UI",Roboto,"Noto Sans",Arial,sans-serif}
    #subs{position:fixed;text-align:center;pointer-events:none;line-height:1.35}
    #subs div{display:inline-block;max-width:92%;white-space:pre-wrap;color:#fff;font-weight:600;padding:.12em .5em;border-radius:.25em;pointer-events:auto;cursor:ns-resize;
      user-select:text;text-shadow:0 0 .12em #000,0 0 .12em #000,0 .05em .15em #000}
    #subs.box div{background:rgba(0,0,0,.72);text-shadow:none}
    #subs .src{font-size:.72em;font-weight:400;opacity:.9} #subs .wait{opacity:.75;font-style:italic}
    #subs .w{cursor:pointer;border-radius:.2em} #subs .w:hover{background:#2f55d4}
    #card{position:fixed;width:min(340px,90vw);background:#fff;color:#1c2130;font-size:14px;line-height:1.45;padding:12px 14px;border-radius:12px;box-shadow:0 8px 32px rgba(0,0,0,.35);pointer-events:auto}
    #card b{font-size:17px} #card small{color:#6a7288;margin-left:6px} #card p{margin:6px 0} #card .note{color:#4d566e;font-size:13px}
    #card button{font:inherit;color:inherit;background:#fff;border:1px solid #cdd3e0;border-radius:7px;padding:4px 10px;margin:4px 6px 0 0;cursor:pointer} #card button:disabled{opacity:.55;cursor:default}
    #chip{position:fixed;max-width:min(420px,80vw);background:rgba(20,24,36,.92);color:#fff;font-size:13px;line-height:1.4;padding:7px 12px;border-radius:8px}
    #panel{position:fixed;right:12px;top:70px;width:min(360px,90vw);height:min(70vh,620px);display:flex;flex-direction:column;background:#fff;color:#1c2130;font-size:14px;
      border-radius:12px;box-shadow:0 8px 32px rgba(0,0,0,.35);pointer-events:auto;overflow:hidden}
    #panel header{display:flex;gap:6px;padding:10px;border-bottom:1px solid #e3e6ee} #panel input{flex:1;min-width:0}
    #panel input,#panel button{font:inherit;color:inherit;background:#fff;border:1px solid #cdd3e0;border-radius:7px;padding:5px 9px} #panel button{cursor:pointer}
    #list{overflow:auto;flex:1} #list button{display:block;width:100%;text-align:left;border:0;border-radius:0;border-bottom:1px solid #f0f2f7;padding:7px 12px}
    #list button:hover{background:#f3f5fb} #list button.now{background:#e6ecff} #list time{color:#6a7288;font-size:12px;margin-right:6px} #list small{display:block;color:#6a7288}
    [hidden]{display:none!important}`});
  const subs = make("div", {id: "subs"}), chip = make("div", {id: "chip", hidden: true}), panel = make("div", {id: "panel", hidden: true}), card = make("div", {id: "card", hidden: true});
  chip.setAttribute("role", "status");
  const search = make("input", {type: "search", placeholder: t("searchLines")}), list = make("div", {id: "list"});
  search.setAttribute("aria-label", t("searchLines"));
  panel.append(make("header", {}, search, make("button", {textContent: t("copy"), onclick: copyAll}), make("button", {textContent: "✕", title: t("close"), onclick: () => { panel.hidden = true; }})), list);
  root.append(style, subs, chip, panel, card);
  // Trang có phím tắt riêng (YouTube) không được nhận phím gõ trong ô tìm.
  for (const name of ["keydown", "keyup", "keypress"]) for (const box of [panel, card]) box.addEventListener(name, e => { e.stopPropagation(); if (name === "keydown" && e.key === "Escape") box === card ? closeCard() : (panel.hidden = true); });

  let chipTimer;
  function say(text, stay = false) {
    clearTimeout(chipTimer); chip.textContent = text; chip.hidden = !text;
    if (text && !stay) chipTimer = setTimeout(() => { chip.hidden = true; }, 6000);
  }

  // --- video và vị trí ---
  function biggest() {
    let best = null, size = 0;
    for (const v of document.querySelectorAll("video")) {
      const r = v.getBoundingClientRect(), s = r.width * r.height;
      if (s > size && r.width > 120) { best = v; size = s; }
    }
    return best;
  }
  function place() {
    const full = document.fullscreenElement, parent = full && full.tagName !== "VIDEO" ? full : document.documentElement;
    if (host.parentNode !== parent) parent.append(host);
    if (!video) return;
    const r = video.getBoundingClientRect(), visible = r.width > 0 && r.bottom > 0 && r.top < innerHeight;
    subs.hidden = !visible; if (!visible) return;
    Object.assign(subs.style, {left: r.left + "px", width: r.width + "px", bottom: (innerHeight - r.bottom + r.height * o.bottom / 100) + "px",
      fontSize: Math.max(12, Math.min(r.width / 32, r.height / 16) * o.size / 100) + "px"});
    if (!card.hidden) Object.assign(card.style, {left: Math.max(8, Math.min(innerWidth - card.offsetWidth - 8, cardAt - card.offsetWidth / 2)) + "px", top: Math.max(8, subs.getBoundingClientRect().top - card.offsetHeight - 10) + "px"});
    Object.assign(chip.style, {left: Math.max(8, r.left + 12) + "px", top: Math.max(8, r.top + 12) + "px"});
  }
  let drag = null;
  subs.addEventListener("pointerdown", e => { drag = {y: e.clientY, bottom: o.bottom}; e.target.setPointerCapture(e.pointerId); });
  subs.addEventListener("pointermove", e => {
    if (!drag || !video) return;
    if (Math.abs(e.clientY - drag.y) > 3) drag.moved = true;
    if (!drag.moved) return;
    o.bottom = Math.max(0, Math.min(88, Math.round(drag.bottom + 100 * (drag.y - e.clientY) / video.getBoundingClientRect().height))); place();
  });
  let dragged = false;
  subs.addEventListener("pointerup", () => { dragged = !!(drag && drag.moved); if (drag && drag.bottom !== o.bottom) chrome.storage.local.set({bottom: o.bottom}); drag = null; });
  subs.addEventListener("pointercancel", () => { drag = null; });
  subs.addEventListener("click", e => { e.stopPropagation(); if (!dragged && e.target.className === "w") lookUp(e.target); });

  // --- học ngoại ngữ: bấm vào từ để xem nghĩa trong câu ---
  const words = text => {
    try { return [...new Intl.Segmenter((job && job.language) || undefined, {granularity: "word"}).segment(text)].map(s => s.isWordLike ? make("span", {className: "w", textContent: s.segment}) : s.segment); }
    catch (e) { return text.split(/(\s+)/).map(s => s.trim() ? make("span", {className: "w", textContent: s}) : s); }
  };
  let cardAt = 0, resume = false, looking = 0;
  function closeCard() { card.hidden = true; looking++; if (resume && video) video.play(); resume = false; }
  async function lookUp(span) {
    const word = span.textContent, line = span.parentNode.textContent, row = (live ? live.rows : rows).find(r => (r.source || r.text) === line) || {}, mine = ++looking;
    const box = span.getBoundingClientRect(); cardAt = box.left + box.width / 2;
    if (!video.paused) { resume = true; video.pause(); }
    const link = YOUTUBE && new URL(location.href).searchParams.get("v") ? `https://youtu.be/${new URL(location.href).searchParams.get("v")}?t=${Math.floor(video.currentTime)}` : page;
    const shut = make("button", {textContent: t("close"), onclick: closeCard});
    card.replaceChildren(make("b", {textContent: word}), make("p", {textContent: t("lookingUp")}), shut); card.hidden = false; place();
    const r = await api("explain", {word, sentence: line, translation: row.source ? row.text : "", to: o.to});
    if (mine !== looking) return;
    if (!r || !r.ok) { card.replaceChildren(make("b", {textContent: word}), make("p", {textContent: r ? r.error : t("offline")}), shut); return place(); }
    const d = r.data, save = make("button", {textContent: t("saveWord"), onclick: async () => {
      save.disabled = true;
      const {words = []} = await chrome.storage.local.get("words"), name = d.word || word;
      if (!words.some(w => w.word === name && w.sentence === line)) await chrome.storage.local.set({words: [...words, {...d, word: name, sentence: line, translation: row.source ? row.text : "", link}]});
      save.textContent = t("savedWord");
    }});
    card.replaceChildren(make("b", {textContent: d.word || word}), make("small", {textContent: [d.reading, d.kind].filter(Boolean).join(" · ")}), make("p", {textContent: d.meaning}),
      ...(d.note ? [make("p", {className: "note", textContent: d.note})] : []), save, make("button", {textContent: t("hearWord"), onclick: () => {
        const u = new SpeechSynthesisUtterance(word), code = (job && job.language) || ""; u.lang = code; u.voice = speechSynthesis.getVoices().find(v => code && v.lang.toLowerCase().startsWith(code.split("-")[0].toLowerCase())) || null; speechSynthesis.cancel(); speechSynthesis.speak(u);
      }}), shut);
    place();
  }

  // --- vẽ phụ đề ---
  function indexAt(at) {
    let low = 0, high = rows.length - 1, found = -1;
    while (low <= high) { const mid = (low + high) >> 1; if (rows[mid].start <= at) { found = mid; low = mid + 1; } else high = mid - 1; }
    return found >= 0 && at < rows[found].end ? found : -1;
  }
  function paint(key, lines, plain = false) { // plain: dòng chính là tiếng gốc, không phải bản dịch
    if (key === shownKey) return;
    shownKey = key; subs.className = o.box ? "box" : "";
    subs.replaceChildren(...lines.flatMap(([text, kind], i) => [...(i ? [make("br")] : []), make("div", {className: kind}, ...(o.learn && kind !== "" || o.learn && plain ? words(text) : [text]))]));
  }
  function linesOf(row) {
    if (!row.text) return row.source ? [[row.source, "wait"]] : [];
    return [[row.text, ""], ...((o.bilingual || o.learn) && row.source && row.source !== row.text ? [[row.source, "src"]] : [])];
  }
  function draw() {
    const ad = YOUTUBE && document.querySelector(".ad-showing");
    document.documentElement.toggleAttribute("data-subbridge", o.shown && !!(rows.length || live));
    if (!o.shown || ad || !video) { current = -1; return paint("", []); }
    if (live) {
      // Bản dịch về sau câu gốc vài giây: đã có câu dịch thì chỉ hiện câu dịch, khỏi nhảy qua lại.
      const all = live.rows.filter(r => Date.now() < r.until), done = all.filter(r => r.text), fresh = (done.length ? done : all).slice(-2);
      return paint(JSON.stringify([fresh.map(r => [r.id, r.text]), o.bilingual, o.box, o.learn]), fresh.flatMap(linesOf));
    }
    const i = indexAt(video.currentTime - offset);
    if (i !== current) {
      current = i;
      if (!panel.hidden) mark();
    }
    if (i < 0) return paint("", []);
    paint(`${i} ${rows[i].text} ${o.bilingual} ${o.box} ${o.learn}`, linesOf(rows[i]), !rows[i].source || rows[i].source === rows[i].text);
    if (o.autoPause && !video.paused && stopped !== i && rows[i].end - (video.currentTime - offset) < .15 * video.playbackRate) { stopped = i; video.pause(); }
    if (o.speak && !video.paused && spoken !== i) { spoken = i; read(rows[i]); }
  }

  // --- đọc bằng giọng của trình duyệt ---
  let volume = null;
  const quiet = on => {
    if (!video) return;
    if (on && volume === null) { volume = video.volume; video.volume = volume * .25; }
    if (!on && volume !== null) { video.volume = volume; volume = null; }
  };
  function read(row) {
    if (!row.text) return;
    const code = translated ? o.to : (job && job.language) || o.to, voices = speechSynthesis.getVoices();
    const fit = voices.filter(v => v.lang.toLowerCase().replace("_", "-").startsWith(code.split("-")[0].toLowerCase()));
    if (voices.length && !fit.length) { say(t("noVoice", code)); return; }
    const say1 = new SpeechSynthesisUtterance(row.text);
    say1.voice = fit.find(v => /natural/i.test(v.name)) || fit[0] || null; say1.lang = say1.voice ? say1.voice.lang : code;
    say1.rate = Math.max(1, Math.min(1.8, row.text.length / 14 / Math.max(.8, row.end - row.start))) * video.playbackRate;
    say1.onstart = () => quiet(true);
    say1.onend = say1.onerror = () => { if (!speechSynthesis.pending) quiet(false); };
    if (speechSynthesis.pending) speechSynthesis.cancel(); // tụt lại thì bỏ câu cũ
    speechSynthesis.speak(say1);
  }
  const hush = () => { speechSynthesis.cancel(); quiet(false); spoken = -1; };

  // --- toàn màn hình của riêng thẻ video (không chèn khung vào được): dùng phụ đề của trình duyệt ---
  let native = null;
  function nativeTrack() {
    const on = o.shown && rows.length && video && document.fullscreenElement === video;
    if (!on) { if (native) native.mode = "disabled"; return; }
    if (!native || native.owner !== video) { native = video.addTextTrack("subtitles", "SubBridge"); native.owner = video; }
    native.mode = "showing";
    for (const cue of [...(native.cues || [])]) native.removeCue(cue);
    for (const r of rows) native.addCue(new VTTCue(Math.max(0, r.start + offset), Math.max(.1, r.end + offset), linesOf(r).map(l => l[0]).join("\n")));
  }
  document.addEventListener("fullscreenchange", () => { place(); nativeTrack(); });

  // --- bảng lời thoại ---
  const clock = s => { s = Math.max(0, Math.floor(s)); const h = Math.floor(s / 3600), m = String(Math.floor(s / 60) % 60).padStart(2, "0"); return (h ? h + ":" : "") + m + ":" + String(s % 60).padStart(2, "0"); };
  function fillPanel() {
    if (panel.hidden) return;
    const want = search.value.trim().toLowerCase();
    list.replaceChildren(...rows.flatMap((r, i) => want && !(r.text + " " + r.source).toLowerCase().includes(want) ? [] : [(() => {
      const b = make("button", {onclick: () => { video.currentTime = r.start + offset + .01; video.play(); }}, make("time", {textContent: clock(r.start)}), r.text || r.source,
        ...(o.bilingual && r.text && r.source !== r.text ? [make("small", {textContent: r.source})] : []));
      b.dataset.i = i; return b;
    })()]));
    mark();
  }
  function mark() {
    list.querySelector(".now")?.classList.remove("now");
    const b = list.querySelector(`[data-i="${current}"]`);
    if (b) { b.classList.add("now"); if (!panel.matches(":hover")) b.scrollIntoView({block: "center"}); }
  }
  search.oninput = fillPanel;
  async function copyAll() {
    try { await navigator.clipboard.writeText(rows.map(r => r.text || r.source).join("\n")); say(t("copied")); } catch (e) { say(t("copyFailed")); }
  }

  // --- lấy và tạo phụ đề ---
  function setRows(found, about) {
    const place = current; rows = found; translated = about.translated; version = about.version || ""; shownKey = ""; current = -1;
    fillPanel(); nativeTrack(); if (place < 0) spoken = -1;
  }
  async function fetchTrack(id, fresh) {
    const here = page, r = await api("track", {id, to: o.to});
    if (here !== page || !r || !r.ok || !r.data.rows.length) return false;
    // Đang làm dở thì chỉ thay khi có thêm bản dịch, tránh nháy.
    if (fresh || r.data.version !== version) setRows(r.data.rows, r.data);
    if (job && job.id === id) job.language = r.data.language;
    return true;
  }
  async function check(force = false) {
    if (polling || (loaded && !force)) return;
    polling = true; lastPoll = Date.now();
    const here = page;
    try {
      const r = await api("find", {url: here, to: o.to});
      if (here !== page || !r) return;
      problem = r.ok ? "" : r.error;
      if (!r.ok) { if (task) say(r.error, true); return; }
      const before = task; task = r.data.task;
      if (task && (task.state === "queued" || task.state === "running")) {
        say("SubBridge: " + (task.state === "queued" && task.position ? t("inQueue", task.position) : (task.message || t("working")) + "…"), true);
        if (task.id) await fetchTrack(task.id, false);
        return;
      }
      if (before && (before.state === "running" || before.state === "queued") && !task) say(t("stoppedWork"));
      if (before && before.state !== "done" && task) say(task.state === "done" ? t("ready") : t("failed", task.error), task.state === "error");
      const found = r.data.job;
      if (found && (o.autoShow || before || force)) {
        const same = job && job.id === found.id && version === found.version;
        job = {...found, language: job && job.id === found.id ? job.language : ""};
        if (!same) await fetchTrack(found.id, true);
      } else if (!found) { job = null; if (rows.length) setRows([], {}); }
      return r.data;
    } finally { polling = false; button(); }
  }
  async function create() {
    if (task && (task.state === "queued" || task.state === "running")) return {ok: true};
    loaded = ""; say("SubBridge: " + t("starting"), true);
    const r = await api("create", {url: page, at: video ? video.currentTime : 0, ...requestOf(o)});
    if (!r || !r.ok) { problem = r ? r.error : t("offline"); say(problem); return r; }
    task = {state: r.data.queued ? "queued" : "running", id: "", message: ""};
    if (!o.shown) chrome.storage.local.set({shown: true});
    setTimeout(() => check(true), 600);
    return r;
  }

  // --- tệp phụ đề trên máy ---
  function parse(text) {
    const time = "(?:(\\d+):)?(\\d\\d):(\\d\\d)[,.](\\d{3})", out = [];
    for (const block of text.replace(/^\uFEFF/, "").replace(/\r\n?/g, "\n").split(/\n\s*\n/)) {
      const lines = block.split("\n"), at = lines.findIndex(l => l.includes("-->")), m = at < 0 ? null : lines[at].match(new RegExp(time + "\\s*-->\\s*" + time));
      if (!m) continue;
      const n = m.slice(1).map(x => Number(x || 0)), body = lines.slice(at + 1).join("\n").replace(/<[^>]*>|\{\\[^}]*\}/g, "").trim();
      if (body) out.push({start: n[0] * 3600 + n[1] * 60 + n[2] + n[3] / 1000, end: n[4] * 3600 + n[5] * 60 + n[6] + n[7] / 1000, text: body, source: ""});
    }
    return out.sort((a, b) => a.start - b.start);
  }
  const stamp = s => { const ms = Math.max(0, Math.round(s * 1000)), p = (n, k = 2) => String(n).padStart(k, "0"); return `${p(Math.floor(ms / 3600000))}:${p(Math.floor(ms / 60000) % 60)}:${p(Math.floor(ms / 1000) % 60)},${p(ms % 1000, 3)}`; };
  const srt = () => rows.map((r, i) => `${i + 1}\n${stamp(r.start + offset)} --> ${stamp(r.end + offset)}\n${linesOf(r).map(l => l[0]).join("\n")}\n`).join("\n");

  // --- nút trong trình phát YouTube ---
  let knob = null;
  function button() {
    if (!YOUTUBE) return;
    const bar = document.querySelector(".ytp-right-controls");
    if (!bar) return;
    if (!knob) {
      knob = make("button", {className: "ytp-button", type: "button"});
      const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      svg.setAttribute("viewBox", "0 0 36 36"); svg.setAttribute("width", "100%"); svg.setAttribute("height", "100%");
      for (const [tag, set] of [["rect", {x: 7, y: 10, width: 22, height: 16, rx: 3, fill: "none", stroke: "#fff", "stroke-width": 2}], ["path", {d: "M11 18h6M19 18h6M11 22h9M22 22h3", stroke: "#fff", "stroke-width": 2}]]) {
        const e = document.createElementNS("http://www.w3.org/2000/svg", tag); for (const k in set) e.setAttribute(k, set[k]); svg.append(e);
      }
      knob.append(svg);
      knob.onclick = e => { e.stopPropagation(); rows.length ? toggle() : create(); };
    }
    if (knob.parentNode !== bar) bar.prepend(knob);
    const busy = task && (task.state === "queued" || task.state === "running");
    knob.title = "SubBridge: " + (rows.length ? t(o.shown ? "hideSubs" : "showSubs") : busy ? t("working") : t("create"));
    knob.setAttribute("aria-label", knob.title);
    knob.style.opacity = rows.length && o.shown ? "1" : busy ? ".5" : ".75";
    knob.style.filter = rows.length && o.shown ? "drop-shadow(0 2px 0 #4c7dff)" : "";
  }
  const toggle = () => chrome.storage.local.set({shown: !o.shown});
  if (YOUTUBE) document.documentElement.append(make("style", {textContent: "[data-subbridge] .ytp-caption-window-container{display:none!important}"}));

  // --- lệnh từ cửa sổ tiện ích, phím tắt, menu chuột phải ---
  const state = () => ({hasVideo: !!video, url: page, title: document.title, rows: rows.length, translated, waiting: rows.filter(r => !r.text).length, job, task, problem, offset, live: !!live, loaded});
  const actions = {
    state, create, toggle, check: () => check(true).then(state),
    bilingual: () => chrome.storage.local.set({bilingual: !o.bilingual}),
    replay: () => { if (!video || !rows.length) return; const at = video.currentTime - offset; let i = indexAt(at); if (i < 0) i = rows.findLastIndex(r => r.start <= at); if (i >= 0) { video.currentTime = rows[i].start + offset; video.play(); } },
    panel: () => { panel.hidden = !panel.hidden; fillPanel(); return state(); },
    offset: m => { offset = m.by ? Math.round((offset + m.by) * 10) / 10 : 0; shownKey = ""; nativeTrack(); return state(); },
    load: m => { const found = parse(m.text); if (!found.length) return {error: t("badFile")}; loaded = m.name; job = null; task = null; setRows(found, {translated: false}); say(t("loadedFile", m.name)); return state(); },
    srt: () => ({text: srt(), name: `${(job ? job.name : document.title).replace(/[<>:"/\\|?*]/g, "_").slice(0, 100)}${translated ? "." + o.to : ""}.srt`}),
    say: m => say(m.text),
    live: m => {
      if (m.state === "start") { live = {rows: []}; say(t("liveStarting"), true); return; }
      if (m.state === "stop" || m.closed) { live = null; shownKey = ""; say(m.error || t("liveStopped")); return; }
      if (!live) live = {rows: []};
      if (m.ready && !live.ready) { live.ready = true; say(t("liveOn")); }
      if (m.error) say(m.error);
      for (const r of m.rows) {
        const old = live.rows.find(x => x.id === r.id), until = Date.now() + Math.max(3500, 70 * (r.text || r.source).length + 1500);
        if (old) Object.assign(old, r, {until}); else live.rows.push({...r, until});
      }
      live.rows = live.rows.slice(-10);
    },
  };
  chrome.runtime.onMessage.addListener((m, from, reply) => {
    if (!m.do || !actions[m.do]) return;
    Promise.resolve(actions[m.do](m)).then(r => reply(r === undefined ? null : r));
    return true;
  });
  chrome.storage.onChanged.addListener((changes, area) => {
    if (area !== "local") return;
    const to = o.to;
    for (const k in changes) if (k in DEFAULTS) o[k] = changes[k].newValue === undefined ? DEFAULTS[k] : changes[k].newValue;
    shownKey = ""; place(); button(); nativeTrack(); fillPanel();
    if (!o.speak || !o.shown) hush();
    if (o.to !== to && !loaded) { version = ""; check(true); }
  });

  // --- vòng chính ---
  const address = () => location.href.split("#")[0];
  function moved() { // YouTube đổi video mà không tải lại trang
    page = address(); rows = []; job = task = null; version = problem = loaded = ""; offset = 0; current = stopped = -1; shownKey = ""; translated = false; resume = false; closeCard();
    hush(); say(""); fillPanel(); nativeTrack(); button();
  }
  const watching = () => !YOUTUBE || /^\/(watch|shorts\/|embed\/|live\/)/.test(location.pathname);
  let sameVideo = "", madeFor = "";
  function second() {
    const id = YOUTUBE ? new URL(location.href).searchParams.get("v") || location.pathname : address();
    if (id !== sameVideo) { sameVideo = id; moved(); lastPoll = 0; }
    const found = biggest();
    if (found !== video) { video = found; if (video) video.addEventListener("seeking", () => { hush(); stopped = -1; }); }
    if (!video || !watching()) return;
    button();
    const busy = task && (task.state === "queued" || task.state === "running");
    if (busy ? Date.now() - lastPoll > 1800 : !lastPoll) check().then(got => {
      const live = !Number.isFinite(video && video.duration);
      if (o.autoMake && YOUTUBE && got && !got.job && !got.task && !live && madeFor !== sameVideo && !document.hidden) { madeFor = sameVideo; create(); }
    });
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden && job && !loaded) check(true); }); // vừa sửa bên trình sửa quay lại
  loadOptions().then(got => {
    o = got; second();
    setInterval(second, 1000);
    setInterval(() => { if (document.hidden && !o.speak) return; place(); draw(); }, 100);
  });
})();
