"""
M1 记录器：按"一次访问一条记录、有效时长累加"的逻辑写入 SQLite。

核心思想（区别于 M0 的每秒打印）：
  - 维护一个"当前活动段(segment)"：前台应用+标题不变，就是同一段。
  - 每秒采样一次（心跳），只用来：① 判断是否活跃 ② 给当前段累加有效时长。
  - 前台应用/标题发生变化时，结束当前段、开新的一段。
  - 数据库里：开始一段时插入一行，之后每秒原地更新这一行的 end_ts / active_ms。
    => 即使中途崩溃/断电，已记录的时间也在库里；绝不是"每秒一条"。

运行：  python tracker.py
退出：  Ctrl + C
"""

import sqlite3
import time
import os
from datetime import datetime
from urllib.parse import urlparse

import winapi
import ledger
import write_buffer
import audio
import browser_server
import exclude
import settings
from util import fmt_clock, fmt_hms, display_width, truncate_by_width

# ============ 可调参数 ============
# 挂机阈值、是否用声音判活跃 现已移到设置（data/settings.json），可在面板调，热生效。
SAMPLE_INTERVAL = 1.0    # 秒：采样心跳间隔
# =================================

import paths
from activity_data import hour_slices, next_hour_ms
from runtime import InstanceLock
DATA_DIR = paths.data_dir()
DB_PATH = os.path.join(DATA_DIR, "activity.db")


def enable_concurrent_reads(db):
    """Called once on the desktop's local database before starting readers."""
    import logging
    import ctypes
    from pathlib import Path
    log = logging.getLogger("timetrace")
    path = write_buffer.path_of(db)
    if not path or (os.name == "nt" and ctypes.windll.kernel32.GetDriveTypeW(Path(path).anchor) != 3):
        log.warning("Skipping WAL outside a fixed local drive")
        return False
    try:
        mode = db.execute("PRAGMA journal_mode=WAL").fetchone()[0]
    except sqlite3.OperationalError:
        log.warning("Could not switch recorder database to WAL", exc_info=True)
        return False
    log.info("Recorder database journal mode: %s", mode)
    return mode.lower() == "wal"


def init_db() -> sqlite3.Connection:
    os.makedirs(DATA_DIR, exist_ok=True)
    fresh = not os.path.exists(DB_PATH) and not os.path.exists(settings.SETTINGS_PATH)
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS activity (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            start_ts   INTEGER NOT NULL,   -- Unix 毫秒
            end_ts     INTEGER NOT NULL,
            active_ms  INTEGER NOT NULL,   -- 该段中"活跃"的累计毫秒（核心字段）
            app        TEXT,               -- 进程名，如 msedge.exe
            title      TEXT,               -- 窗口标题
            url        TEXT,               -- 浏览器才有（本块暂为空，后续浏览器扩展接入）
            domain     TEXT,
            is_browser INTEGER DEFAULT 0
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_activity_start ON activity(start_ts)")
    try:
        ledger.initialize(conn,fresh)
    except Exception:
        conn.close()
        raise
    return conn


BROWSERS = {"msedge.exe", "chrome.exe", "firefox.exe", "brave.exe", "opera.exe"}


def now_ms() -> int:
    return int(time.time() * 1000)


def extract_domain(url: str) -> str:
    """从 URL 取出域名（去掉 www.）；非 http(s) 页返回其 scheme 段。"""
    if not url:
        return ""
    try:
        p = urlparse(url)
        if p.hostname:
            host = p.hostname
            return host[4:] if host.startswith("www.") else host
        # 形如 edge://newtab、about:blank
        return (p.scheme + "://" + (p.netloc or p.path.split("/")[0])).rstrip(":/")
    except Exception:
        return ""


class Segment:
    """内存中的当前活动段，对应数据库里的一行。"""

    def __init__(self, conn, app, title, url="", domain="", start_ts=None, meta=None):
        self.conn = conn
        self.app = app
        self.title = title
        self.url = url
        self.domain = domain
        self.ident = url or title
        self.start_ts = now_ms() if start_ts is None else start_ts
        self.end_ts = self.start_ts
        self.last_mono = time.monotonic()
        self.active_ms = 0
        is_browser = 1 if app in BROWSERS else 0
        with conn:
            cur = conn.execute(
                "INSERT INTO activity (start_ts, end_ts, active_ms, app, title, url, domain, is_browser) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (self.start_ts, self.end_ts, 0, app, title, url, domain, is_browser),
            )
            self.row_id = cur.lastrowid
            self.meta = meta
            switch=conn.execute("SELECT id,task FROM tt_switch WHERE stamp<=? ORDER BY stamp DESC,id DESC LIMIT 1",(self.start_ts,)).fetchone()
            self.session=switch[0] if switch else 0
            if switch and switch[1]:
                conn.execute("INSERT INTO tt_links VALUES(?,?,?)",(self.row_id,switch[1],self.session))
            if meta:
                conn.execute("INSERT INTO tt_meta VALUES(?,?,?,?)",(self.row_id,*meta))
            write_buffer.commit_insert(conn)

    def tick(self, is_active: bool, end_ts=None, elapsed_ms=None, buffered=False):
        """Account elapsed monotonic time and return the segment after any hour split."""
        mono = time.monotonic()
        end_ts = now_ms() if end_ts is None else end_ts
        elapsed_ms = round((mono - self.last_mono) * 1000) if elapsed_ms is None else elapsed_ms
        self.last_mono = mono
        wall_ms = end_ts - self.end_ts
        # A suspend/resume or wall-clock jump starts a new observation, never a long credit.
        if elapsed_ms < 0 or elapsed_ms > 5000 or wall_ms < 0 or abs(wall_ms - elapsed_ms) > 2000:
            return None
        amount = min(max(0, elapsed_ms), max(0, wall_ms)) if is_active else 0
        current = self
        cuts=[t for t, in self.conn.execute(
            "SELECT DISTINCT stamp FROM tt_switch WHERE id>? AND stamp>=? AND stamp<? ORDER BY stamp",
            (self.session,self.end_ts,end_ts))]
        points=[self.end_ts,*cuts,end_ts]
        slices=(piece for a,b in zip(points,points[1:]) if b>a
                for piece in hour_slices(points[0],end_ts,amount,a,b))
        for left, right, credit in slices:
            if left in cuts or left >= next_hour_ms(current.start_ts):
                write_buffer.flush(self.conn)
                current = Segment(self.conn, self.app, self.title, self.url, self.domain, left,self.meta)
            current.end_ts = right
            current.active_ms += credit
            pending_ms=write_buffer.stage(self.conn,current.row_id,current.start_ts,right,current.active_ms,left)
            if not buffered or pending_ms>=5000:
                write_buffer.flush(self.conn)
        return current


def run(stop_event=None, pause_event=None, status=None, verbose=True):
    """A process-wide recorder lock also protects direct CLI launches."""
    with InstanceLock("recorder"):
        _run(stop_event, pause_event, status, verbose)


def decide(idle,threshold,sound,playing,locked=False,foreground=False):
    if locked:
        return False,"锁屏"
    if idle<threshold:
        return True,"输入 / 阅读推测"
    if playing and (sound=='compat' or (sound=='safe' and foreground)):
        return True,"仅音频 / 视频推测"
    return False,"无法确认前台播放" if playing and sound=='safe' else "空闲"


def _run(stop_event=None, pause_event=None, status=None, verbose=True):
    import threading
    stop_event = stop_event or threading.Event()
    conn = init_db()
    current = None
    last_mono = last_wall = None
    event = None
    event_saved = 0
    event_end = None
    try:
        write_buffer.attach(conn,status)
        # This connection writes samples and offline candidates only. Policy
        # changes come from other connections and invalidate PRAGMA data_version.
        policy_version = None
        audio_ok = audio.self_check()
        if verbose:
            print("记录器启动。数据库：%s" % DB_PATH)
        while not stop_event.is_set():
            cycle = time.monotonic()
            wall = now_ms()
            elapsed = 0 if last_mono is None else round((cycle - last_mono) * 1000)
            gap = (last_wall is not None and
                   (elapsed > 5000 or elapsed < 0 or wall < last_wall
                    or abs(wall - last_wall - elapsed) > 2000))
            last_mono, last_wall = cycle, wall
            locked = winapi.is_session_locked()
            if gap:
                write_buffer.flush(conn)
                if event:
                    write_buffer.save_event(conn,event,event_end)
                current = None
                event = None
            threshold = settings.get("idle_threshold", 60)
            version = conn.execute("PRAGMA data_version").fetchone()[0]
            if version != policy_version:
                cfg = ledger.config(conn, recorder=True)
                policy_version = version
            policy = cfg['privacy']
            sound = cfg['audio'] if settings.get("audio_active", True) else 'input'
            idle=winapi.get_idle_seconds()
            # Input alone determines activity until the idle threshold is reached.
            playing = (idle>=threshold and audio_ok and not locked and
                       sound!='input' and audio.is_audio_playing())
            active,basis = decide(idle,threshold,sound,playing,locked)
            reason = fixed = ""
            mode = 0
            paused = bool(pause_event and pause_event.is_set())
            app, title, url, domain = "", "", "", ""
            browser_connected = None
            state = None
            blocked = False
            if not paused and not locked:
                app = winapi.get_foreground_process_name() or "(unknown)"
                title = winapi.get_foreground_window_title()
                if app in BROWSERS:
                    state = browser_server.get_state_for_exe(app)
                    browser_connected = bool(state)
                    if state:
                        url = state.get("url", "")
                        title = state.get("title") or title
                        domain = state.get('domain',extract_domain(url) if url.lower().startswith(('http://','https://')) else '')
                    reason = ('无可用域名' if state else browser_server.connection(app)) if not domain else '' 
                blocked = exclude.is_excluded(app, domain) or bool(state and state.get('blocked'))
                # If website exclusions exist, a disconnected extension cannot prove
                # that the current page is safe to record. Fail closed for privacy.
                mode=ledger.level(policy,app,domain)
                if state:
                    mode=max(mode,state.get('mode',0))
                if mode==4 or (browser_connected is False and (exclude._get_sets()["domains"] or
                        any(k.startswith('domain:') and v for k,v in policy.items()))):
                    blocked = True
            if blocked or paused or locked:
                active=False
            state_name=('暂停' if paused else '锁屏' if locked else '隐私排除' if blocked else '空闲' if not active else '计时')
            key=(state_name,app if app in BROWSERS and mode<3 else '')
            if event:
                event_end=wall
                if event[0]!=key or wall-event_saved>=5000:
                    if write_buffer.save_event(conn,event,wall,defer=event[0]==key and wall-event_saved<15000):
                        event_saved=wall
            if state_name!='计时':
                write_buffer.flush(conn)
                if not event or event[0]!=key:
                    with conn:
                        rowid=conn.execute("INSERT INTO tt_events VALUES(?,?,?,?)",(wall,wall,*key)).lastrowid
                        write_buffer.commit_insert(conn)
                    event=(key,rowid,wall)
                    event_saved=event_end=wall
                app=title=url=domain=''
            else:
                if event and cfg.get('prompt') and event[0][0] in ('空闲','锁屏'):
                    start=conn.execute("SELECT start FROM tt_events WHERE rowid=?",(event[1],)).fetchone()[0]
                    if wall-start>=1800000:
                        with conn:
                            ledger.put(conn,'candidate',[start,wall])
                event=None
                row=ledger.mask(dict(app=app,title=title,url=url,domain=domain,origin=wall),min(mode,2))
                if mode==3:
                    import categories
                    fixed=(state or {}).get('fixed') or ledger.classify(row,cfg,categories.build_index(categories.load_config()))[0]
                    ledger.mask(row,3)
                    reason=''
                app,title,url,domain=(row[k] for k in ('app','title','url','domain'))
            meta=(reason,basis,fixed)
            allowed = active and not paused and not blocked and (bool(app) or mode==3)
            if not allowed:
                if current is not None and state_name=='空闲' and current.meta[1].startswith('输入'):
                    # Stop exactly at the idle threshold, even between two heartbeats.
                    excess=max(0,round((idle-threshold)*1000))
                    if elapsed>excess:
                        current.tick(True,wall-excess,elapsed-excess)
                current = None
            else:
                # Attribute the elapsed interval to the previously observed activity.
                # Pause/exclusion/lock take effect immediately, without a final credit.
                if current is not None:
                    if conn.execute("SELECT 1 FROM tt_history WHERE source=? LIMIT 1",(current.row_id,)).fetchone():
                        write_buffer.flush(conn)
                        current=Segment(conn,app,title,url,domain,current.end_ts,meta)
                    current = current.tick(True, wall, elapsed,buffered=True)
                ident = url or title
                if current is None or current.app != app or current.ident != ident or current.meta!=meta or current.title!=title or current.domain!=domain:
                    write_buffer.flush(conn)
                    current = Segment(conn, app, title, url, domain, wall,meta)
            if status is not None:
                status.update(health="running", error="", heartbeat=time.monotonic(),
                              paused=paused, active=active, app=app,title=title,sample=wall,state=state_name,basis=basis,
                              active_ms=current.active_ms if current else 0,source=current.row_id if current else None,
                              browser_connected=browser_connected, excluded=blocked,
                              locked=locked, resumed=gap)
            if verbose:
                label = "已暂停" if paused else ("已排除" if blocked else ("活跃" if active else "空闲"))
                print("\r[%s] %-20s %s    " % (label, app, fmt_clock(current.active_ms / 1000 if current else 0)),
                      end="", flush=True)
            stop_event.wait(max(0, SAMPLE_INTERVAL - (time.monotonic() - cycle)))
    finally:
        try:
            if event and event_end!=event_saved:
                saved = write_buffer.save_event(conn,event,event_end,defer=not stop_event.is_set())
                if not saved and status is not None:
                    status["write_error"] = "状态记录等待重试"
        finally:
            write_buffer.detach(conn)


def main():
    try:
        browser_server.start()
        run(verbose=True)
    except KeyboardInterrupt:
        conn = sqlite3.connect(DB_PATH)
        print("\n\n已停止记录。今天到目前为止：")
        _print_today(conn)
        conn.close()


def _print_today(conn):
    from report import by_app
    by_app(conn)


if __name__ == "__main__":
    main()
