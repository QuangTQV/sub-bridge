// Cầu nối giữa trang video và SubBridge chạy trên máy. Trang web không gọi thẳng được máy chủ, chỉ tiện ích gọi được.
importScripts("common.js");
let token = "";

async function server() {
  const {server} = await loadOptions();
  return /^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?$/.test(server) ? server : DEFAULTS.server; // chỉ nói chuyện với máy này
}

async function hello() {
  const reply = await (await fetch(await server() + "/ext/hello", {cache: "no-store"})).json();
  if (reply.app !== "SubBridge") throw new Error("not SubBridge");
  token = reply.token;
}

async function request(path, body) {
  try {
    if (!token) await hello();
    const send = async () => fetch(`${await server()}/ext/${path}`, {method: "POST", headers: {"X-Token": token}, body: JSON.stringify(body)});
    let r = await send();
    if (r.status === 403) { await hello(); r = await send(); } // SubBridge vừa được mở lại nên mã đã đổi
    const text = await r.text();
    if (!r.ok) return {ok: false, error: r.headers.get("Content-Type") === "text/plain" ? decodeURIComponent(text) : t("oldServer")};
    return {ok: true, data: r.headers.get("Content-Type") === "application/json" ? JSON.parse(text) : decodeURIComponent(text)};
  } catch (e) { token = ""; return {ok: false, offline: true, error: t("offline")}; }
}

// Trang ngoài YouTube chỉ được gắn mã khi người dùng bấm vào tiện ích.
async function ensure(tab) {
  try { await chrome.tabs.sendMessage(tab, {do: "state"}, {frameId: 0}); return true; } catch (e) { /* chưa gắn */ }
  try { await chrome.scripting.executeScript({target: {tabId: tab}, files: ["common.js", "content.js"]}); return true; } catch (e) { return false; }
}
const tell = async (tab, message) => await ensure(tab) ? chrome.tabs.sendMessage(tab, message, {frameId: 0}).catch(() => null) : null;

function badge(text, color = "#2f55d4") {
  chrome.action.setBadgeBackgroundColor({color}); chrome.action.setBadgeText({text});
  if (text) setTimeout(() => chrome.action.setBadgeText({text: ""}), 4000);
}

// --- phụ đề trực tiếp ---
async function liveStart({tab, stream}) {
  await liveStop();
  const o = await loadOptions();
  const made = await request("live-start", {to: o.to, note: o.note});
  if (!made.ok) return made;
  if (!(await chrome.runtime.getContexts({contextTypes: ["OFFSCREEN_DOCUMENT"]})).length)
    await chrome.offscreen.createDocument({url: "offscreen.html", reasons: ["USER_MEDIA"], justification: "Listen to the tab to create live subtitles"});
  const started = await chrome.runtime.sendMessage({offscreen: "start", stream, url: `${await server()}/live?session=${made.data.session}`, token});
  if (!started || started.error) { await request("live-stop", made.data); await chrome.offscreen.closeDocument().catch(() => {}); return {ok: false, error: started ? started.error : t("liveFailed")}; }
  await chrome.storage.session.set({live: {tab, session: made.data.session}});
  await tell(tab, {do: "live", state: "start"});
  return {ok: true};
}

async function liveStop() {
  const {live} = await chrome.storage.session.get("live");
  if (!live) return {ok: true};
  await chrome.storage.session.remove("live");
  await chrome.offscreen.closeDocument().catch(() => {});
  await request("live-stop", {session: live.session});
  chrome.tabs.sendMessage(live.tab, {do: "live", state: "stop"}).catch(() => {});
  return {ok: true};
}

chrome.tabs.onRemoved.addListener(async id => { const {live} = await chrome.storage.session.get("live"); if (live && live.tab === id) liveStop(); });

chrome.runtime.onMessage.addListener((m, from, reply) => {
  if (m.api) { request(m.api, m.body).then(reply); return true; }
  if (m.ensure) { ensure(m.ensure).then(reply); return true; }
  if (m.liveStart) { liveStart(m.liveStart).then(reply, e => reply({ok: false, error: String(e.message || e)})); return true; }
  if (m.liveStop) { liveStop().then(reply); return true; }
  if (m.liveRows) {
    chrome.storage.session.get("live").then(({live}) => {
      if (!live) return;
      chrome.tabs.sendMessage(live.tab, {do: "live", ...m.liveRows}).catch(() => {});
      if (m.liveRows.closed) liveStop();
    });
  }
  if (m.open) server().then(base => chrome.tabs.create({url: base + m.open}));
});

chrome.commands.onCommand.addListener(async (name, tab) => { if (tab) tell(tab.id, {do: name}); });

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({id: "here", title: t("menuHere"), contexts: ["video", "page"]});
    chrome.contextMenus.create({id: "link", title: t("menuLink"), contexts: ["link"]});
  });
});
chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  if (info.menuItemId === "here") return tell(tab.id, {do: "create"});
  const made = await request("create", {url: info.linkUrl, ...requestOf(await loadOptions())});
  badge(made.ok ? "+1" : "!", made.ok ? "#1a8f4a" : "#c0392b");
  if (!made.ok) tell(tab.id, {do: "say", text: made.error});
});
