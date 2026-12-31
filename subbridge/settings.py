"""Các thiết lập trong .env mà trang Cài đặt cho sửa. AI_COMMAND và *_BIN chạy chương trình nên chỉ sửa trong file."""

import os

from . import config, llm
from .i18n import tr

KEY, NUMBER, SWITCH, TEXT = "key", "number", "switch", "text"
# Danh sách model có sẵn, vẫn nhập được tên khác: [(giá trị, tên, mạnh và yếu)]. Số đo là trên máy 4 nhân, xem README.
HEARING = [
    ("large-v3-turbo", "Whisper large-v3-turbo (nên dùng)", "Cân bằng nhất: gần 100 thứ tiếng, nghe được cả phim ồn. Nhanh hơn khoảng 2 lần nếu bật chip đồ họa Intel."),
    ("parakeet-v3", "Parakeet v3 (nhanh nhất)", "Nhanh gấp 4-5 lần, đúng ngang Whisper khi tiếng rõ, kém hơn khi nhạc to hoặc ồn. Chỉ 25 thứ tiếng châu Âu, không có tiếng Việt, và phải ghi tiếng gốc khi tạo; nếu không sẽ dùng Whisper."),
    ("large-v3", "Whisper large-v3 (kỹ nhất)", "Bản đầy đủ, chậm hơn nhiều. Có thể giúp với tiếng ít phổ biến."),
    ("small", "Whisper small (nhẹ)", "Cho máy yếu, ít RAM. Sai nhiều hơn rõ rệt."),
]
VIETNAMESE = [
    ("", "Dùng model nghe chung", ""),
    ("kiendt/PhoWhisper-large-ct2", "PhoWhisper large (đúng nhất cho tiếng Việt)", "Sai 7,9% chữ so với 10,6% của Whisper turbo trong mẫu thử, nhưng chậm gấp đôi và tải khoảng 3 GB. Dùng khi ghi tiếng gốc là vi."),
]
LIVE = [
    ("small", "Whisper small (nên dùng)", "Đủ nhanh để theo kịp video trên máy thường."),
    ("base", "Whisper base (nhanh hơn)", "Cho máy yếu, nghe kém hơn."),
    ("large-v3-turbo", "Whisper large-v3-turbo (đúng hơn)", "Cần máy mạnh, nếu không phụ đề sẽ trễ dần."),
]
SPEAKERS = [
    ("nemotron", "Nemotron-3 (nên dùng)", "Đúng và nhanh nhất: phim thử ra 6-7 giọng thay vì 22. Tối đa 8 người."),
    ("titanet", "Pyannote + TitaNet (đông người)", "Không giới hạn số người, nhưng hay tách một người thành nhiều giọng khi phim ồn."),
]
SERVICES = "Dịch vụ AI qua API"

# (nhóm, [(biến, nhãn, kiểu hoặc danh sách lựa chọn, mặc định, giải thích)])
GROUPS = [
    ("Nguồn AI", [
        ("LLM_CHAIN", "Thứ tự nguồn", TEXT, "claude_cli,anthropic,local", "Cách nhau bằng dấu phẩy, nguồn đầu lỗi thì sang nguồn sau. Có: " + ", ".join(llm.PROVIDERS)),
        ("LOCAL_BASE_URL", "Model trên máy: địa chỉ", TEXT, "", "Ví dụ http://127.0.0.1:11434/v1 (Ollama)"),
        ("LOCAL_MODEL", "Model trên máy: tên", TEXT, "", ""),
        ("LOCAL_API_KEY", "Model trên máy: khóa", KEY, "", "Thường để trống"),
    ]),
    (SERVICES, [
        ("ANTHROPIC_API_KEY", "Anthropic (Claude): khóa", KEY, "", ""),
        ("ANTHROPIC_MODEL", "Anthropic (Claude): model", TEXT, "claude-opus-5-6", ""),
        *(item for name in llm.SERVICES for item in (
            (f"{name.upper()}_API_KEY", f"{llm.title(name)}: khóa", KEY, "", ""),
            (f"{name.upper()}_MODEL", f"{llm.title(name)}: model", TEXT, "", ""))),
        ("CUSTOM_BASE_URL", "Dịch vụ khác: địa chỉ", TEXT, "", "Dịch vụ bất kỳ có API kiểu OpenAI, ghi phần đứng trước /chat/completions. Tên nguồn: custom"),
        ("CUSTOM_API_KEY", "Dịch vụ khác: khóa", KEY, "", ""),
        ("CUSTOM_MODEL", "Dịch vụ khác: model", TEXT, "", ""),
    ]),
    ("Nghe lời thoại", [
        ("WHISPER_MODEL", "Model nghe", HEARING, "large-v3-turbo", "Đổi model thì video chạy lại sẽ nghe lại từ đầu và mất các dòng đã sửa."),
        ("WHISPER_MODEL_VI", "Model riêng cho tiếng Việt", VIETNAMESE, "", ""),
        ("WHISPER_DEVICE", "Chạy trên", ("auto", "cpu", "cuda"), "auto", ""),
        ("WHISPER_INTEL", "Dùng chip đồ họa Intel để nghe nhanh hơn", SWITCH, "0", "Nhanh hơn khoảng 2 lần, hợp với video tiếng rõ. Phim ồn nên để tắt vì có thể sai nhiều hơn. Chỉ với large-v3-turbo, tải thêm 650 MB ở lần đầu"),
        ("WHISPER_COMPUTE", "Kiểu tính", ("int8", "int8_float16", "float16", "float32"), "int8", ""),
        ("WHISPER_PROMPT", "Gợi ý tên riêng", TEXT, "", "Ví dụ: Lan, Tanaka, SubBridge"),
        ("LIVE_MODEL", "Model cho phụ đề trực tiếp", LIVE, "small", "Dùng khi tiện ích trình duyệt nghe tab đang phát."),
        ("RESCUE", "Tìm lời bị nhạc, tiếng động che", SWITCH, "1", "Tắt thì nghe nhanh hơn"),
        ("SONGS", "Đánh dấu dòng nghe như nhạc, bài hát", SWITCH, "1", "Chỉ tô vàng để bạn xem lại, không tự xóa"),
        ("CROSS_CHECK", "Kiểm chéo bằng model Parakeet", SWITCH, "0", "Đánh dấu dòng mà hai model nghe khác nhau. Chỉ với 25 thứ tiếng châu Âu, tải thêm 460 MB"),
        ("SHOTS", "Khớp phụ đề với chỗ chuyển cảnh", SWITCH, "1", "Để chữ không vương sang cảnh sau"),
        ("PUNCTUATE", "AI thêm dấu câu và chọn chỗ ngắt", SWITCH, "1", "Có gửi lời thoại tới nguồn AI"),
    ]),
    ("Người nói", [
        ("SPEAKER_ENGINE", "Model phân biệt người nói", SPEAKERS, "nemotron", "Đổi model thì video chạy lại sẽ được chia lại từ đầu và mất các dòng đã sửa."),
        ("SPEAKER_THRESHOLD", "Ngưỡng gom giọng", NUMBER, "0.7", "Chỉ cho Pyannote + TitaNet. Từ 0,1 đến 1,5. Cao hơn thì ra ít người hơn"),
    ]),
    ("Lồng tiếng", [
        ("DUB_ENGINE", "Nguồn giọng", ("edge", "openai", "piper"), "edge", "edge: trực tuyến, miễn phí, không chính thức. openai: cần khóa. piper: chạy trên máy"),
        ("DUB_VOICE", "Giọng mặc định", TEXT, "", "Ví dụ vi-VN-NamMinhNeural; với piper là đường dẫn file .onnx"),
        ("OPENAI_TTS_URL", "Máy chủ giọng kiểu OpenAI", TEXT, "https://api.openai.com/v1", ""),
        ("OPENAI_TTS_MODEL", "Model giọng", TEXT, "gpt-4o-mini-tts", ""),
    ]),
    ("Hiển thị", [("FONT", "Font mặc định khi gắn vào video", TEXT, "Segoe UI", "")]),
]
FIELDS = {field[0]: field for _, fields in GROUPS for field in fields}


def current() -> list[dict]:
    """Cho trang web. Khóa chỉ báo có hay chưa, không bao giờ gửi nội dung."""
    return [{"title": tr(title), "folded": title == SERVICES and not any(os.environ.get(f[0]) for f in fields), "fields": [
        {"key": key, "label": tr(label), "kind": kind if isinstance(kind, str) else "pick" if isinstance(kind, list) else "choice",
         "choices": [{"value": value, "name": tr(name), "about": tr(about)} for value, name, about in kind] if isinstance(kind, list) else kind if isinstance(kind, tuple) else [],
         "default": default, "help": tr(note), "set": bool(os.environ.get(key)),
         "value": "" if kind == KEY else os.environ.get(key, "")}
        for key, label, kind, default, note in fields]} for title, fields in GROUPS]


def save(values: dict) -> None:
    """Lưu những ô người dùng đổi. Rỗng nghĩa là quay về mặc định (với khóa là xóa khóa)."""
    clean = {}
    for key, value in values.items():
        if key not in FIELDS:
            raise ValueError(f"Không sửa được {key} ở đây")
        _, label, kind, _, _ = FIELDS[key]
        value = str(value).strip()[:2000]
        if value and isinstance(kind, tuple) and value not in kind:
            raise ValueError(f"{label}: phải là một trong {', '.join(kind)}")
        if value and kind == SWITCH and value not in ("0", "1"):
            raise ValueError(f"{label}: chỉ nhận 0 hoặc 1")
        if value and kind == NUMBER:
            value = value.replace(",", ".")
            try:
                ok = 0.1 <= float(value) <= 1.5
            except ValueError:
                ok = False
            if not ok:
                raise ValueError(f"{label}: phải là số từ 0,1 đến 1,5")
        if value and key == "LLM_CHAIN":
            wrong = [n.strip() for n in value.split(",") if n.strip() and n.strip() not in llm.PROVIDERS]
            if wrong:
                raise ValueError(f"Không có nguồn AI tên {', '.join(wrong)}")
        clean[key] = value
    config.save(clean)
