"""Các thiết lập trong .env mà trang Cài đặt cho sửa. AI_COMMAND và *_BIN chạy chương trình nên chỉ sửa trong file."""

import os

from . import config, llm
from .i18n import tr

KEY, NUMBER, SWITCH, TEXT = "key", "number", "switch", "text"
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
        ("WHISPER_MODEL", "Model nghe", TEXT, "large-v3-turbo", "small: nhanh, kém hơn. large-v3: chậm, kỹ hơn. Đổi model thì video chạy lại sẽ nghe lại từ đầu và mất các dòng đã sửa."),
        ("WHISPER_MODEL_VI", "Model riêng cho tiếng Việt", TEXT, "", "Ví dụ kiendt/PhoWhisper-large-ct2 (tải khoảng 3 GB), dùng khi chọn tiếng gốc là vi"),
        ("WHISPER_DEVICE", "Chạy trên", ("auto", "cpu", "cuda"), "auto", ""),
        ("WHISPER_COMPUTE", "Kiểu tính", ("int8", "int8_float16", "float16", "float32"), "int8", ""),
        ("WHISPER_PROMPT", "Gợi ý tên riêng", TEXT, "", "Ví dụ: Lan, Tanaka, SubBridge"),
        ("LIVE_MODEL", "Model cho phụ đề trực tiếp", TEXT, "small", "Dùng khi tiện ích trình duyệt nghe tab đang phát. base nhanh hơn nhưng kém hơn"),
        ("RESCUE", "Tìm lời bị nhạc, tiếng động che", SWITCH, "1", "Tắt thì nghe nhanh hơn"),
        ("PUNCTUATE", "AI thêm dấu câu và chọn chỗ ngắt", SWITCH, "1", "Có gửi lời thoại tới nguồn AI"),
    ]),
    ("Người nói", [
        ("SPEAKER_THRESHOLD", "Ngưỡng gom giọng", NUMBER, "0.7", "Từ 0,1 đến 1,5. Cao hơn thì ra ít người hơn"),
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
        {"key": key, "label": tr(label), "kind": kind if isinstance(kind, str) else "choice", "choices": kind if isinstance(kind, tuple) else [],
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
