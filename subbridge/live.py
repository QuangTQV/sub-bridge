"""Phụ đề trực tiếp: nhận tiếng đang phát từng mẩu, nghe rồi dịch ngay. Trễ vài giây và kém hơn xử lý cả video,
vì chưa biết câu sau nói gì."""

import json
import logging
import threading
import time

from . import config, doubt, llm, translate
from .transcribe import RATE, level

log = logging.getLogger("subbridge.live")
LEAST, MOST = 2.0, 6.0  # giây tiếng mỗi lần nghe
BEHIND = 40.0  # tụt lại quá chừng này giây thì bỏ phần cũ để đuổi kịp
IDLE = 20.0  # không còn tiếng gửi tới thì tự kết thúc
_models: dict = {}


def model():
    from faster_whisper import WhisperModel

    name = config.get("LIVE_MODEL", "small")
    if name not in _models:
        log.info("Đang nạp model %s (lần đầu phải tải về)", name)
        _models.clear()
        _models[name] = WhisperModel(name, device=config.get("WHISPER_DEVICE", "auto"), compute_type=config.get("WHISPER_COMPUTE", "int8"),
                                     download_root=str(config.data_dir() / "models"))
    return _models[name]


def cut(sound, last: bool = False) -> int:
    """Số mẫu đầu nên đem đi nghe ngay; 0 là chờ thêm. Cắt ở chỗ lặng để không đứt giữa từ."""
    import numpy

    block = RATE // 10
    if last:
        return len(sound)
    if len(sound) < LEAST * RATE:
        return 0
    window = sound[:int(MOST * RATE)]
    loud = numpy.abs(window[:len(window) // block * block]).reshape(-1, block).mean(axis=1)
    calm = numpy.convolve(loud, numpy.ones(3) / 3, "same")
    first = int(LEAST * 10) - 5
    quiet = numpy.flatnonzero(calm[first:-1] < 0.3 * max(float(numpy.percentile(loud, 90)), 1e-4))
    if len(quiet):
        return (first + int(quiet[-1]) + 1) * block
    if len(sound) < MOST * RATE:
        return 0
    return (len(calm) - 25 + int(calm[-25:-1].argmin())) * block


class Session:
    """push() nhận PCM 16 bit 16 kHz mono; rows(since) trả các dòng mới hoặc vừa có bản dịch."""

    def __init__(self, to: str = "", source: str = "", note: str = "", finished=lambda: None):
        self.to, self.source, self.note, self.finished = to, source, note, finished
        self.pending, self.lines, self.revision, self.at = [], [], 0, 0.0
        self.language, self.error, self.ready, self.closed, self.heard_all = source, "", False, False, False
        self.touched = time.monotonic()
        self.lock = threading.Condition()
        self.threads = [threading.Thread(target=self._guard, args=(work,), daemon=True) for work in (self._hear, self._translate)]
        for thread in self.threads:
            thread.start()

    def push(self, data: bytes) -> None:
        import numpy

        sound = numpy.frombuffer(data[:len(data) // 2 * 2], numpy.int16).astype(numpy.float32) / 32768
        with self.lock:
            self.touched = time.monotonic()
            if len(sound) and not self.closed:
                self.pending.append(sound)
            self.lock.notify_all()

    def rows(self, since: int) -> dict:
        with self.lock:
            return {"revision": self.revision, "ready": self.ready, "error": self.error, "closed": self.closed,
                    "rows": [dict(r) for r in self.lines[-40:] if r["revision"] > since]}

    def close(self) -> None:
        with self.lock:
            self.closed = True
            self.lock.notify_all()

    def _guard(self, work) -> None:
        try:
            work()
        except Exception as error:  # báo ra màn hình thay vì chết lặng trong luồng nền
            log.exception("Phụ đề trực tiếp lỗi")
            self.error = self.error or str(error) or type(error).__name__
        with self.lock:
            self.closed = True
            if work == self._hear:
                self.heard_all = True
            self.lock.notify_all()
        if work == self._hear:
            self.finished()

    def _take(self):
        """(tiếng cần nghe, giây bắt đầu) hoặc None khi hết."""
        import numpy

        with self.lock:
            while True:
                if time.monotonic() - self.touched > IDLE:
                    self.closed = True
                if self.pending:
                    sound = numpy.concatenate(self.pending)
                    if len(sound) > BEHIND * RATE and not self.closed:
                        extra = len(sound) - int(MOST * RATE)
                        sound, self.at = sound[extra:], self.at + extra / RATE
                    size = cut(sound, self.closed)
                    self.pending = [sound[size:]] if size < len(sound) else []
                    if size:
                        start, self.at = self.at, self.at + size / RATE
                        return sound[:size], start
                if self.closed:
                    return None
                self.lock.wait(1)

    def _hear(self) -> None:
        import numpy

        ear = model()
        self.ready = True
        while (piece := self._take()) is not None:
            sound, start = piece
            # Người xem vặn nhỏ video thì tiếng thu được cũng nhỏ theo, nên phải kéo lên trước khi nghe.
            if len(sound) < RATE // 2 or float(numpy.abs(sound).max()) < 0.0008:
                continue
            segments, info = ear.transcribe(level(sound), language=self.language or None, vad_filter=True, beam_size=2,
                                            condition_on_previous_text=False, initial_prompt=config.get("WHISPER_PROMPT") or None)
            found = [{"start": round(start + s.start, 2), "end": round(start + s.end, 2), "text": s.text.strip(), "words": []}
                     for s in segments if s.text.strip() and not (s.no_speech_prob > 0.6 and s.avg_logprob < -0.8)]
            odd = doubt.reasons(found)
            found = [f for i, f in enumerate(found) if i not in odd]  # câu hay bịa trên nền nhạc
            if found and not self.language and info.language_probability > 0.8:
                self.language = info.language
            with self.lock:
                for row in found:
                    self.revision += 1
                    same = not self.to or self.to.split("-")[0].lower() == (self.language or info.language)
                    self.lines.append({"id": len(self.lines), "start": row["start"], "end": row["end"], "source": row["text"],
                                       "text": "" if not same else row["text"], "revision": self.revision})
                self.lock.notify_all()

    def _translate(self) -> None:
        while True:
            with self.lock:
                while not (todo := [r for r in self.lines if not r["text"]]):
                    if self.heard_all:
                        return
                    self.lock.wait(1)
                before = [{"source": r["source"], "translation": r["text"]} for r in self.lines[:todo[0]["id"]][-10:]]
                asked = {str(r["id"]): r["source"] for r in todo[-12:]}
                for row in todo[:-12]:
                    row["text"] = row["source"]  # tụt quá xa thì để tiếng gốc
            try:
                done = self._ask(before, asked)
            except (RuntimeError, ValueError) as error:
                done, self.error = {}, str(error)
            else:
                self.error = ""
            with self.lock:
                for key, source in asked.items():
                    row = self.lines[int(key)]
                    row["text"] = str(done.get(key) or "").strip() or source
                    self.revision += 1
                    row["revision"] = self.revision

    def _ask(self, before: list, asked: dict) -> dict:
        system = (f"Bạn dịch phụ đề trực tiếp sang ngôn ngữ: {self.to}. {translate.DATA_RULE}\n"
                  "Lời thoại do máy nghe nên có thể sai chữ hoặc cụt câu: dựa vào các câu trước để đoán ý, xưng hô thống nhất, "
                  "dịch ngắn gọn, tự nhiên như người bản xứ nói.\n"
                  'Chỉ trả về JSON: {"<id>": "bản dịch"} cho mọi id trong "translate".\n'
                  f"Ghi chú của người dùng: {self.note or 'không có'}")
        reply = llm.complete(system, json.dumps({"before": before, "translate": asked}, ensure_ascii=False))
        if reply is None:
            raise RuntimeError("Không gọi được AI nào. Kiểm tra LLM_CHAIN và đăng nhập / khóa API trong .env")
        return translate._json(reply)
