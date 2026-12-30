// Dùng chung cho mọi phần của tiện ích.
const t = (key, ...values) => chrome.i18n.getMessage(key, values.map(String)) || key;
const DEFAULTS = {
  server: "http://127.0.0.1:8766", to: chrome.i18n.getUILanguage().split("-")[0] || "vi", mode: "quick", style: "natural", note: "",
  speakers: false, review: false, music: false, // cách tạo
  shown: true, bilingual: false, speak: false, size: 100, bottom: 8, box: true, // cách hiện
  autoShow: true, autoMake: false,
  learn: false, autoPause: false, // học ngoại ngữ
};
const loadOptions = () => chrome.storage.local.get(DEFAULTS);
const api = (path, body = {}) => chrome.runtime.sendMessage({api: path, body});
const requestOf = o => ({to: o.to, mode: o.mode, style: o.style, note: o.note, speakers: o.speakers, review: o.review, music: o.music});
