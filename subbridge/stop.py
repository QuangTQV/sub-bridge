"""Dừng việc đang chạy nền theo yêu cầu. Kết quả từng bước đã lưu nên chạy lại sẽ làm tiếp."""

import os
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor

_asked, _worker = threading.Event(), None
_helpers: dict[int, bool] = {}  # các luồng đang làm giúp: luồng -> có dừng theo luồng chính không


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


def helping() -> bool:
    """Đang ở trong luồng phụ của each()."""
    return threading.get_ident() in _helpers


def check() -> None:
    if _asked.is_set() and (threading.get_ident() == _worker or _helpers.get(threading.get_ident())):
        raise Stopped


def each(work, items: list, workers: int) -> list:
    """[work(item)] theo thứ tự, làm nhiều việc cùng lúc. Việc nào lỗi thì làm lại riêng ở cuối, vì lỗi có thể chỉ do gọi dồn dập."""
    if workers < 2 or len(items) < 2:
        return [work(item) for item in items]
    mine = working()

    def help_with(item):
        _helpers[threading.get_ident()] = mine
        try:
            check()
            return work(item), None
        except Exception as error:
            return None, error
        finally:
            _helpers.pop(threading.get_ident(), None)

    with ThreadPoolExecutor(workers) as pool:
        jobs = [pool.submit(help_with, item) for item in items]
        try:
            done = [job.result() for job in jobs]
        except BaseException:
            pool.shutdown(wait=False, cancel_futures=True)
            raise
    return [work(item) if error else result for item, (result, error) in zip(items, done)]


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
