"""Phân biệt người nói bằng sherpa-onnx (chạy trên máy, không cần tài khoản hay PyTorch)."""

import logging
import tarfile
from pathlib import Path

import httpx

from . import config, nemotron
from .segment import sentence_end

log = logging.getLogger("subbridge.speakers")
RELEASES = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
SEGMENTATION = "sherpa-onnx-pyannote-segmentation-3-0"
EMBEDDING = "nemo_en_titanet_small.onnx"
NEMOTRON = "sherpa-onnx-nemotron-3-diarization-int8-2026-12-21"
SLIVER = 0.8  # mẩu đổi người ngắn hơn mức này giữa câu coi là nhận sai
BREATH = 0.3  # nghỉ dài hơn thì coi là có thể đổi lượt
NEAR = 0.5  # từ rơi vào khoảng hở thì gán cho đoạn nói gần nhất trong tầm này (giây)


def _download(url: str, path: Path) -> None:
    partial = path.with_name(path.name + ".part")
    with httpx.stream("GET", url, follow_redirects=True, timeout=300) as response:
        response.raise_for_status()
        with partial.open("wb") as handle:
            for chunk in response.iter_bytes(1 << 20):
                handle.write(chunk)
    partial.replace(path)


def models() -> tuple[Path, Path]:
    folder = config.data_dir() / "models" / "speakers"
    folder.mkdir(parents=True, exist_ok=True)
    segmentation, embedding = folder / SEGMENTATION / "model.onnx", folder / config.get("SPEAKER_MODEL", EMBEDDING)
    if not segmentation.exists():
        log.info("Đang tải model tách lượt nói (7 MB)")
        archive = folder / "segmentation.tar.bz2"
        _download(f"{RELEASES}/speaker-segmentation-models/{SEGMENTATION}.tar.bz2", archive)
        with tarfile.open(archive) as bundle:
            bundle.extractall(folder, filter="data")
        archive.unlink()
    if not embedding.exists():
        log.info("Đang tải model nhận giọng (40 MB)")
        _download(f"{RELEASES}/speaker-recongition-models/{embedding.name}", embedding)
    return segmentation, embedding


def engine(count: int = -1) -> str:
    """nemotron: đúng nhất, tối đa 8 người. titanet: không giới hạn số người."""
    return "titanet" if count > nemotron.SPEAKERS or config.get("SPEAKER_ENGINE", "nemotron") == "titanet" else "nemotron"


def _nemotron() -> Path:
    folder = config.data_dir() / "models" / "speakers"
    path = folder / NEMOTRON / "nemotron-3-diarization.int8.onnx"
    if not path.exists():
        log.info("Đang tải model phân biệt người nói (68 MB, chỉ lần đầu)")
        folder.mkdir(parents=True, exist_ok=True)
        archive = folder / "nemotron.tar.bz2"
        _download(f"{RELEASES}/speaker-segmentation-models/{NEMOTRON}.tar.bz2", archive)
        with tarfile.open(archive) as bundle:
            bundle.extractall(folder, filter="data")
        archive.unlink()
    return path


def turns(audio, count: int = -1) -> list[tuple[float, float, int]]:
    """audio: mảng float32 16 kHz. count = -1 để tự đoán số người. Trả [(bắt đầu, kết thúc, người)]."""
    if engine(count) == "nemotron":
        return nemotron.turns(audio, _nemotron(), count)
    import sherpa_onnx

    segmentation, embedding = models()
    settings = sherpa_onnx.OfflineSpeakerDiarizationConfig(
        segmentation=sherpa_onnx.OfflineSpeakerSegmentationModelConfig(
            pyannote=sherpa_onnx.OfflineSpeakerSegmentationPyannoteModelConfig(model=str(segmentation)), num_threads=4),
        embedding=sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(embedding), num_threads=4),
        clustering=sherpa_onnx.FastClusteringConfig(num_clusters=count,
                                                    threshold=float(config.get("SPEAKER_THRESHOLD", "0.7"))),
        min_duration_on=0.3, min_duration_off=0.5)
    if not settings.validate():
        raise RuntimeError("Model phân biệt người nói bị thiếu hoặc hỏng, xóa data/models/speakers rồi chạy lại")
    result = sherpa_onnx.OfflineSpeakerDiarization(settings).process(audio).sort_by_start_time()
    return [(r.start, r.end, r.speaker) for r in result]


def _smooth(words: list, labels: list, first: int, last: int) -> None:
    spent: dict = {}
    for k in range(first, last):
        if labels[k] is not None:
            spent[labels[k]] = spent.get(labels[k], 0) + words[k][2] - words[k][1] + 0.01
    if not spent:
        return
    main = max(spent, key=spent.get)
    start = first
    for i in range(first + 1, last + 1):
        if i == last or labels[i] != labels[start]:
            if words[i - 1][2] - words[start][1] < SLIVER:
                labels[start:i] = [main] * (i - start)
            start = i


def assign(words: list, spoken: list[tuple[float, float, int]]) -> list:
    """Thêm người nói vào mỗi từ: [chữ, bắt đầu, kết thúc, 'S1' hoặc None, ...]. Đánh số theo thứ tự xuất hiện."""
    labels: list = []
    for _, start, end in (w[:3] for w in words):
        overlap: dict[int, float] = {}
        for a, b, who in spoken:
            shared = min(end, b) - max(start, a)
            if shared > 0:
                overlap[who] = overlap.get(who, 0) + shared
        if overlap:
            labels.append(max(overlap, key=overlap.get))
            continue
        near = min(spoken, key=lambda t: max(0, start - t[1], t[0] - end), default=None)
        labels.append(near[2] if near and max(0, start - near[1], near[0] - end) <= NEAR else None)
    # Mép đoạn của model hay lệch vài từ: mẩu rất ngắn nằm giữa một câu liền mạch thì theo người nói chính
    # của câu. Mẩu dài giữ nguyên, vì khi phụ đề thiếu dấu câu một "câu" có thể chứa nhiều lượt nói.
    first = 0
    for i in range(1, len(words) + 1):
        if i < len(words) and not sentence_end(words[i - 1][0]) and words[i][1] - words[i - 1][2] <= BREATH:
            continue
        _smooth(words, labels, first, i)
        first = i
    names: dict = {}
    for who in labels:
        if who is not None and who not in names:
            names[who] = f"S{len(names) + 1}"
    return [[*w[:3], names.get(who), *w[4:]] for w, who in zip(words, labels)]
