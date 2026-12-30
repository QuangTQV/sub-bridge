// Gom tiếng thành từng mẩu 0,5 giây rồi chuyển ra ngoài.
class Recorder extends AudioWorkletProcessor {
  constructor() { super(); this.parts = []; this.count = 0; }
  process([input]) {
    if (!input.length) return true;
    const mono = new Float32Array(input[0].length);
    for (const channel of input) for (let i = 0; i < mono.length; i++) mono[i] += channel[i] / input.length;
    this.parts.push(mono); this.count += mono.length;
    if (this.count >= sampleRate / 2) {
      const out = new Int16Array(this.count); let at = 0;
      for (const p of this.parts) for (const v of p) out[at++] = Math.max(-1, Math.min(1, v)) * 32767;
      this.port.postMessage(out.buffer, [out.buffer]); this.parts = []; this.count = 0;
    }
    return true;
  }
}
registerProcessor("recorder", Recorder);
