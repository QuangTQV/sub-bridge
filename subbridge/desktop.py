"""Mở SubBridge bằng biểu tượng thay vì gõ lệnh, và tự chạy cùng Windows. Chỉ tạo lối tắt khi người dùng bấm."""

import os
import subprocess
import sys
from pathlib import Path

from . import config

ICON = Path(__file__).with_name("static") / "icon.ico"
NAME = "SubBridge.lnk"
EMPTY = bytes.fromhex("4c0000000114020000000000c00000000000004680000000") + bytes(36) + b"\x01" + bytes(15)  # phần đầu 76 byte của file .lnk


def supported() -> bool:
    return os.name == "nt"


def _folder(kind: str) -> Path:
    done = _powershell("[Environment]::GetFolderPath($env:SB_KIND)", SB_KIND=kind)
    if not done:
        raise RuntimeError("Không tìm thấy thư mục của Windows để đặt biểu tượng")
    return Path(done)


def _powershell(script: str, **values) -> str:
    # Giá trị đi qua biến môi trường nên đường dẫn có dấu nháy hay ký tự lạ cũng không thành lệnh.
    done = subprocess.run(["powershell", "-NoProfile", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8;" + script],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
                          env={**os.environ, **values}, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if done.returncode:
        raise RuntimeError("Không tạo được biểu tượng: " + done.stderr.strip()[-300:])
    return done.stdout.strip()


def create(folder: Path, open_page: bool) -> Path:
    quiet = Path(sys.executable).with_name("pythonw.exe")
    path = folder / NAME
    # WScript.Shell không ghi được đường dẫn có chữ tiếng Việt, nên đặt sẵn một lối tắt rỗng rồi điền bằng Shell.Application.
    path.write_bytes(EMPTY)
    try:
        _powershell("$ErrorActionPreference='Stop';$l=(New-Object -ComObject Shell.Application).NameSpace($env:SB_FOLDER).ParseName($env:SB_NAME).GetLink;"
                    "$l.Path=$env:SB_EXE;$l.Arguments=$env:SB_ARGS;$l.WorkingDirectory=$env:SB_ROOT;$l.SetIconLocation($env:SB_ICON,0);$l.Save()",
                    SB_FOLDER=str(folder), SB_NAME=NAME, SB_EXE=str(quiet if quiet.exists() else sys.executable), SB_ROOT=str(config.ROOT),
                    SB_ICON=str(ICON), SB_ARGS="-m subbridge web" + (" --open" if open_page else ""))
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return path


def on_desktop() -> Path:
    return create(_folder("DesktopDirectory"), True)


def _startup() -> Path:
    return Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Startup"


def starts_with_windows() -> bool:
    return supported() and (_startup() / NAME).exists()


def start_with_windows(on: bool) -> None:
    if on:
        create(_startup(), False)
    else:
        (_startup() / NAME).unlink(missing_ok=True)
