// Nghe tab đang phát và gửi tiếng tới SubBridge trên máy. Tiếng vẫn được phát ra loa.
async function start({stream, url, token}) {
  const media = await navigator.mediaDevices.getUserMedia({audio: {mandatory: {chromeMediaSource: "tab", chromeMediaSourceId: stream}}});
  const loud = new AudioContext(); loud.createMediaStreamSource(media).connect(loud.destination);
  const ears = new AudioContext({sampleRate: 16000});
  await ears.audioWorklet.addModule("recorder.js");
  const node = new AudioWorkletNode(ears, "recorder", {numberOfOutputs: 0});
  ears.createMediaStreamSource(media).connect(node);
  let waiting = [], since = 0, ended = false;
  node.port.onmessage = e => waiting.push(e.data);
  media.getAudioTracks()[0].onended = () => { ended = true; };
  (async () => {
    while (true) {
      const body = new Blob(waiting); waiting = [];
      try {
        const r = await fetch(`${url}&since=${since}`, {method: "POST", headers: {"X-Token": token}, body});
        if (!r.ok) throw new Error(decodeURIComponent(await r.text()));
        const found = await r.json(); since = found.revision;
        chrome.runtime.sendMessage({liveRows: {rows: found.rows, ready: found.ready, error: found.error, closed: found.closed || ended}});
        if (found.closed || ended) return;
      } catch (e) { chrome.runtime.sendMessage({liveRows: {rows: [], error: String(e.message || e), closed: true}}); return; }
      await new Promise(done => setTimeout(done, 700));
    }
  })();
}
chrome.runtime.onMessage.addListener((m, from, reply) => {
  if (m.offscreen !== "start") return;
  start(m).then(() => reply({ok: true}), e => reply({error: String(e.message || e)}));
  return true;
});
