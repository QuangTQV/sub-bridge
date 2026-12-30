// Sóng âm dưới video: kéo mép khối để chỉnh giờ, kéo giữa khối để dời, bấm chỗ trống để tua, lăn chuột để thu phóng.
const wave = $("wave");
if (wave && video) {
  const PEAKS = 50, EDGE = 7, LEAST = 0.1;
  let peaks = null, from = 0, span = 12, held = null, last = "";
  fetch(url("peaks")).then(r => r.ok ? r.arrayBuffer() : null).then(b => { if (b) peaks = new Uint8Array(b); });
  const length = () => Math.max(video.duration || 0, rows.length ? rows[rows.length - 1].end : 0, 1);
  const x2t = x => from + x / wave.clientWidth * span, t2x = t => (t - from) / span * wave.clientWidth;
  const keep = () => { span = Math.max(3, Math.min(120, span, length())); from = Math.max(0, Math.min(from, length() - span)); };
  const near = () => rows.map((r, i) => [r, i]).filter(([r]) => r.end > from && r.start < from + span);

  function paint() {
    const w = wave.clientWidth, h = wave.clientHeight, scale = devicePixelRatio || 1;
    if (!w) return;
    // Đang phát thì cuộn theo; đang kéo thì đứng yên cho dễ canh.
    if (!held && !video.paused && (video.currentTime > from + span * .85 || video.currentTime < from)) from = video.currentTime - span * .15;
    keep();
    const state = [w, h, from, span, video.currentTime, cur, peaks && peaks.length, held && [held.start, held.end]].join() + "|" + near().map(([r]) => [r.start, r.end, out(r)].join()).join();
    if (state === last) return;
    last = state;
    if (wave.width !== w * scale) { wave.width = w * scale; wave.height = h * scale; }
    const g = wave.getContext("2d"); g.setTransform(scale, 0, 0, scale, 0, 0); g.clearRect(0, 0, w, h);
    g.font = "12px 'Segoe UI', sans-serif"; g.textBaseline = "top";
    for (const [r, i] of near()) {
      const own = held && held.i === i ? held : r, a = t2x(own.start), b = t2x(own.end);
      g.fillStyle = i === cur ? "#3056d344" : "#3056d31c"; g.fillRect(a, 0, b - a, h);
      g.fillStyle = i === cur ? "#3056d3" : "#8fa3e6"; g.fillRect(a, 0, 2, h); g.fillRect(b - 2, 0, 2, h);
    }
    g.fillStyle = "#5b6783";
    if (peaks) for (let x = 0; x < w; x++) {
      let top = 0; const a = Math.floor(x2t(x) * PEAKS), b = Math.max(a + 1, Math.floor(x2t(x + 1) * PEAKS));
      for (let k = a; k < b; k++) top = Math.max(top, peaks[k] || 0);
      const tall = Math.max(1, top / 255 * (h - 22)); g.fillRect(x, 18 + (h - 20 - tall) / 2, 1, tall);
    }
    for (const [r, i] of near()) {
      const own = held && held.i === i ? held : r, a = t2x(own.start), b = t2x(own.end);
      g.save(); g.beginPath(); g.rect(a + 4, 0, Math.max(0, b - a - 8), 17); g.clip(); g.fillStyle = "#1c2130"; g.fillText(out(r) || "…", Math.max(a + 5, 4), 2); g.restore();
    }
    g.fillStyle = "#d92d20"; g.fillRect(t2x(video.currentTime) - 1, 0, 2, h);
  }
  (function loop() { paint(); requestAnimationFrame(loop); })();

  function under(x) { // khối và phần nào của khối nằm dưới con trỏ; ưu tiên dòng đang chọn khi hai mép sát nhau
    const list = near().sort((a, b) => (b[1] === cur) - (a[1] === cur));
    for (const [r, i] of list) for (const part of ["start", "end"]) if (Math.abs(t2x(r[part]) - x) <= EDGE) return {i, part};
    const inside = list.find(([r]) => x > t2x(r.start) && x < t2x(r.end));
    return inside ? {i: inside[1], part: "all"} : null;
  }
  const at = e => e.clientX - wave.getBoundingClientRect().left;
  wave.onpointerdown = e => {
    if (e.button) return;
    const x = at(e), hit = under(x);
    if (hit) { const r = rows[hit.i]; held = {...hit, row: r, start: r.start, end: r.end, x, moved: false}; if (hit.i !== cur) { caret = null; select(hit.i); box.children[cur].scrollIntoView({block: "nearest"}); } }
    else video.currentTime = Math.max(0, x2t(x));
    wave.setPointerCapture(e.pointerId);
  };
  wave.onpointermove = e => {
    const x = at(e);
    if (!held) { const hit = under(x); wave.style.cursor = !hit ? "pointer" : hit.part === "all" ? "grab" : "ew-resize"; return; }
    if (Math.abs(x - held.x) > 3) held.moved = true;
    if (!held.moved) return;
    const {i, row, part} = held, by = (x - held.x) / wave.clientWidth * span;
    const low = i ? Math.min(rows[i - 1].end, row.start) : 0, high = i + 1 < rows.length ? Math.max(rows[i + 1].start, row.end) : Infinity; // không đè lên dòng bên cạnh
    if (part === "start") held.start = round(Math.min(row.end - LEAST, Math.max(low, row.start + by)));
    else if (part === "end") held.end = round(Math.max(row.start + LEAST, Math.min(high, row.end + by)));
    else { const move = Math.max(low - row.start, Math.min(high - row.end, by)); held.start = round(row.start + move); held.end = round(row.end + move); }
  };
  wave.onpointerup = e => {
    if (!held) return;
    const h = held; held = null;
    if (!h.moved) { video.currentTime = Math.max(0, x2t(at(e))); return; }
    if (rows[h.i] === h.row && (h.start !== h.row.start || h.end !== h.row.end)) retime(h.i, {start: h.start, end: h.end});
  };
  wave.onpointercancel = () => { held = null; };
  wave.addEventListener("wheel", e => {
    e.preventDefault();
    if (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) { from += (e.deltaX || e.deltaY) / wave.clientWidth * span; keep(); return; }
    const t = x2t(at(e)); span *= e.deltaY > 0 ? 1.2 : 1 / 1.2; keep(); from = t - at(e) / wave.clientWidth * span; keep();
  }, {passive: false});
  wave.onkeydown = e => { // chỉnh dòng đang chọn bằng bàn phím: mũi tên dời đầu câu, thêm Shift dời cuối câu
    const by = {ArrowLeft: -0.05, ArrowRight: 0.05}[e.key];
    if (!by) return;
    e.preventDefault(); const k = e.shiftKey ? "end" : "start"; retime(cur, {[k]: round(Math.max(0, rows[cur][k] + by))});
  };
  video.addEventListener("seeked", () => { if (video.currentTime < from || video.currentTime > from + span) from = video.currentTime - span / 3; });
}
