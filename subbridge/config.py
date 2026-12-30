import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV = ROOT / ".env"


def load_env() -> None:
    if ENV.exists():
        for line in ENV.read_text(encoding="utf-8-sig").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())


def get(name: str, default: str = "") -> str:
    return os.environ.get(name) or default


def save(values: dict[str, str]) -> None:
    """Ghi vào .env và dùng ngay. Giữ nguyên ghi chú và những dòng khác."""
    values = {k: " ".join(str(v).split()) for k, v in values.items()}  # xuống dòng sẽ thành thêm biến khác
    lines, left = [], dict(values)
    for line in ENV.read_text(encoding="utf-8-sig").splitlines() if ENV.exists() else []:
        key = line.split("=", 1)[0].strip()
        if "=" in line and not line.lstrip().startswith("#") and key in values:
            if key not in left:
                continue  # dòng lặp lại
            line = f"{key}={left.pop(key)}"
        lines.append(line)
    lines += [f"{k}={v}" for k, v in left.items() if v]
    partial = ENV.with_name(ENV.name + ".part")
    partial.write_text("\n".join(lines) + "\n", encoding="utf-8")
    partial.replace(ENV)
    os.environ.update(values)


def data_dir() -> Path:
    path = Path(get("DATA_DIR", str(ROOT / "data")))
    path.mkdir(parents=True, exist_ok=True)
    return path
