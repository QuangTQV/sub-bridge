"""Chạy model phân biệt người nói Nemotron-3 (NVIDIA) bằng onnxruntime, tối đa 8 người.

Phần nhớ giọng viết lại bằng numpy theo sherpa-onnx (nemotron-diarization.cc, Xiaomi Corporation, Apache-2.0)."""

from pathlib import Path

from . import stop

RATE, HOP, FFT = 16000, 160, 512
SPEAKERS, HIDDEN, FACTOR = 8, 512, 8
CHUNK, LOOKAHEAD, FIFO, UPDATE, CACHE = 340, 40, 40, 300, 264  # tính bằng khung 80 ms, theo cấu hình nghe cả bản ghi
BUDGET = CACHE // SPEAKERS - 1
MIN_ON, MIN_OFF = 0.3, 0.5


class _Memory:
    """Các khung tiêu biểu của từng giọng, đưa kèm vào mỗi lượt để số thứ tự người nói không đổi giữa các đoạn."""

    def __init__(self):
        import numpy as np

        self.context = np.zeros((0, HIDDEN), np.float32)
        self.saved = np.zeros((0, SPEAKERS), np.float32)
        self.cached = 0

    def update(self, embeds, logits, silence) -> None:
        import numpy as np

        end = len(self.context) + CHUNK
        fifo = end - self.cached
        if fifo <= FIFO:
            self.context = embeds[:end].copy()
            return
        candidates = self.cached + min(fifo, max(UPDATE, fifo - FIFO))
        if candidates <= CACHE:
            self.context, self.cached = embeds[:end].copy(), candidates
            return
        fresh = 1 / (1 + np.exp(-logits[len(self.saved) * FACTOR:candidates * FACTOR]))
        probs = np.concatenate([self.saved, fresh.reshape(-1, FACTOR, SPEAKERS).mean(axis=1)])
        chosen = select(probs)
        self.saved = np.concatenate([probs, np.zeros((1, SPEAKERS), np.float32)])[chosen]
        self.context = np.concatenate([np.concatenate([embeds[:candidates], silence[None]])[chosen], embeds[candidates:end]])
        self.cached = CACHE


def select(probs):
    """Chọn CACHE khung đáng nhớ nhất, chia đều cho các giọng. Chỉ số len(probs) nghĩa là khung im lặng."""
    import numpy as np

    count = len(probs)
    others = np.log(np.maximum(0.25, 1 - probs))
    with np.errstate(divide="ignore"):
        scores = np.where(probs > 0.5, np.log(probs) - others + others.sum(axis=1, keepdims=True) + np.log(2), -np.inf).T
    for row in scores:
        if (row > 0).sum() >= BUDGET // 2:
            row[row <= 0] = -np.inf
            row[CACHE:] += 0.05
        else:
            row[CACHE:] += 0.05
        best = np.argsort(-row, kind="stable")[:BUDGET * 3 // 2]
        row[best] += np.log(2)
        row[best[:BUDGET * 3 // 4]] += 2 * np.log(2)
    flat = np.concatenate([scores, np.full((SPEAKERS, 1), np.inf)], axis=1).reshape(-1)
    order = np.argsort(-flat, kind="stable")[:CACHE]
    order = np.sort(order[flat[order] > -np.inf])
    return np.concatenate([order % (count + 1), np.full(CACHE - len(order), count)]).astype(int)


def activity(audio, model: Path, threads: int = 4):
    """Mảng [khung 10 ms, 8 giọng] xác suất đang nói."""
    import numpy as np
    import onnxruntime

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = threads
    session = onnxruntime.InferenceSession(str(model), options, providers=["CPUExecutionProvider"])
    audio = np.asarray(audio, np.float32)
    total = len(audio) // HOP
    ready = audio.copy()
    ready[1:] -= np.float32(0.97) * audio[:-1]
    ready = np.concatenate([np.zeros(FFT // 2, np.float32), ready, np.zeros(FFT, np.float32)])
    memory, out = _Memory(), []
    for first in range(0, total, CHUNK * FACTOR):
        stop.check()
        valid = min((CHUNK + LOOKAHEAD) * FACTOR, total - first)
        frames = min((CHUNK + LOOKAHEAD) * FACTOR, valid + 1)
        window = ready[first * HOP:first * HOP + (frames - 1) * HOP + FFT]
        window = np.pad(window, (0, (frames - 1) * HOP + FFT - len(window)))
        size = len(memory.context)
        logits, embeds, silence = session.run(["logits", "embeds", "silence"], {
            "frontend/preemphasized": window[None], "chunk_mel_length": np.array(valid, np.int64),
            "context_embeds": memory.context[None], "context_length": np.array(size, np.int64)})
        commit = min(CHUNK * FACTOR, valid)
        out.append(1 / (1 + np.exp(-logits[0, size * FACTOR:size * FACTOR + commit])))
        if valid > commit:
            memory.update(embeds[0], logits[0], silence)
    return np.concatenate(out) if out else np.zeros((0, SPEAKERS), np.float32)


def turns(audio, model: Path, count: int = -1) -> list[tuple[float, float, int]]:
    """[(bắt đầu, kết thúc, người)], có thể chồng nhau khi nói chen. count > 0: chỉ giữ chừng ấy giọng nói nhiều nhất."""
    import numpy as np

    speech = activity(audio, model)
    if count > 0:
        keep = np.argsort(-(speech > 0.5).sum(axis=0), kind="stable")[:count]
        speech[:, [k for k in range(SPEAKERS) if k not in keep]] = 0
    out = []
    for who in range(SPEAKERS):
        edges = np.flatnonzero(np.diff(np.concatenate([[0], speech[:, who] > 0.5, [0]]).astype(int)))
        spans: list[list[float]] = []
        for a, b in edges.reshape(-1, 2) / 100:
            if spans and a - spans[-1][1] < MIN_OFF:
                spans[-1][1] = b
            else:
                spans.append([a, b])
        out += [(float(a), float(b), who) for a, b in spans if b - a >= MIN_ON]
    return sorted(out)
