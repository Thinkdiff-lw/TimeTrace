"""Process exclusivity, bounded logs, and recorder supervision."""
import ctypes
import ctypes.wintypes as wt
import logging
from logging.handlers import RotatingFileHandler
import os
import time


class AlreadyRunning(RuntimeError):
    pass


class InstanceLock:
    def __init__(self, name):
        self.name = "Local\\TimeTrace-" + name
        self.handle = None

    def __enter__(self):
        api = ctypes.WinDLL("kernel32", use_last_error=True)
        api.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
        api.CreateMutexW.restype = wt.HANDLE
        api.CloseHandle.argtypes = [wt.HANDLE]
        api.CloseHandle.restype = wt.BOOL
        self.api = api
        handle = api.CreateMutexW(None, False, self.name)
        error = ctypes.get_last_error()
        if not handle:
            raise ctypes.WinError(error)
        if error == 183:
            api.CloseHandle(handle)
            raise AlreadyRunning("TimeTrace 已在运行")
        self.handle = handle
        return self

    def __exit__(self, *args):
        if self.handle:
            self.api.CloseHandle(self.handle)
            self.handle = None


def configure_logging(data_dir):
    logger = logging.getLogger("timetrace")
    if not logger.handlers:
        handler = RotatingFileHandler(os.path.join(data_dir, "timetrace.log"),
                                      maxBytes=1_000_000, backupCount=2, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    return logger


def recorder_session(marker, run, stop, status):
    """Keep a crash marker without storing window titles or inferred time."""
    logger = logging.getLogger("timetrace")
    try:
        if marker.exists() and marker.read_bytes() == b"running":
            status["interrupted"] = True
            logger.warning("Previous recording session did not finish cleanly")
        marker.write_bytes(b"running")
    except OSError:
        logger.warning("Unable to save recording session state")
    run()
    if stop.is_set() and status.get("health") == "stopped" and not status.get("write_error"):
        try:
            marker.write_bytes(b"closed")
        except OSError:
            logger.warning("Unable to close recording session marker")


def monitor(stop, status, notify, startup_warning):
    """Run independently of the sampler, including while SQLite is busy."""
    previous = ""
    check_at = 0
    last_check = None
    while not stop.wait(2):
        now = time.monotonic()
        resumed = last_check is not None and now - last_check > 8
        last_check = now
        if status.pop("interrupted", False):
            notify("上次记录未正常结束，已重新启动记录器。请核对时间线末段。")
        if now >= check_at:
            warning = startup_warning()
            status["startup_warning"] = warning
            if warning and warning != previous:
                notify(warning)
            previous = warning
            check_at = now + 30
        state = dict(status)
        age = now - state.get("heartbeat", now)
        if state.get("health") == "running" and age <= 3 and not state.get("write_error"):
            if status.pop("alerted", False):
                logging.getLogger("timetrace").info("Recorder recovered")
                notify("记录已恢复，请检查中断期间的时间线。")
        elif age > 10 and not resumed and not state.get("alerted"):
            status["alerted"] = True
            logging.getLogger("timetrace").warning("Recorder heartbeat stale")
            notify("记录器超过 10 秒未响应，请检查记录状态。")


def supervise(run, stop_event, status, notify=None):
    failures = 0
    while not stop_event.is_set():
        status.update(health="starting", active=False, heartbeat=time.monotonic())
        try:
            run()
            if stop_event.is_set():
                break
            raise RuntimeError("记录线程意外退出")
        except AlreadyRunning:
            status.update(health="error", active=False, error="已有记录器正在运行，请关闭重复实例")
            status["alerted"] = True
            logging.getLogger("timetrace").exception("Duplicate recorder")
            if notify:
                notify(status["error"])
            return
        except Exception:
            # Keep window titles and URLs out of logs and error messages.
            if status.get("health") == "running":
                failures = 0
            failures += 1
            status.update(health="error", active=False, error="记录暂时中断，正在自动重试；详情见运行日志")
            logging.getLogger("timetrace").exception("Recorder stopped; retrying")
            if notify and not status.get("alerted"):
                status["alerted"] = True
                notify(status["error"])
            if stop_event.wait(min(30, 2 ** min(failures, 5))):
                break
    status.update(health="stopped", active=False)


def health_snapshot(status):
    result = dict(status)
    if result.get("health") in ("running", "starting"):
        if time.monotonic() - result.get("heartbeat", 0) > (6 if result.get("resumed") else 3):
            result.update(health="error", active=False, error="记录器长时间未响应，请重启 TimeTrace")
    if result.get("health")!="running" or any(result.get(k) for k in ("paused","locked","excluded")):
        result.update(app="",title="",active_ms=0)
    return result
