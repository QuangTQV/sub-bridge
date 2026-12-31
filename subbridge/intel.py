"""Chạy phần mã hóa âm thanh của Whisper trên chip đồ họa Intel (OpenVINO). Phần giải mã vẫn như cũ.
Nhanh hơn 2-3 lần và ngang CPU với tiếng rõ, nhưng phim ồn có vẻ sai nhiều hơn nên mặc định tắt. Máy không hợp thì dùng CPU."""

import json
import logging
import os
import subprocess
import sys
from pathlib import Path

from . import config

log = logging.getLogger("subbridge.intel")
# Chỉ những model đã đo. (kho trên Hugging Face, phiên bản)
ENCODERS = {"large-v3-turbo": ("OpenVINO/whisper-large-v3-turbo-int8-ov", "b568445dd5dc8c695bde596f8acbb4694fd6ba64")}
FILE = "openvino_encoder_model"
FRAMES = 3000  # 30 giây


def _device() -> str:
    """Tên chip Intel, rỗng nếu không có hoặc người dùng đã tắt."""
    if config.get("WHISPER_INTEL", "0") != "1" or config.get("WHISPER_DEVICE", "auto") == "cuda":
        return ""
    try:
        import ctranslate2
        import openvino

        if ctranslate2.get_cuda_device_count():
            return ""
        core = openvino.Core()
        return next((name for d in core.available_devices if d.startswith("GPU")
                     and "Intel" in (name := str(core.get_property(d, "FULL_DEVICE_NAME")))), "")
    except Exception as error:  # thiếu thư viện hay trình điều khiển đều chỉ có nghĩa là không dùng được
        log.debug("Không dùng được chip Intel: %s", error)
        return ""


def _trial(xml: Path, device: str) -> bool:
    """Chạy thử một lần trong tiến trình riêng: trình điều khiển cũ có thể làm sập cả chương trình hoặc tính sai."""
    import openvino

    memo, key = xml.with_name("trial.json"), f"{device} {openvino.__version__}"
    try:
        known = json.loads(memo.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        known = {}
    if key not in known:
        log.info("Đang thử chip đồ họa Intel (chỉ lần đầu)")
        try:
            done = subprocess.run([sys.executable, "-m", "subbridge.intel", str(xml)], capture_output=True, timeout=300,
                                  cwd=Path(__file__).parent.parent, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            known[key] = done.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            known[key] = False
        memo.write_text(json.dumps(known), encoding="utf-8")
    return known[key]


def _compile(xml: Path, device: str):
    import numpy as np
    import openvino

    litter = Path("kernel.errors.txt")  # trình điều khiển cũ ghi nhật ký vào thư mục đang đứng
    ours = not litter.exists()
    try:
        ready = openvino.Core().compile_model(str(xml), device, {"CACHE_DIR": str(xml.parent / "cache")}).create_infer_request()
        ready.infer({0: np.zeros((1, 128, FRAMES), np.float32)})
        return ready
    finally:
        if ours:
            litter.unlink(missing_ok=True)


def encoder(model: str):
    """Bộ mã hóa đã sẵn sàng trên chip Intel, None nếu dùng CPU."""
    if model not in ENCODERS or not (device := _device()):
        return None
    try:
        from huggingface_hub import hf_hub_download

        repo, revision = ENCODERS[model]
        folder = config.data_dir() / "models" / "intel" / model
        if not (folder / f"{FILE}.bin").exists():
            log.info("Đang tải bản cho chip Intel (650 MB, chỉ lần đầu)")
        for name in (f"{FILE}.xml", f"{FILE}.bin"):
            hf_hub_download(repo, name, revision=revision, local_dir=folder)
        xml = folder / f"{FILE}.xml"
        if not _trial(xml, device):
            log.info("Chip Intel trên máy này không hợp, dùng CPU")
            return None
        return _compile(xml, "GPU")
    except Exception as error:  # không tải được, thiếu bộ nhớ...: nghe bằng CPU vẫn ra kết quả
        log.warning("Không dùng được chip Intel, chuyển sang CPU: %s", str(error)[:200])
        return None


def whisper(name: str, **options):
    """WhisperModel như thường, chỉ khác là mã hóa bằng chip Intel khi được."""
    from faster_whisper import WhisperModel

    class Model(WhisperModel):
        fast = None

        def encode(self, features):
            if self.fast is None:
                return super().encode(features)
            import ctranslate2
            import numpy as np

            batch = np.asarray(features if features.ndim == 3 else features[None], np.float32)
            batch = np.pad(batch, ((0, 0), (0, 0), (0, max(0, FRAMES - batch.shape[-1]))))
            try:
                out = np.concatenate([np.array(self.fast.infer({0: batch[i:i + 1]})[0], np.float32) for i in range(len(batch))])
            except RuntimeError as error:
                log.warning("Chip Intel dừng giữa chừng, chuyển sang CPU: %s", str(error)[:200])
                self.fast = None
                return super().encode(features)
            return ctranslate2.StorageView.from_array(np.ascontiguousarray(out))

    model = Model(name, **options)
    model.fast = encoder(name)
    return model


def _check(xml: Path) -> int:
    """0 nếu chip Intel tính ra gần như CPU."""
    import numpy as np

    sample = np.random.default_rng(0).normal(0, 0.4, (1, 128, FRAMES)).astype(np.float32)
    ready = [_compile(xml, device) for device in ("CPU", "GPU")]  # giữ lại: kết quả nằm trong bộ nhớ của chúng
    a, b = (np.array(r.infer({0: sample})[0], np.float64).ravel() for r in ready)
    alike = float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b)))
    print(alike)
    return 0 if alike > 0.9 else 1  # tiếng ồn ngẫu nhiên lệch nhiều hơn lời thật; tính sai hẳn thì gần 0


if __name__ == "__main__":
    code = _check(Path(sys.argv[1]))
    sys.stdout.flush()
    os._exit(code)  # trình điều khiển cũ có thể sập lúc dọn dẹp dù đã tính đúng
