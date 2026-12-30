"""Dừng việc đang chạy nền theo yêu cầu. Kết quả từng bước đã lưu nên chạy lại sẽ làm tiếp."""

import os
import subprocess
import threading
import time

_asked, _worker = threading.Event(), None


class Stopped(BaseException):
    """Không kế thừa Exception để các chỗ bắt lỗi rồi thử lại không nuốt mất."""


def begin() -> None:
    """Luồng hiện tại là luồng dừng được. Các yêu cầu khác chạy song song (nghe thử, dịch lại một dòng) không bị ảnh hưởng."""
    global _worker
    _asked.clear()
    _worker = threading.get_ident()


def end() -> None:
    global _worker
    _worker = None


def request() -> bool:
    if _worker is None:
        return False
    _asked.set()
    return True


def working() -> bool:
    """Đang ở trong luồng xử lý video, tức là chờ người dùng được."""
    return _worker is not None and threading.get_ident() == _worker


def check() -> None:
    if _asked.is_set() and threading.get_ident() == _worker:
        raise Stopped


def run(args: list, input=None, timeout: float | None = None, check_code: bool = False, **options) -> subprocess.CompletedProcess:
    """Như subprocess.run(capture_output=True) nhưng ngắt được giữa chừng, kể cả chương trình con của nó."""
    options.setdefault("creationflags", getattr(subprocess, "CREATE_NO_WINDOW", 0))
    process = subprocess.Popen(args, stdin=subprocess.PIPE if input is not None else subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, **options)
    limit = time.monotonic() + timeout if timeout else None
    try:
        while True:
            try:
                out, err = process.communicate(input, timeout=0.3)
                break
            except subprocess.TimeoutExpired:
                input = None
                check()
                if limit and time.monotonic() > limit:
                    raise subprocess.TimeoutExpired(args, timeout) from None
    except BaseException:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        process.kill()
        process.communicate()
        raise
    if check_code and process.returncode:
        raise subprocess.CalledProcessError(process.returncode, args, out, err)
    return subprocess.CompletedProcess(args, process.returncode, out, err)
