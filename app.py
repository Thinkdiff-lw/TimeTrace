"""
TimeTrace 托盘程序：一个进程后台跑【记录器 + 浏览器上报服务 + 可视化面板】，
并在系统托盘显示图标。右键菜单：打开面板 / 暂停记录 / 久坐提醒 / 开机自启 / 退出。

启动（带控制台，调试用）：  python app.py
开机自启用的是无控制台的 pythonw.exe（见托盘"开机自启"）。
"""

import os
import logging
import subprocess
import sys
import time
import threading
import webbrowser
import winreg
from pathlib import Path


def _bootstrap_project_environment():
    """Relaunch an accidentally opened source file with its project runtime."""
    if getattr(sys, "frozen", False):
        return False
    project_dir = Path(__file__).resolve().parent
    runtime_dir = project_dir / ".venv-desktop" / "Scripts"
    runtime = runtime_dir / "pythonw.exe"
    try:
        current_dir = Path(sys.executable).resolve().parent
    except OSError:
        current_dir = Path(sys.executable).parent
    if current_dir == runtime_dir or not runtime.is_file():
        return False
    subprocess.Popen(
        [str(runtime), str(Path(__file__).resolve()), *sys.argv[1:]],
        cwd=str(project_dir), close_fds=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return True


if __name__ == "__main__" and _bootstrap_project_environment():
    raise SystemExit(0)

import pystray
from PIL import Image, ImageDraw

import browser_server
import dashboard
import tracker
import controls
import snapshots
import localization
import goals
import settings
import paths
from runtime import (InstanceLock, AlreadyRunning, configure_logging, supervise,
                     supervise_desktop, health_snapshot)
from desktop_window import DesktopWindow, activate_existing
from util import fmt_hms

APP_NAME = "TimeTrace"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
STABLE_EXE_NAME = "TimeTrace-Desktop.exe"

stop_event = threading.Event()
pause_event = threading.Event()
status = {"app": "", "active": False, "active_ms": 0, "paused": False}
desktop = None
tray_icon = None
WIDGET_THEME_LABELS = (
    ("follow", "跟随软件"),
    ("classic-dark", "经典深色"),
    ("cloud-white", "云白"),
    ("clear-acrylic", "清透亚克力"),
    ("smoked-glass", "烟熏玻璃"),
    ("ice-glass", "冰雾玻璃"),
    ("mica-soft", "云母柔光"),
    ("fully-transparent", "全透明悬浮"),
)


def _is_background_start() -> bool:
    """Treat source launches through pythonw as background startup too.

    Windows can restore a previously running pythonw command at login without
    preserving our explicit --background flag. Packaged manual launches still
    open the main window because their executable is TimeTrace, not pythonw.
    """
    return "--background" in sys.argv or (
        not getattr(sys, "frozen", False)
        and Path(sys.executable).name.casefold() == "pythonw.exe"
    )


# ---------- 托盘图标绘制 ----------
def make_icon(paused: bool = False, size: int = 64) -> Image.Image:
    """时钟造型托盘图标：白盘 + 深环 + 蓝/橙指针；暂停时灰盘 + 暂停符号。
    先在 4 倍尺寸绘制再缩小，得到平滑边缘；白盘保证深色任务栏上也清晰。"""
    import math
    S = size * 4
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    ink = (20, 20, 15, 255)
    ring = (90, 90, 84, 255) if paused else (20, 20, 15, 255)
    face = (236, 235, 228, 255) if paused else (245, 244, 239, 255)

    m = int(S * 0.06)            # 外边距（表盘尽量大）
    rw = int(S * 0.085)          # 环宽
    d.ellipse([m, m, S - m, S - m], fill=face, outline=ring, width=rw)

    cx = cy = S / 2
    if paused:
        bw = int(S * 0.10); bh = int(S * 0.34)
        gap = int(S * 0.085)
        gray = (90, 90, 84, 255)
        d.rectangle([cx - gap - bw, cy - bh / 2, cx - gap, cy + bh / 2], fill=gray)
        d.rectangle([cx + gap, cy - bh / 2, cx + gap + bw, cy + bh / 2], fill=gray)
    else:
        def hand(clock_deg, length, color, w):
            a = math.radians(clock_deg - 90)  # 0=12点方向，顺时针
            x = cx + length * math.cos(a)
            y = cy + length * math.sin(a)
            d.line([cx, cy, x, y], fill=color, width=w)

        hand(300, S * 0.21, (0, 47, 167, 255), int(S * 0.085))   # 时针 IKB 蓝（粗、短）
        hand(66, S * 0.32, (232, 67, 31, 255), int(S * 0.065))   # 分针 安全橙（细、长）
        r = int(S * 0.055)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=ink)    # 中心轴

    return img.resize((size, size), Image.LANCZOS)


# ---------- 开机自启（注册表 HKCU\...\Run） ----------
def _autostart_cmd() -> str:
    base = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    stable_executable = base / STABLE_EXE_NAME
    if stable_executable.is_file():
        return f'"{stable_executable}" --background'
    if getattr(sys, "frozen", False):
        return f'"{Path(sys.executable).resolve()}" --background'
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.exists(pyw):
        pyw = sys.executable
    return f'"{pyw}" "{os.path.abspath(__file__)}" --background'


def is_autostart() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            v, _ = winreg.QueryValueEx(k, APP_NAME)
            return str(v).strip().casefold() == _autostart_cmd().strip().casefold()
    except FileNotFoundError:
        return False


def _startup_intent():
    return Path(paths.data_dir()) / "startup-intent.txt"


def startup_warning():
    intent = _startup_intent()
    try:
        enabled = is_autostart()
        status["startup_enabled"] = enabled
        if not intent.exists() and enabled:
            intent.write_text("on", encoding="ascii")
        if not enabled:
            if intent.exists() and intent.read_text("ascii").strip() == "on":
                return ("Startup entry missing or changed. Enable it again in Settings."
                        if localization.english() else "开机启动项丢失或路径已变，请在设置中重新勾选开机启动。")
            return ""
        approved = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, approved) as key:
                value, _ = winreg.QueryValueEx(key, APP_NAME)
            if isinstance(value, bytes) and value[:1] in (b"\x03", b"\x07"):
                return ("Enable TimeTrace in Windows Startup Apps." if localization.english()
                        else "Windows 已禁用 TimeTrace，请在系统设置的启动应用中启用。")
        except FileNotFoundError:
            pass
        return ""
    except (OSError, UnicodeError):
        return "Could not check startup settings." if localization.english() else "无法检查开机启动设置，请检查权限。"


def set_autostart(enable: bool):
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as k:
        if enable:
            winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, _autostart_cmd())
        else:
            try:
                winreg.DeleteValue(k, APP_NAME)
            except FileNotFoundError:
                pass
    _startup_intent().write_text("on" if enable else "off", encoding="ascii")
    status["startup_warning"] = startup_warning()


# ---------- 托盘菜单回调 ----------
_last_open = 0.0


def _open_url(url):
    # 防抖：pystray 在 Windows 上双击图标会触发两次默认项，1.5 秒内只开一次
    global _last_open
    now = time.monotonic()
    if now - _last_open < 1.5:
        return
    _last_open = now
    webbrowser.open(url)


def on_open(icon, item):
    if desktop:
        desktop.show()
    else:
        _open_url(dashboard.url())


def on_settings(icon, item):
    if desktop:
        desktop.show("settings")
    else:
        _open_url(dashboard.url() + "#settings")


def on_pause(icon, item):
    set_paused(not pause_event.is_set())


def on_widget(icon, item):
    if desktop:
        desktop.set_widget_visible(not desktop.is_widget_visible())
    else:
        settings.set_value("widget_visible", not settings.get("widget_visible", True))
    icon.update_menu()


def on_widget_click_through(icon, item):
    try:
        if desktop:
            desktop.set_widget_click_through(not desktop.is_widget_click_through())
        else:
            settings.set_value("widget_click_through", not settings.get("widget_click_through", False))
    except Exception:
        logging.getLogger("timetrace").exception("Unable to change desktop card mouse pass-through")
        icon.notify("鼠标穿透切换失败，请重试。", APP_NAME)
    finally:
        icon.update_menu()


def _select_widget_theme(theme):
    def select(icon, item):
        if desktop:
            desktop.set_widget_theme(theme)
        else:
            settings.set_value("widget_theme", theme)
        icon.update_menu()
    return select


def set_paused(paused):
    pause_event.set() if paused else pause_event.clear()
    status["paused"] = paused
    if paused:
        status.update(app="",title="",state="暂停",active=False,active_ms=0)
    if tray_icon:
        tray_icon.icon = make_icon(paused)
        tray_icon.update_menu()


def on_break_now(icon, item):
    if desktop and not stop_event.is_set():
        threading.Thread(target=desktop.reminder.start_break, daemon=True).start()


def on_sedentary(icon, item):
    """从托盘即时开关久坐提醒，复用设置页的持久化配置。"""
    settings.set_value(
        "sedentary_enabled",
        not settings.get("sedentary_enabled", True),
    )
    icon.update_menu()


def on_autostart(icon, item):
    set_autostart(not is_autostart())
    icon.update_menu()


def on_quit(icon, item, *, reason="tray menu"):
    if stop_event.is_set():
        return
    logging.getLogger("timetrace").info("Desktop exit requested (%s)", reason)
    stop_event.set()
    icon.stop()


def _run_tray(icon, owner):
    # Let the native menu callback return and release its windows before
    # WebView2 synchronously closes the card and dashboard on the UI thread.
    icon.run()
    if stop_event.is_set() and not owner.quitting:
        owner.quit()


def _pause_text(item):
    return localization.label("恢复记录" if pause_event.is_set() else "暂停记录")


def _sedentary_checked(item):
    return settings.get("sedentary_enabled", True)


def _widget_checked(item):
    return desktop.is_widget_visible() if desktop else settings.get("widget_visible", True)


def _widget_click_through_checked(item):
    return desktop.is_widget_click_through() if desktop else settings.get("widget_click_through", False)


def _widget_theme_checked(theme):
    def checked(item):
        current = desktop.is_widget_theme() if desktop else settings.get("widget_theme", "follow")
        return current == theme
    return checked


def _widget_theme_menu():
    return pystray.Menu(*(
        pystray.MenuItem(localization.label(label), _select_widget_theme(theme),
                         checked=_widget_theme_checked(theme), radio=True)
        for theme, label in WIDGET_THEME_LABELS
    ))


def _widget_mode(mode):
    def choose(icon,item):
        import work
        work.call(dashboard.DB_PATH,dict(op='widget',mode=mode))
        if desktop and desktop.widget:
            desktop.widget.evaluate_js('refresh()')
    return pystray.MenuItem(localization.label(mode),choose)


def start_focus(minutes):
    def start(icon,item):
        import work
        if not desktop or stop_event.is_set():
            return
        try:
            try:
                work.call(dashboard.DB_PATH,dict(op='timer',action='开始',minutes=minutes))
            except ValueError:
                if not work.call(dashboard.DB_PATH,dict(op='pulse'))['timer']:
                    raise
                icon.notify('Timer already active' if localization.english() else '已有计时，已保留当前进度','TimeTrace')
            desktop.show_pomodoro()
            if desktop.is_widget_visible():
                desktop._post_script(desktop.widget,'refresh()')
            desktop._post_script(desktop.window,'window.refreshPomodoro?.()')
        except Exception:
            logging.getLogger('timetrace').exception('Timer shortcut failed')
            desktop.show('work')
    return pystray.MenuItem(str(minutes)+(' min' if localization.english() else ' 分钟'),start)


def pomodoro_menu():
    return pystray.Menu(*[start_focus(n) for n in (15,25,45,60)],pystray.Menu.SEPARATOR,
        pystray.MenuItem('Open timer' if localization.english() else '打开番茄钟',lambda icon,item:desktop.show('work')))


def build_menu():
    return pystray.Menu(
        pystray.MenuItem(localization.label("打开 TimeTrace"), on_open, default=True),
        pystray.MenuItem(localization.label("设置"), on_settings),
        pystray.MenuItem(localization.label("番茄钟"),pomodoro_menu()),
        pystray.MenuItem(localization.label("显示桌面卡片"), on_widget, checked=_widget_checked),
        pystray.MenuItem(localization.label("卡片鼠标穿透"), on_widget_click_through, checked=_widget_click_through_checked),
        pystray.MenuItem(localization.label("卡片主题"), _widget_theme_menu()),
        pystray.MenuItem(localization.label("卡片模式"),pystray.Menu(*[_widget_mode(x) for x in ('大号','中号','小号','自定义','原版','极简','学习','综合','透明文字')])),
        pystray.MenuItem(_pause_text, on_pause),
        pystray.MenuItem("Start break" if localization.english() else "立即休息", on_break_now),
        pystray.MenuItem(localization.label("久坐提醒"), on_sedentary, checked=_sedentary_checked),
        pystray.MenuItem(localization.label("开机自启"), on_autostart, checked=lambda i: is_autostart()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(localization.label("退出"), on_quit),
    )


# ---------- 托盘提示文字随状态更新 ----------
def _title_updater(icon):
    from util import fmt_hms
    language = localization.english()
    while not stop_event.is_set():
        if language != localization.english():
            language = localization.english()
            icon.menu = build_menu()
        health = controls.live()
        if health.get("health") == "error":
            icon.title = f"{APP_NAME} · 记录异常，请打开面板查看"
        else:
            mark = "●" if health.get("active") else "○"
            stamp=time.strftime("%H:%M:%S",time.localtime(health.get("sample",0)/1000))
            icon.title = f"{APP_NAME} {mark} {localization.label(health.get('state',''))} {stamp} {fmt_hms(health.get('active_ms',0)/1000)} {health.get('app','')} {health.get('title','')}"[:60]
        stop_event.wait(1)


_alerted = set()  # 已提醒过的 (日期, 分类)，避免重复弹


def _category_seconds(date_str):
    """取某天各分类的有效秒数 {分类: 秒}。"""
    day = dashboard.performance.daily(dashboard.DB_PATH, [date_str])[date_str]
    return {name: ms / 1000 for name, ms in day.cats.items()}


def check_goals(icon):
    import datetime
    limits = goals.load_goals()
    if not limits:
        return
    today = __import__("activity_data").day_label()
    _alerted.difference_update([key for key in _alerted if key[0]!=today])
    if all((today,cat) in _alerted for cat in limits):
        return
    secs = _category_seconds(today)
    for cat, limit_min in limits.items():
        used = secs.get(cat, 0)
        key = (today, cat)
        if used >= limit_min * 60 and key not in _alerted:
            popup = getattr(desktop, 'goal_popup', None)
            if popup:
                try:
                    # Busy windows defer other categories to the next check.
                    if popup.show(cat, used, limit_min):
                        _alerted.add(key)
                    return
                except Exception:
                    logging.getLogger("timetrace").exception("Goal reminder unavailable")
            try:
                icon.notify(f"今日「{cat}」已用 {fmt_hms(used)}，已达设定上限 {limit_min:g} 分钟。",
                            "TimeTrace 目标提醒")
                _alerted.add(key)
            except Exception:
                pass


_last_sit_alert=_last_round_alert=float('-inf')

def round_notice(icon,message):
    global _last_round_alert
    now=time.monotonic()
    if desktop and message=='专注轮次结束，请起身休息' and not stop_event.is_set():
        try:
            desktop._break_notice_until=now+60
            desktop.show_pomodoro()
            if desktop.is_widget_visible():
                desktop._post_script(desktop.widget,'refresh()')
            _last_round_alert=now
            return
        except Exception:
            logging.getLogger('timetrace').exception('Unable to show break prompt')
    if now-_last_sit_alert>8:
        _last_round_alert=now
        try:
            icon.notify(('Break complete' if message=='休息结束' else 'Focus complete. Take a break.') if localization.english() else message,'TimeTrace Pomodoro' if localization.english() else 'TimeTrace 番茄钟')
        except Exception:
            logging.getLogger('timetrace').exception('轮次提醒未送达')


def _goal_checker(icon):
    while not stop_event.is_set():
        try:
            check_goals(icon)
            import work, sqlite3
            from contextlib import closing
            with closing(sqlite3.connect(dashboard.DB_PATH)) as db, db:
                messages=work.notifications(db,tracker.ledger.now())
            if messages:
                icon.notify(' · '.join(messages),'TimeTrace 目标')
        except Exception:
            pass
        stop_event.wait(60)  # 每分钟检查一次


SEDENTARY_INTERVAL = 5  # 秒：久坐状态机采样间隔


def _sedentary_loop(icon):
    """久坐提醒状态机（催促模式）+ 当日统计：
    - 活跃（按记录器的键鼠和声音判定）-> 连坐计时累加
    - 短暂离开（< 休息判定）        -> 计时保持，回来继续加
    - 空闲 / 锁屏 / 睡眠满休息判定    -> 算休息（+1次），计时清零、催促解除
    - 计时 ≥ 久坐上限               -> 首次提醒；仍不休息则每隔"催促间隔"再催一次
    统计（当前连坐/今日最长/休息次数/提醒次数）每个周期写入
    data/sedentary_stats.json 供面板展示；统计与提醒开关解耦，跨天自动清零。
    """
    import settings
    import paths
    import json
    import time as _time
    import activity_data

    stats_path = os.path.join(paths.data_dir(), "sedentary_stats.json")
    hist_path = os.path.join(paths.data_dir(), "sedentary_history.json")

    def _publish(path, data):
        # Readers must never observe a truncated or partially written snapshot.
        temp = Path(path + ".tmp")
        temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        temp.replace(path)

    def _load_hist():
        try:
            with open(hist_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def _resume(h, d):   # 从历史续某天已有的统计（无则从 0）
        e = h.get(d, {})
        return float(e.get("longest_s", 0)), int(e.get("breaks", 0)), int(e.get("alerts", 0))

    hist = _load_hist()
    last_snapshot = None
    last_publish = 0.0
    history_dirty = False
    day = activity_data.day_label(_time.time() * 1000)
    longest_s, breaks, alerts = _resume(hist, day)  # 重启后续上今天已有统计
    sit_s = 0.0
    away_since = None
    last_check = _time.monotonic()
    rested = False
    next_alert_s = None   # 下一次提醒的连坐秒数阈值；None 表示按"久坐上限"来
    reminder = getattr(desktop, 'reminder', None)

    def _deadline(now, wall):
        until = getattr(reminder, 'until', 0)
        return round(wall + until - now, 3) if until else None

    # The monotonic clock belongs to the running session. Only persist wall
    # timestamps and sampled activity, never credit the time we were closed.
    try:
        import math
        saved = json.loads(Path(stats_path).read_text(encoding="utf-8"))
        wall = _time.time()
        gap = wall - float(saved["updated"])
        prior = float(saved["sit_s"])
        limit = float(settings.get("sedentary_break_minutes", 5)) * 60
        if saved["date"] == day and 0 <= gap < limit and 0 < prior <= 90000:
            away = saved.get("away_at")
            absent = wall - float(away) if away is not None else gap
            threshold = saved.get("next_alert_s")
            deadline = saved.get("remind_at")
            if threshold is not None and not 0 < float(threshold) <= 180000:
                raise ValueError("Invalid alert threshold")
            if deadline is not None and not math.isfinite(float(deadline)):
                raise ValueError("Invalid reminder deadline")
            if math.isfinite(absent) and absent >= 0:
                sit_s = prior
                away_since = last_check - absent
                if threshold is not None:
                    next_alert_s = float(threshold)
                if reminder and deadline is not None and settings.get("sedentary_enabled", True):
                    reminder.until = last_check + max(0, float(deadline) - wall)
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        pass  # First run, incomplete or unreadable snapshot.
    while not stop_event.is_set():
        try:
            now = _time.monotonic()
            elapsed = max(0.0, now - last_check)
            last_check = now
            sampled_at = _time.time()
            today = activity_data.day_label(sampled_at * 1000)
            if today != day:      # 跨天：换到新一天（从历史续，通常为 0），连坐重置
                day = today
                longest_s, breaks, alerts = _resume(hist, day)
                sit_s = 0.0
                away_since = None
                rested = False
                elapsed = 0.0
                next_alert_s = None
            break_s = float(settings.get("sedentary_break_minutes", 5)) * 60

            live = health_snapshot(status)
            active = bool(live.get("active")) and not live.get("locked")
            # Include time spent asleep, even if the tracker's brief "resumed"
            # flag has already cleared. A short gap never bypasses the threshold.
            if elapsed > SEDENTARY_INTERVAL * 2 and away_since is None:
                away_since = now - elapsed
            if not active and away_since is None:
                away_since = now
            # Check before clearing the away timer on unlock: a completed break
            # still counts when the first post-break sample is already active.
            if away_since is not None:
                if now - away_since >= break_s:
                    if not rested:
                        rested = True
                        if sit_s > 0:
                            breaks += 1
                    sit_s = 0.0
                    next_alert_s = None   # 真正休息了，催促解除
            if active:
                sit_s += min(elapsed, SEDENTARY_INTERVAL)
                away_since = None
                rested = False
            longest_s = max(longest_s, sit_s)

            reminder = getattr(desktop, 'reminder', None)
            if settings.get("sedentary_enabled", True):
                limit_s = float(settings.get("sedentary_minutes", 60)) * 60
                nag_s = float(settings.get("sedentary_nag_minutes", 10)) * 60
                threshold = next_alert_s if next_alert_s is not None else limit_s
                due = sit_s >= threshold
                if reminder:
                    due = reminder.due(now, rested or not sit_s, due)
                if active and due:
                    first = next_alert_s is None
                    msg = (f"已连续使用电脑 {fmt_hms(sit_s)}，起来活动一下吧！" if first
                           else f"已连续使用电脑 {fmt_hms(sit_s)}，还没休息哦，快起来动一动！")
                    try:
                        global _last_sit_alert
                        if now-_last_round_alert>8:
                            if localization.english():
                                msg = f"You have been active for {int(sit_s//60)} minutes. Time for a break."
                            delivered = False
                            if reminder:
                                try:
                                    delivered = reminder.show(int(sit_s//60))
                                except Exception:
                                    logging.getLogger("timetrace").exception("Break window unavailable")
                            if not delivered:
                                icon.notify(msg, "TimeTrace · " + localization.label("久坐提醒"))
                            _last_sit_alert=now
                            alerts += 1
                    except Exception:
                        logging.getLogger("timetrace").debug("久坐提醒未送达", exc_info=True)
                    next_alert_s = sit_s + nag_s   # 继续坐着 -> 每隔催促间隔再提醒
            else:
                next_alert_s = None
                if reminder:
                    reminder.due(now, rested or not sit_s, False, enabled=False)

            # 持久化：按天历史 + 实时快照
            entry = dict(longest_s=longest_s, breaks=breaks, alerts=alerts)
            if hist.get(day) != entry:
                hist[day] = entry
                history_dirty = True
            if history_dirty:
                try:
                    _publish(hist_path, hist)
                    history_dirty = False
                except OSError:
                    logging.getLogger("timetrace").debug("久坐历史写入失败", exc_info=True)
            # Keep unchanged idle snapshots fresh well inside the 60-second stale limit.
            snapshot = dict(entry, date=day, sit_s=sit_s, next_alert_s=next_alert_s,
                            away_at=round(sampled_at - (now-away_since), 3) if sit_s and away_since is not None else None,
                            remind_at=_deadline(now, sampled_at))
            if snapshot != last_snapshot or not 0 <= sampled_at - last_publish < 25:
                _publish(stats_path, dict(snapshot, updated=sampled_at))
                last_snapshot, last_publish = snapshot, sampled_at
        except Exception:
            pass
        if stop_event.wait(SEDENTARY_INTERVAL) and last_snapshot is not None:
            # A snooze can be selected between the last sample and tray exit.
            wall = _time.time()
            try:
                _publish(stats_path, dict(last_snapshot, updated=wall,
                                          remind_at=_deadline(_time.monotonic(), wall)))
            except OSError:
                logging.getLogger("timetrace").warning("Could not save sitting state on exit")
            break


_last_export_date = None


def _export_due_day(now, scheduled):
    """Compare both clock times relative to the configured reporting boundary."""
    import activity_data
    start = activity_data.offset()
    hh, mm = map(int, scheduled.split(":"))
    if (now.hour * 60 + now.minute - start) % 1440 >= (hh * 60 + mm - start) % 1440:
        return activity_data.day_label(now.timestamp() * 1000, minutes=start)
    return None


def _auto_export_loop():
    """到设置的时刻，每天把当天数据导出一份 CSV（每天只导一次）。"""
    global _last_export_date
    import datetime
    import settings
    while not stop_event.is_set():
        try:
            if settings.get("auto_review",False):
                import review
                review.scheduled(dashboard.DB_PATH)
            if settings.get("auto_export_enabled", False):
                now = datetime.datetime.now()
                today = _export_due_day(now, settings.get("auto_export_time", "23:55"))
                if today and _last_export_date != today:
                    dashboard.auto_export_to_file(today)
                    _last_export_date = today
        except Exception:
            pass
        stop_event.wait(30)


def _serve_browser_reports(stop, logger):
    delay = 2
    while not stop.is_set():
        try:
            server = browser_server.start()
        except RuntimeError as exc:
            if not isinstance(exc.__cause__, OSError):
                raise
            if delay == 2:
                logger.warning("浏览器上报暂不可用，将后台重试：%s", exc.__cause__)
            stop.wait(delay)
            delay = min(delay * 2, 60)
            continue
        try:
            if delay > 2:
                logger.info("浏览器上报已恢复")
            stop.wait()
        finally:
            server.shutdown()
            server.server_close()
        return


def main():
    global desktop, tray_icon
    background_start = _is_background_start()
    logger = configure_logging(paths.data_dir())
    servers, workers = [], []
    unexpected_exit = False
    try:
        with InstanceLock("application"):
            logger.info("Desktop starting (pid=%s background=%s)", os.getpid(), background_start)
            try:
                root=Path(dashboard.DB_PATH).parent
                if getattr(sys, "frozen", False):
                    from release_version import VERSION
                    snapshots.prepare_release(root, VERSION)
                controls.notice=snapshots.pending(root) or ""
                import work
                from contextlib import closing
                with closing(tracker.init_db()) as startup, startup:
                    tracker.enable_concurrent_reads(startup)
                    work.restart(startup)
                    saved=tracker.ledger.config(startup)
                    widget_key=saved.get('widget_key')
                    if saved.get('timer'):
                        controls.notice+=(' Resume your paused timer in Pomodoro.' if localization.english() else ' 番茄钟已暂停，可到“番茄钟”继续。')
                if Path(dashboard.DB_PATH).exists():
                    with snapshots.readonly(Path(dashboard.DB_PATH)) as db:
                        key=tracker.ledger.config(db).get('key')
                    if key:
                        try:
                            controls.bind(key,lambda:set_paused(not pause_event.is_set()))
                        except ValueError as exc:
                            controls.notice+=str(exc)
                reports = threading.Thread(target=_serve_browser_reports,
                                           args=(stop_event, logger), daemon=True)
                reports.start()
                workers.append(reports)
                dashboard.TRACKER_STATUS = status
                servers.append(dashboard.start())
                icon = pystray.Icon(APP_NAME, make_icon(), APP_NAME, menu=build_menu())
                tray_icon = icon
                desktop = DesktopWindow(dashboard.url(), stop_event, set_paused,
                                        is_autostart, set_autostart,
                                        hidden=background_start)
                desktop.update_exit = lambda: on_quit(icon, None, reason="update")
                if getattr(sys, "frozen", False):
                    def restart_after_restore():
                        desktop.restore_requested = True
                        threading.Timer(.4, lambda: on_quit(icon, None, reason="restore")).start()
                    desktop.restart_after_restore = restart_after_restore
                if widget_key:
                    try:
                        controls.bind_widget(widget_key,desktop)
                    except ValueError as exc:
                        controls.notice+=str(exc)
                def notify(message):
                    try:
                        icon.notify(message, "TimeTrace 记录状态")
                    except Exception:
                        logger.exception("Unable to show notification")
                def recorder():
                    def record():
                        tracker.run(stop_event, pause_event, status, False)
                    recorder_session(root / "recorder-session.txt",
                                     lambda: supervise(record, stop_event, status, notify),
                                     stop_event, status)
                from runtime import monitor, recorder_session
                for target, args in [(recorder, ()), (monitor,(stop_event,status,notify,startup_warning)), (work.worker,(dashboard.DB_PATH,stop_event,status,lambda msg:round_notice(icon,msg))), (snapshots.scheduled,(dashboard.DB_PATH,stop_event,notify)), (_title_updater, (icon,)),
                                     (_goal_checker, (icon,)), (_auto_export_loop, ()),
                                     (_sedentary_loop, (icon,)), (_run_tray, (icon, desktop))]:
                    worker = threading.Thread(target=target, args=args, daemon=True)
                    worker.start()
                    workers.append(worker)
                desktop.run()  # The native GUI must own the main thread.
                unexpected_exit = not stop_event.is_set()
                if unexpected_exit:
                    logger.error("Desktop window loop ended without an exit request")
            finally:
                stop_event.set()
                if controls.widget_binding:
                    controls.widget_binding.stop.set()
                if controls.hotkey:
                    controls.hotkey.stop.set()
                if tray_icon:
                    tray_icon.stop()
                if desktop:
                    desktop.close()
                for worker in workers:
                    worker.join(timeout=6)
                for server in servers:
                    server.shutdown()
                    server.server_close()
                logger.info("Desktop shutdown complete (pid=%s)", os.getpid())
    except AlreadyRunning:
        # A second login/startup source must not turn a background launch into
        # a visible window. Only an explicit manual launch wakes the UI.
        if not background_start and not activate_existing():
            _open_url(dashboard.url())
    except Exception as error:
        logger.exception("Desktop process failed")
        if desktop is not None and desktop.ready.is_set():
            return 1
        if os.environ.get("TIMETRACE_UPGRADING") == "1":
            raise SystemExit(1)
        import ctypes
        if isinstance(error, snapshots.UpgradeBackupError):
            message = str(error) + " 详情见 data/timetrace.log。"
        elif isinstance(error, ModuleNotFoundError) and error.name == "webview":
            message = ("TimeTrace 启动环境不完整。请使用 TimeTrace-Desktop.exe 或“启动 TimeTrace.bat”，"
                       "不要直接运行 app.py。详情见 data/timetrace.log。")
        else:
            message = ("TimeTrace 启动失败。请退出旧版本，并确认已安装 Microsoft Edge WebView2 运行时。"
                       "详情见 data/timetrace.log。")
        ctypes.windll.user32.MessageBoxW(None,
            message, APP_NAME, 0x10)


    if getattr(desktop, "restore_requested", False):
        env = os.environ.copy()
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        env.pop("TIMETRACE_UPGRADING", None)
        subprocess.Popen([sys.executable], env=env)
    return int(unexpected_exit)


if __name__ == "__main__":
    if getattr(sys, "frozen", False) and "--desktop-worker" not in sys.argv:
        raise SystemExit(supervise_desktop([sys.executable, "--desktop-worker", *sys.argv[1:]], paths.data_dir()))
    raise SystemExit(main())
