"""
本地接收服务：监听 127.0.0.1，接收浏览器扩展上报的"当前活动标签页"。

扩展每当标签切换 / 网址变化 / 浏览器窗口获得焦点时，POST 一条 JSON：
    { "browser": "edge", "url": "...", "title": "..." }

tracker 通过 get_state_for_exe("msedge.exe") 取最新状态，
在前台是浏览器时用真实 URL 代替窗口标题。

只监听本地回环地址，不对外暴露；数据全程留在本机。
"""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "127.0.0.1"
PORT = 7600
STATE_TTL = 75  # Extension heartbeat is every 30 seconds (MV3 alarms).

# 扩展上报的 browser 标识 -> 进程名
BROWSER_ID_TO_EXE = {
    "edge": "msedge.exe",
    "chrome": "chrome.exe",
    "firefox": "firefox.exe",
    "brave": "brave.exe",
    "opera": "opera.exe",
}

_states = {}  # exe -> {"url", "title", "ts"}
_lock = threading.Lock()


def filtered_report(exe,data):
    """Filter before retaining a browser heartbeat. Block if policy is unavailable."""
    from urllib.parse import urlsplit
    from pathlib import Path
    from contextlib import closing
    import sqlite3
    import ledger, tracker, exclude, categories
    url=data.get('url','')
    title=data.get('title','')
    try:
        with closing(sqlite3.connect(Path(tracker.DB_PATH).resolve().as_uri()+'?mode=ro',uri=True)) as db:
            cfg=ledger.config(db)
        domain=tracker.extract_domain(url) if urlsplit(url).scheme in ('http','https') else ''
        mode=ledger.level(cfg['privacy'],exe,domain)
        if exclude.is_excluded(exe,domain) or mode==4:
            return dict(blocked=True,url='',title='',domain='')
        row=ledger.mask(dict(app=exe,title=title,url=url,domain=domain,origin=ledger.now()),min(mode,2))
        if mode==3:
            category=ledger.classify(row,cfg,categories.build_index(categories.load_config()))[0]
            return dict(mode=3,fixed=category,url='',title='',domain='')
        return dict(mode=mode,url=row['url'],domain=domain,title=row['title'])
    except (sqlite3.Error,ValueError,OSError):
        return dict(blocked=True,url='',title='',domain='')


def get_state_for_exe(exe: str):
    with _lock:
        st = _states.get(exe)
        if not st or not st.get("focused", True) or time.monotonic() - st.get("received_mono", float("-inf")) > STATE_TTL:
            return None
        return dict(st)


def connection(exe):
    with _lock:
        st=_states.get(exe)
        if not st:
            return "未连接"
        if time.monotonic()-st.get("received_mono",float("-inf"))>STATE_TTL:
            return "上报过期"
        return "已连接" if st.get("focused",True) else "未聚焦"


class _Handler(BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self):
        # 简单健康检查
        self.send_response(200)
        self._cors()
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write("TimeTrace browser_server OK".encode("utf-8"))

    def do_POST(self):
        try:
            if self.path != "/report":
                raise ValueError("Unknown endpoint")
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 65536:
                raise ValueError("Invalid request size")
            raw = self.rfile.read(length)
            data = json.loads(raw.decode("utf-8"))
            browser = data.get("browser", "")
            exe = BROWSER_ID_TO_EXE.get(browser)
            if not exe or not all(isinstance(data.get(k, ""), str) for k in ("url", "title")):
                raise ValueError("Invalid report")
            with _lock:
                _states[exe] = {**filtered_report(exe,data),
                                "focused": data.get("focused", True) is True,
                                "ts": time.time(), "received_mono": time.monotonic()}
        except (ValueError, TypeError, AttributeError):
            self.send_response(400)
            self.end_headers()
            return
        self.send_response(200)
        self._cors()
        self.end_headers()

    def log_message(self, *args):
        pass  # 静默，别污染 tracker 的单行刷新


_server = None


def start():
    """启动本地接收服务（幂等：重复调用只启动一次）。"""
    global _server
    if _server is not None:
        return _server
    try:
        _server = ThreadingHTTPServer((HOST, PORT), _Handler)
    except OSError as exc:
        raise RuntimeError(f"浏览器上报端口 {PORT} 被占用，服务未启动") from exc
    t = threading.Thread(target=_server.serve_forever, daemon=True)
    t.start()
    return _server


if __name__ == "__main__":
    start()
    print(f"browser_server 运行在 http://{HOST}:{PORT}，按 Ctrl+C 退出。")
    try:
        while True:
            time.sleep(1)
            for exe, st in list(_states.items()):
                print(exe, connection(exe))
    except KeyboardInterrupt:
        pass
