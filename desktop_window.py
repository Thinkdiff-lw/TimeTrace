"""Native desktop window and a small, local-only Python bridge."""
import ctypes
import ctypes.wintypes as wt
import json
import logging
import os
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

import dashboard
import paths
import settings

VIEWS = {"calendar", "review", "work", "today", "records", "settings"}
EVENT_NAME = "Local\\TimeTrace-activate-window"
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_BORDER_COLOR = 34
DWMWA_CAPTION_COLOR = 35
DWMWA_TEXT_COLOR = 36
DWMWA_COLOR_DEFAULT = 0xFFFFFFFF
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000
WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
WIDGET_THEMES = {"follow", "classic-dark", "cloud-white", "clear-acrylic",
                 "smoked-glass", "ice-glass", "mica-soft", "fully-transparent"}
class _AccentPolicy(ctypes.Structure):
    _fields_ = [("state", ctypes.c_int), ("flags", ctypes.c_int),
                ("gradient_color", wt.DWORD), ("animation_id", ctypes.c_int)]


class _WindowCompositionAttributeData(ctypes.Structure):
    _fields_ = [("attribute", ctypes.c_int), ("data", ctypes.c_void_p), ("size", ctypes.c_size_t)]


def _event_api():
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.CreateEventW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.BOOL, wt.LPCWSTR]
    api.CreateEventW.restype = wt.HANDLE
    api.OpenEventW.argtypes = [wt.DWORD, wt.BOOL, wt.LPCWSTR]
    api.OpenEventW.restype = wt.HANDLE
    api.SetEvent.argtypes = [wt.HANDLE]
    api.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
    api.CloseHandle.argtypes = [wt.HANDLE]
    return api


def activate_existing():
    """Wake the current instance without opening a browser or exposing an HTTP control."""
    api = _event_api()
    handle = api.OpenEventW(0x0002, False, EVENT_NAME)
    if not handle:
        return False
    try:
        return bool(api.SetEvent(handle))
    finally:
        api.CloseHandle(handle)


class DesktopAPI:
    def __init__(self, owner, set_paused, get_autostart, set_autostart):
        self._owner = owner
        self._set_paused = set_paused
        self._get_autostart = get_autostart
        self._set_autostart = set_autostart

    def _check_origin(self):
        current = urlparse(self._owner.window.get_current_url() or "")
        expected = urlparse(self._owner.url)
        if (current.scheme, current.netloc, current.path) != (expected.scheme, expected.netloc, "/"):
            raise PermissionError("仅允许 TimeTrace 本地界面调用")

    def timer_preferences(self,key=None,value=None):
        self._check_origin()
        if key is not None:
            if key not in ('theme','locked','card') or not settings.set_value('pomodoro_'+key,value):
                raise ValueError('Invalid timer preference')
        prefs=timer_preferences()
        if key=='card' and self._owner.is_widget_visible():
            self._owner._post_script(self._owner.widget,'refresh()')
        if key and self._owner.pomodoro:
            self._owner._post_script(self._owner.pomodoro,'window.styleTimer?.('+json.dumps(prefs)+')')
        return prefs

    def show_pomodoro(self):
        self._check_origin()
        self._owner.show_pomodoro()
        return True

    def stage(self, command, params):
        self._check_origin()
        import controls
        try:
            return {"data":controls.call(self._owner,command,params)}
        except Exception as exc:
            return {"error":str(exc)}

    def set_paused(self, paused):
        self._check_origin()
        if not isinstance(paused, bool):
            raise ValueError("无效的暂停状态")
        self._set_paused(paused)
        return {"ok": True, "paused": paused}

    def software_update(self, action, value=None):
        self._check_origin()
        from updater import updater
        result = updater.run(action, value, self._owner)
        if 'auto' in result:
            # The daily update check currently runs on a JavaScript timer.
            self._owner.window._tt_keep_awake = result['auto']
        return result

    def desktop_settings(self):
        self._check_origin()
        from release_version import VERSION
        return {"autostart": self._get_autostart(), "version": VERSION}

    def set_language(self, language):
        self._check_origin()
        if not settings.set_value("language",language):
            raise ValueError("Unsupported language")
        self._owner.window.set_title("TimeTrace · Screen time tracker" if language == "en" else "TimeTrace · 电脑时间记录")
        self._owner._post_script(self._owner.widget,"location.reload()")
        if getattr(self._owner,'pomodoro',None) and self._owner.pomodoro.native.Visible:
            self._owner._post_script(self._owner.pomodoro,"location.reload()")
        return True

    def set_autostart(self, enabled):
        self._check_origin()
        if not isinstance(enabled, bool):
            raise ValueError("无效的开机启动状态")
        self._set_autostart(enabled)
        return {"ok": True, "autostart": self._get_autostart()}

    def set_window_theme(self, theme):
        self._check_origin()
        if theme not in ("light", "dark"):
            raise ValueError("无效的窗口模式")
        return {"ok": self._owner.set_titlebar_theme(theme == "dark"), "theme": theme}

    def choose_export_directory(self):
        self._check_origin()
        selected = self._owner.window.create_file_dialog(self._owner.webview.FileDialog.FOLDER)
        if not selected:
            return {"ok": True, "cancelled": True}
        directory = selected[0] if isinstance(selected, (tuple, list)) else selected
        settings.set_value("auto_export_dir", directory)
        return {"ok": True, "path": directory}

    def preview_goal(self, skin):
        self._check_origin()
        return self._owner.goal_popup.show('娱乐', 72*60, 60, skin, preview=True)

    def preview_break(self, skin):
        self._check_origin()
        return self._owner.reminder.show(settings.get('sedentary_minutes',60), True, skin)

    def export_report_image(self, date, encoded):
        self._check_origin()
        import base64
        dashboard.day_bounds_ms(date)
        if not isinstance(encoded, str) or len(encoded)>24000000:
            raise ValueError("Invalid image size")
        data=base64.b64decode(encoded,validate=True)
        if not data.startswith(b'\x89PNG\r\n\x1a\n'):
            raise ValueError("Invalid PNG")
        selected=self._owner.window.create_file_dialog(
            self._owner.webview.FileDialog.SAVE,save_filename=f"TimeTrace-{date}.png",
            file_types=("PNG (*.png)",))
        if not selected:
            return False
        target=Path(selected[0] if isinstance(selected,(tuple,list)) else selected)
        if target.suffix.lower()!='.png':
            with target.with_name(target.name+'.png').open('xb') as stream:
                stream.write(data)
        else:
            target.write_bytes(data)
        return True

    def export_data(self, date, scope, format):
        self._check_origin()
        if scope not in ("day", "all") or format not in ("csv", "json"):
            raise ValueError("无效的导出选项")
        dashboard.day_bounds_ms(date)
        filename = f"timetrace_{'all' if scope == 'all' else date}.{format}"
        selected = self._owner.window.create_file_dialog(
            self._owner.webview.FileDialog.SAVE, save_filename=filename,
            file_types=(f"{format.upper()} (*.{format})",))
        if not selected:
            return {"ok": True, "cancelled": True}
        destination = Path(selected[0] if isinstance(selected, (tuple, list)) else selected)
        # The path comes only from the user's native Save dialog.
        data = (dashboard.export_json if format == "json" else dashboard.export_csv)(date, scope == "all")
        destination.write_bytes(data)
        return {"ok": True, "path": str(destination)}


class WidgetAPI:
    def __init__(self, owner):
        self._owner = owner

    def _check_origin(self):
        current = urlparse(self._owner.widget.get_current_url() or "")
        expected = urlparse(self._owner.url)
        if (current.scheme, current.netloc, current.path) != (expected.scheme, expected.netloc, "/widget.html"):
            raise PermissionError("仅允许 TimeTrace 桌面卡片调用")

    def open_main(self):
        self._check_origin()
        self._owner.show()
        return {"ok": True}

    def hide_widget(self):
        self._check_origin()
        self._owner.set_widget_visible(False)
        return {"ok": True}

    def work_summary(self):
        self._check_origin()
        import work,dashboard
        result=work.widget(dashboard.DB_PATH,dashboard.TRACKER_STATUS or {})
        size={'小号':(186,186),'中号':(394,186),'大号':(394,508)}.get(result['mode'],(380,258))
        self._owner.apply_card_surface(result.get('card', {}).get('options', {}))
        if result['mode']!='自定义':
            self._fit(size)
        return result

    def fit_custom(self,width,height):
        self._check_origin()
        if not (type(width)==int and type(height)==int and 250<=width<=560 and 60<=height<=1000):
            raise ValueError('Invalid widget dimensions')
        self._fit((width,height))
        return True

    def _fit(self,size):
        if self._owner.card_size!=size:
            self._owner.widget.resize(*size)
            self._owner.card_size=size
            self._owner._round_current_widget()
            x,y=self._owner._widget_position(*size)
            if x is not None:
                self._owner.widget.move(x,y)

    def card_timer(self,minutes=0):
        self._check_origin()
        import work
        result=work.call(dashboard.DB_PATH,dict(op='card_timer',minutes=minutes))
        self._owner.show_pomodoro()
        self._owner._post_script(self._owner.window,'window.refreshPomodoro?.()')
        return result

    def quick(self,action):
        self._check_origin()
        import controls
        import card_options
        if action in card_options.OPTIONS:
            opts = card_options.preferences(cycle=action)
            return opts
        elif action in ('小号','中号','大号','自定义','原版'):
            import work,dashboard
            work.call(dashboard.DB_PATH,dict(op='widget',mode=action))
        elif action=='置顶':
            self._owner.set_widget_on_top(not self._owner.is_widget_on_top())
        elif action=='暂停或恢复':
            self._owner.bridge._set_paused(not controls.live().get('paused'))
        elif action in ('项目','补录'):
            self._owner.show('work')
            self._owner.window.evaluate_js("window.openWork?.("+json.dumps(action)+")")

    def widget_settings(self):
        self._check_origin()
        return {"on_top": self._owner.is_widget_on_top(), "theme": self._owner.is_widget_theme(),
                "click_through": self._owner.is_widget_click_through()}

    def set_on_top(self, enabled):
        self._check_origin()
        if not isinstance(enabled, bool):
            raise ValueError("无效的置顶状态")
        self._owner.set_widget_on_top(enabled)
        return {"ok": True, "on_top": self._owner.is_widget_on_top()}


def set_card_transparency(window, enabled):
    """Expose WebView2 alpha through the native client area."""
    from System import Action
    from System.Drawing import Color
    def apply():
        window.native.BackColor = Color.Black
        window.native.webview.BackColor = Color.Black
        window.native.webview.DefaultBackgroundColor = Color.FromArgb(0,0,0,0)
    window.native.Invoke(Action(apply))
    margins = (ctypes.c_int*4)(*([-1 if enabled else 0]*4))
    ctypes.windll.dwmapi.DwmExtendFrameIntoClientArea(wt.HWND(window.native.Handle.ToInt64()), ctypes.byref(margins))
    class Blur(ctypes.Structure):
        _fields_ = [('flags', wt.DWORD), ('enable', wt.BOOL), ('region', wt.HANDLE), ('transition', wt.BOOL)]
    hwnd = wt.HWND(window.native.Handle.ToInt64())
    gdi = ctypes.windll.gdi32
    gdi.CreateRectRgn.restype = wt.HANDLE
    region = wt.HANDLE(gdi.CreateRectRgn(0, 0, -1, -1))
    try:
        config = Blur(3 if enabled else 1, enabled, region if enabled else None, False)
        status = ctypes.windll.dwmapi.DwmEnableBlurBehindWindow(hwnd, ctypes.byref(config))
        if status:
            raise OSError(f'DWM composition failed: {status}')
    finally:
        gdi.DeleteObject(region)

def timer_preferences():
    return dict(theme=settings.get('pomodoro_theme','black'),locked=settings.get('pomodoro_locked',False),card=settings.get('pomodoro_card',False))


class PomodoroAPI:
    def __init__(self,owner):
        self._owner=owner

    def expand(self,opened):
        owner=self._owner
        if owner.pomodoro.get_current_url()!=owner.url+'/pomodoro.html':
            raise PermissionError('Local timer only')
        owner._animate_timer(bool(opened))

    def command(self,action,minutes=0,timer_id=''):
        import dashboard,work
        owner=self._owner
        if owner.pomodoro.get_current_url()!=owner.url+'/pomodoro.html':
            raise PermissionError('Local timer only')
        if action=='hide':
            owner._break_notice_until=0
            owner.hide_pomodoro()
            return
        if action=='break':
            if owner._break_notice_until<=time.monotonic():
                return None
            work.call(dashboard.DB_PATH,dict(op='timer',action='休息',minutes=5))
            owner._break_notice_until=0
            owner._post_script(owner.window,'window.refreshPomodoro?.()')
        elif action in ('暂停','继续','修改','结束'):
            work.call(dashboard.DB_PATH,dict(op='timer',action=action,minutes=minutes,timer_id=timer_id))
            owner._post_script(owner.window,'window.refreshPomodoro?.()')
        elif action!='read':
            raise ValueError('Unsupported command')
        if action!='read' and owner.is_widget_visible():
            owner._post_script(owner.widget,'refresh()')
        data=work.call(dashboard.DB_PATH,dict(op='pulse'))
        if data['timer']:
            owner._break_notice_until=0
        elif time.monotonic()<owner._break_notice_until:
            return dict(notice=True,prefs=timer_preferences())
        else:
            owner.hide_pomodoro()
        return dict(timer=data['timer'],now=data['now'],prefs=timer_preferences())


class DesktopWindow:
    def __init__(self, url, stop_event, set_paused, get_autostart, set_autostart, hidden=False):
        import webview
        self.webview = webview
        self.url = url
        from break_reminder import Reminder, GoalReminder
        self.goal_popup = GoalReminder(self)
        self.reminder = Reminder(self)
        self.stop_event = stop_event
        self.quitting = False
        self.minimized = False
        self.ready = threading.Event()
        self.pending_view = None
        self._startup_hidden = bool(hidden)
        self._titlebar_dark = None
        self._position_lock = threading.RLock()
        self._position_timer = None
        self._pending_position = None
        self._widget_visible = bool(settings.get("widget_visible", True))
        self._widget_on_top = bool(settings.get("widget_on_top", False))
        self._widget_click_through = bool(settings.get("widget_click_through", False))
        self._widget_style_lock = threading.RLock()
        self._widget_click_through_restore = None
        self._widget_theme = settings.get("widget_theme", "follow")
        self.api = _event_api()
        self.activation_handle = self.api.CreateEventW(None, False, False, EVENT_NAME)
        if not self.activation_handle:
            raise ctypes.WinError(ctypes.get_last_error())
        import ai_assist, dashboard
        self.assistant = ai_assist.Assistant(dashboard.DB_PATH)
        self.bridge = DesktopAPI(self, set_paused, get_autostart, set_autostart)
        self.window = webview.create_window(
            ("TimeTrace · Screen time tracker" if settings.get("language")=="en" else "TimeTrace · 电脑时间记录"), url + "/#today", js_api=self.bridge,
            width=1220, height=820, min_size=(900, 620), hidden=hidden,
            background_color="#F7F8FA", text_select=True)
        self.window.events.closing += self._closing
        self.window.events.loaded += self._loaded
        self.window.events.minimized += self._minimized
        self.window.events.restored += self._restored
        self.pomodoro=None
        self._break_notice_until=0
        self._pomo_width=144
        self._pomo_revision=0
        self._pomo_move=None
        self.card_size=(380,258)
        self.widget_bridge = WidgetAPI(self)
        self.widget = None
        self._widget_create_lock = threading.Lock()
        self.listener = None
        if self._widget_visible:
            self._create_widget(initial=True)

    def _create_widget(self, initial=False):
        widget_x, widget_y = self._widget_position()
        self.widget = self.webview.create_window(
            "TimeTrace 桌面卡片", self.url + "/widget.html", js_api=self.widget_bridge,
            width=380, height=258, min_size=(186, 60), x=widget_x, y=widget_y,
            resizable=False, frameless=True, easy_drag=False, shadow=False,
            on_top=self._widget_on_top,
            hidden=not initial, background_color="#111418",
            transparent=True, text_select=False)
        if initial:
            self.widget.events.before_show += self._prepare_widget_form
        else:
            # Dynamic create_window returns after before_show on WinForms.
            from System import Action
            self.widget.native.Invoke(Action(self._prepare_widget_form))
        self.widget.events.shown += self._widget_shown
        self.widget.events.loaded += self._widget_loaded
        self.widget.events.closing += self._widget_closing
        self.widget.events.moved += self._widget_moved

    def _prepare_widget_form(self):
        # ShowInTaskbar recreates the HWND during WebView2 initialization.
        # Filter later WinForms style writes before Explorer sees WS_EX_APPWINDOW.
        self.widget.native.HandleCreated += self._guard_card_style
        self._guard_card_style(self.widget.native, None)
        self._widget_before_show()

    def _guard_card_style(self, sender, event, holder=None):
        api = ctypes.WinDLL("comctl32")
        word, ptr = ctypes.c_size_t, ctypes.c_ssize_t
        signature = (wt.HWND, wt.UINT, word, ptr)
        proc = ctypes.WINFUNCTYPE(ptr, *signature, word, word)
        api.DefSubclassProc.argtypes = signature
        api.DefSubclassProc.restype = ptr
        api.SetWindowSubclass.argtypes = [wt.HWND, proc, word, word]
        api.RemoveWindowSubclass.argtypes = [wt.HWND, proc, word]

        @proc
        def guard(hwnd, msg, wp, lp, uid, data):
            if msg == 0x007C and ctypes.c_int(wp).value == GWL_EXSTYLE and lp:  # WM_STYLECHANGING
                styles = (wt.DWORD * 2).from_address(lp)
                styles[1] = self._widget_exstyle(styles[1])
            elif msg == 0x0082:  # WM_NCDESTROY
                api.RemoveWindowSubclass(hwnd, guard, uid)
            return api.DefSubclassProc(hwnd, msg, wp, lp)

        (holder or self)._card_style_proc = guard
        if not api.SetWindowSubclass(sender.Handle.ToInt64(), guard, 1, 0):
            raise OSError("Unable to guard desktop card styles")

    def _widget_before_show(self):
        """The card belongs to the tray app and must never create a taskbar button."""
        raw_handle = self.widget.native.Handle
        hwnd = wt.HWND(raw_handle.ToInt64() if hasattr(raw_handle, "ToInt64") else int(raw_handle))
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int]
        user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        user32.SetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_ssize_t]
        user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
        with self._widget_style_lock:
            current = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
            user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, self._widget_exstyle(current))
            self._apply_widget_material(hwnd)
            self._round_widget_window(hwnd, self.card_size[0] if self.card_size != (380,258) else None)
            self._apply_widget_click_through(self._widget_click_through, hwnd)

    @staticmethod
    def _round_widget_window(hwnd, card_width=None, capsule=None):
        """Clip the native window itself so no WebView background can show outside the card."""
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetClientRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
        user32.GetClientRect.restype = wt.BOOL
        user32.SetWindowRgn.argtypes = [wt.HWND, ctypes.c_void_p, wt.BOOL]
        user32.SetWindowRgn.restype = ctypes.c_int
        rect = wt.RECT()
        if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
            raise ctypes.WinError(ctypes.get_last_error())
        if hasattr(user32, "GetDpiForWindow"):
            user32.GetDpiForWindow.argtypes = [wt.HWND]
            user32.GetDpiForWindow.restype = wt.UINT
            dpi = user32.GetDpiForWindow(hwnd)
        else:
            dpi = 96
        corner = max(24, round(32 * dpi / 96))
        if capsule is not None:
            rect.right=round(rect.right*capsule/268)
            corner=rect.bottom
        elif card_width:
            corner = round(50 * rect.right / card_width)
        gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
        gdi32.CreateRoundRectRgn.argtypes = [ctypes.c_int] * 6
        gdi32.CreateRoundRectRgn.restype = ctypes.c_void_p
        gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
        gdi32.DeleteObject.restype = wt.BOOL
        region = gdi32.CreateRoundRectRgn(0, 0, rect.right + 1, rect.bottom + 1, corner, corner)
        if not region:
            raise ctypes.WinError(ctypes.get_last_error())
        if not user32.SetWindowRgn(hwnd, region, True):
            gdi32.DeleteObject(region)
            raise ctypes.WinError(ctypes.get_last_error())

    def _widget_shown(self):
        # Windows may register a taskbar button during Show(), after the extended
        # style was applied. Delete that registration once immediately and once
        # after the shell has processed the show notification.
        self._remove_widget_taskbar_button()
        timer = threading.Timer(0.2, self._remove_widget_taskbar_button)
        timer.daemon = True
        timer.start()

    def _remove_widget_taskbar_button(self):
        if self.quitting or self.stop_event.is_set() or not self._widget_visible:
            return
        try:
            if self.widget.native.IsDisposed:
                return
            self._widget_before_show()
            raw_handle = self.widget.native.Handle
            hwnd = wt.HWND(raw_handle.ToInt64() if hasattr(raw_handle, "ToInt64") else int(raw_handle))
            import comtypes
            from comtypes import COMMETHOD, GUID, HRESULT, IUnknown

            class ITaskbarList(IUnknown):
                _iid_ = GUID("{56FDF342-FD6D-11D0-958A-006097C9A090}")
                _methods_ = [
                    COMMETHOD([], HRESULT, "HrInit"),
                    COMMETHOD([], HRESULT, "AddTab", (["in"], wt.HWND, "hwnd")),
                    COMMETHOD([], HRESULT, "DeleteTab", (["in"], wt.HWND, "hwnd")),
                    COMMETHOD([], HRESULT, "ActivateTab", (["in"], wt.HWND, "hwnd")),
                    COMMETHOD([], HRESULT, "SetActiveAlt", (["in"], wt.HWND, "hwnd")),
                ]

            comtypes.CoInitialize()
            try:
                taskbar = comtypes.CoCreateInstance(
                    GUID("{56FDF344-FD6D-11D0-958A-006097C9A090}"), interface=ITaskbarList)
                taskbar.HrInit()
                taskbar.DeleteTab(hwnd)
            finally:
                comtypes.CoUninitialize()
        except Exception:
            logging.getLogger("timetrace").exception("Unable to remove desktop card from taskbar")

    @staticmethod
    def _widget_exstyle(current):
        return (int(current) | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW

    @staticmethod
    def _monitor(x,y):
        class MonitorInfo(ctypes.Structure):
            _fields_=[("size",wt.DWORD),("rect",wt.RECT),("work",wt.RECT),
                      ("flags",wt.DWORD),("device",wt.WCHAR*32)]
        user=ctypes.windll.user32
        monitor=user.MonitorFromPoint
        monitor.argtypes=[wt.POINT,wt.DWORD]
        monitor.restype=wt.HANDLE
        info=MonitorInfo()
        info.size=ctypes.sizeof(info)
        handle=monitor(wt.POINT(x+190,y+129),2)
        if not user.GetMonitorInfoW(wt.HANDLE(handle),ctypes.byref(info)):
            raise OSError("无法读取显示器工作区")
        dx,dy=wt.UINT(96),wt.UINT(96)
        try:
            ctypes.windll.shcore.GetDpiForMonitor(wt.HANDLE(handle),0,ctypes.byref(dx),ctypes.byref(dy))
        except (AttributeError,OSError):
            pass
        return info.device,info.work,(dx.value or 96)/96

    @staticmethod
    def _widget_position(width=380,height=258):
        saved = settings.get("widget_position", "")
        if saved:
            try:
                x,y=(int(value) for value in saved.split(",",1))
                device,area,scale=DesktopWindow._monitor(x,y)
                logical=settings.get("widget_positions",{}).get(device)
                if logical:
                    x=area.left+round(logical[0]*scale)
                    y=area.top+round(logical[1]*scale)
                return (max(area.left,min(x,area.right-round(width*scale))),
                        max(area.top,min(y,area.bottom-round(height*scale))))
            except (TypeError, ValueError, AttributeError, OSError, IndexError):
                pass
        try:
            area = wt.RECT()
            ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(area), 0)
            return max(area.left + 16, area.right - width - 24), max(area.top + 16, area.bottom - height - 24)
        except Exception:
            return None, None

    def _widget_moved(self, x, y):
        with self._position_lock:
            if self.quitting:
                return
            self._pending_position = (int(x), int(y))
            self._position_due = time.monotonic() + 0.4
            if self._position_timer is None:
                self._schedule_position(0.4)

    def _schedule_position(self, delay):
        self._position_timer = threading.Timer(delay, self._save_position)
        self._position_timer.daemon = True
        self._position_timer.start()

    def _save_position(self, flush=False):
        with self._position_lock:
            if self._pending_position is None:
                return
            delay = self._position_due - time.monotonic()
            if not flush and delay > 0:
                self._schedule_position(delay)
                return
            if flush and self._position_timer:
                self._position_timer.cancel()
            x, y = self._pending_position
            self._pending_position = self._position_timer = None
            try:
                settings.set_value("widget_position", f"{x},{y}")
                device,area,scale=self._monitor(x,y)
                positions=dict(settings.get("widget_positions",{}))
                positions[device]=[(x-area.left)/scale,(y-area.top)/scale]
                settings.set_value("widget_positions",positions)
            except (AttributeError,OSError,ValueError):
                logging.getLogger("timetrace").debug("Card position unavailable", exc_info=True)

    def _widget_closing(self):
        if self.quitting or self.stop_event.is_set():
            return True
        self.set_widget_visible(False)
        return False

    def is_widget_visible(self):
        return self._widget_visible

    def is_widget_on_top(self):
        return self._widget_on_top


    def is_widget_click_through(self):
        return self._widget_click_through

    def set_widget_click_through(self, enabled):
        if not isinstance(enabled, bool):
            raise ValueError("无效的鼠标穿透状态")
        with self._widget_style_lock:
            if self.widget is None:
                if not settings.set_value("widget_click_through", enabled):
                    raise OSError("无法保存鼠标穿透设置")
                self._widget_click_through = enabled
                return
            previous = self._widget_click_through
            self._apply_widget_click_through(enabled)
            try:
                if not settings.set_value("widget_click_through", enabled):
                    raise OSError("无法保存鼠标穿透设置")
            except Exception:
                self._apply_widget_click_through(previous)
                raise
            self._widget_click_through = enabled
        try:
            self.widget.evaluate_js(f"window.setWidgetClickThrough({json.dumps(enabled)})")
        except Exception:
            # The initial page bridge reads the saved state if it is not loaded yet.
            logging.getLogger("timetrace").exception("Unable to update mouse pass-through hint")

    def _apply_widget_click_through(self, enabled, hwnd=None):
        """Layered + transparent routes input to windows in other processes too.

        Restore only the bits we own; preserve taskbar, topmost and any existing
        layered rendering settings. Called under _widget_style_lock.
        """
        if hwnd is None:
            raw_handle = self.widget.native.Handle
            hwnd = wt.HWND(raw_handle.ToInt64() if hasattr(raw_handle, "ToInt64") else int(raw_handle))
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int]
        user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        user32.SetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_ssize_t]
        user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
        ctypes.set_last_error(0)
        current = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
        if not current and ctypes.get_last_error():
            raise ctypes.WinError(ctypes.get_last_error())
        mask = WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE
        restore = self._widget_click_through_restore
        if restore is not None and restore[0] != hwnd.value:
            restore = None  # A recreated native handle has its own original style.
        if enabled:
            original = restore or (hwnd.value, current & mask)
            desired = current | mask
        elif restore is not None:
            desired = (current & ~mask) | restore[1]
        else:
            return
        ctypes.set_last_error(0)
        result = user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, desired)
        if not result and ctypes.get_last_error():
            raise ctypes.WinError(ctypes.get_last_error())
        # Do not call SetLayeredWindowAttributes here. WebView2 already owns the
        # transparent composition surface; applying a global layered alpha makes
        # its transparent pixels render as an opaque white sheet.
        self._widget_click_through_restore = original if enabled else None

    def is_widget_theme(self):
        return self._widget_theme

    def set_widget_theme(self, theme):
        if theme not in WIDGET_THEMES:
            raise ValueError("无效的桌面卡片主题")
        self._widget_theme = theme
        settings.set_value("widget_theme", theme)
        if self.widget is None:
            return
        try:
            self._apply_widget_material()
            self._round_current_widget()
            self.widget.evaluate_js(f"window.setWidgetTheme({json.dumps(theme)})")
        except Exception:
            logging.getLogger("timetrace").exception("Unable to update desktop card theme")

    def _round_current_widget(self):
        raw_handle = self.widget.native.Handle
        hwnd = wt.HWND(raw_handle.ToInt64() if hasattr(raw_handle, "ToInt64") else int(raw_handle))
        self._round_widget_window(hwnd, self.card_size[0] if self.card_size != (380,258) else None)

    def _apply_widget_material(self, hwnd=None):
        """Keep DWM acrylic disabled so it cannot paint outside the CSS rounded card."""
        try:
            if hwnd is None:
                raw_handle = self.widget.native.Handle
                hwnd = wt.HWND(raw_handle.ToInt64() if hasattr(raw_handle, "ToInt64") else int(raw_handle))
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            setter = user32.SetWindowCompositionAttribute
            setter.argtypes = [wt.HWND, ctypes.POINTER(_WindowCompositionAttributeData)]
            setter.restype = wt.BOOL
            policy = _AccentPolicy(0, 0, 0, 0)
            data = _WindowCompositionAttributeData(
                19, ctypes.cast(ctypes.pointer(policy), ctypes.c_void_p), ctypes.sizeof(policy))
            return bool(setter(hwnd, ctypes.byref(data)))
        except Exception:
            logging.getLogger("timetrace").exception("Unable to update desktop card material")
            return False

    def apply_card_surface(self, options):
        clear = options.get('主题') == '全透明' or options.get('custom',False)
        if getattr(self, '_clear_card', False) != clear:
            set_card_transparency(self.widget, clear)
            self._clear_card = clear

    def update_card_options(self, options):
        if self.is_widget_visible():
            self._post_script(self.widget, 'window.updateCardOptions?.(' + json.dumps(options) + ')')

    def set_widget_on_top(self, enabled):
        enabled = bool(enabled)
        self._widget_on_top = enabled
        settings.set_value("widget_on_top", enabled)
        if self.widget is None:
            return
        self._apply_widget_on_top(enabled)
        self._post_script(self.widget, "updatePin(" + json.dumps(enabled) + ")")
        timer = threading.Timer(0.2, self._remove_widget_taskbar_button)
        timer.daemon = True
        timer.start()

    def _apply_widget_on_top(self, enabled):
        """Change z-order directly so the WebView bridge never waits on the UI thread."""
        raw_handle = self.widget.native.Handle
        hwnd = wt.HWND(raw_handle.ToInt64() if hasattr(raw_handle, "ToInt64") else int(raw_handle))
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int,
                                        ctypes.c_int, ctypes.c_int, wt.UINT]
        user32.SetWindowPos.restype = wt.BOOL
        insert_after = wt.HWND(HWND_TOPMOST if enabled else HWND_NOTOPMOST)
        if not user32.SetWindowPos(
                hwnd, insert_after, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE):
            raise ctypes.WinError(ctypes.get_last_error())

    @staticmethod
    def _hide_view(window):
        # Hide the child while its form is still visible so WebView2 receives
        # the visibility transition before the WinForms parent is hidden.
        try:
            from System import Action
            native = window.native
            native.Invoke(Action(lambda: native.webview.Hide()))
        except Exception:
            logging.getLogger("timetrace").debug("Child hide unavailable", exc_info=True)
        window.hide()
        # Restore the child's local visibility flag while its parent is hidden.
        # This also covers native Show() calls that bypass DesktopWindow.show.
        try:
            native.Invoke(Action(lambda: native.webview.Show()))
        except Exception:
            logging.getLogger("timetrace").debug("Child visibility reset unavailable", exc_info=True)

    @staticmethod
    def _manage_sleep(window, native, visible):
        """Run only on the UI thread. Never block a close event on WebView2."""
        try:
            timer = getattr(window, '_tt_sleep_timer', None)
            if timer is not None:
                timer.Stop()
                timer.Dispose()
                window._tt_sleep_timer = None
            core = native.webview.CoreWebView2
            if visible:
                native.webview.Show()
                core.Resume()
                return
            from System.Windows.Forms import Timer
            timer = Timer()
            timer.Interval = 12000

            def suspend(sender, event):
                if window._tt_sleep_timer is not timer:
                    return
                window._tt_sleep_timer = None
                timer.Stop()
                timer.Dispose()
                if native.IsDisposed or native.Disposing or native.Visible or getattr(window, '_tt_keep_awake', False):
                    return
                try:
                    task = core.TrySuspendAsync()
                    if task.IsFaulted:
                        logging.getLogger('timetrace').debug('Suspension skipped: %s',task.Exception)
                except Exception:
                    logging.getLogger("timetrace").debug("WebView suspension unavailable", exc_info=True)

            timer.Tick += suspend
            window._tt_sleep_timer = timer
            timer.Start()
        except Exception:
            logging.getLogger("timetrace").debug("WebView sleep policy unavailable", exc_info=True)

    @staticmethod
    def _send_visibility(window, visible):
        DesktopWindow._post_script(window, "window.hostVisibility?.(" + json.dumps(visible) + ")", visible)

    @staticmethod
    def _post_script(window, script, visible=None):
        if window is None or not window.events.loaded.is_set():
            return
        # FormClosing is synchronous on the same WinForms thread that runs
        # WebView2 script completion callbacks. pywebview.run_js waits for
        # that callback even when its return value is unused.
        native = window.native


        def notify():
            if native.IsDisposed or native.Disposing:
                return
            if visible is not None:
                DesktopWindow._manage_sleep(window, native, visible)
            try:
                native.webview.ExecuteScriptAsync(script)
            except Exception:
                logging.getLogger("timetrace").debug("Visibility notification failed", exc_info=True)
            if visible is None:
                return
            try:
                from Microsoft.Web.WebView2.Core import CoreWebView2MemoryUsageTargetLevel as Target
                core = native.webview.CoreWebView2
                core.MemoryUsageTargetLevel = Target.Normal if visible else Target.Low
            except Exception:
                logging.getLogger("timetrace").debug("WebView memory policy unavailable", exc_info=True)

        try:
            from System import Action
            native.BeginInvoke(Action(notify))
        except Exception:
            logging.getLogger("timetrace").debug("Native window unavailable", exc_info=True)

    def _widget_loaded(self):
        if not self._widget_visible:
            self._send_visibility(self.widget,False)

    def set_widget_visible(self, visible):
        visible = bool(visible)
        if visible and self.widget is None:
            with self._widget_create_lock:
                if self.quitting or self.stop_event.is_set():
                    return
                if self.widget is None:
                    self._create_widget()
        self._widget_visible = visible
        settings.set_value("widget_visible", visible)
        if self.widget is None:
            return
        if visible:
            self.widget.show()
            timer = threading.Timer(0.2, self._remove_widget_taskbar_button)
            timer.daemon = True
            timer.start()
        else:
            self._hide_view(self.widget)
        self._send_visibility(self.widget,visible)

    def _minimized(self):
        self.minimized = True
        self._send_visibility(self.window,False)

    def _restored(self):
        self.minimized = False
        self._send_visibility(self.window,True)

    def _closing(self):
        if self.quitting or self.stop_event.is_set():
            return True
        self._hide_view(self.window)
        self._send_visibility(self.window,False)
        return False

    def _loaded(self):
        if not hasattr(self, '_power_hook'):
            try:
                import clr
                clr.AddReference("System")
                from Microsoft.Win32 import SystemEvents, PowerModes
                import write_buffer
                def on_power(sender, event):
                    if event.Mode == PowerModes.Suspend:
                        write_buffer.suspend_flush()
                def reposition(sender,event):
                    if self.widget and self.is_widget_visible():
                        x,y=self._widget_position(*self.card_size)
                        if x is not None:
                            self.widget.move(x,y)
                SystemEvents.DisplaySettingsChanged += reposition
                self._on_display=reposition
                SystemEvents.PowerModeChanged += on_power
                self._power_hook = on_power
            except (ImportError, AttributeError, OSError, RuntimeError):
                self._power_hook = None
        self.ready.set()
        # Some WebView2/WinForms startup paths briefly show a window while the
        # renderer initializes. Reassert background startup after navigation.
        if self._startup_hidden:
            self.window.hide()
            self._send_visibility(self.window,False)
            try:
                ctypes.windll.kernel32.UnregisterApplicationRestart()
            except Exception:
                pass
        if self.pending_view:
            view, self.pending_view = self.pending_view, None
            self.show(view)

    @staticmethod
    def _colorref(hex_color):
        """Convert #RRGGBB to the COLORREF layout used by DWM."""
        value = int(hex_color.lstrip("#"), 16)
        red, green, blue = (value >> 16) & 0xFF, (value >> 8) & 0xFF, value & 0xFF
        return red | (green << 8) | (blue << 16)

    def set_titlebar_theme(self, dark):
        """Keep the native Windows caption in step with the web UI theme."""
        if getattr(self, "_titlebar_dark", None) is dark:
            return True
        try:
            native = self.window.native
            raw_handle = native.Handle
            hwnd = wt.HWND(raw_handle.ToInt64() if hasattr(raw_handle, "ToInt64") else int(raw_handle))
            dwm = ctypes.WinDLL("dwmapi", use_last_error=True)
            dwm.DwmSetWindowAttribute.argtypes = [wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD]
            dwm.DwmSetWindowAttribute.restype = ctypes.c_long

            enabled = ctypes.c_int(1 if dark else 0)
            result = dwm.DwmSetWindowAttribute(
                hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(enabled), ctypes.sizeof(enabled))
            if result != 0:  # Compatibility value used by older Windows 10 builds.
                result = dwm.DwmSetWindowAttribute(hwnd, 19, ctypes.byref(enabled), ctypes.sizeof(enabled))

            default = ctypes.c_uint(DWMWA_COLOR_DEFAULT)
            caption = ctypes.c_uint(self._colorref("#171B20")) if dark else default
            border = ctypes.c_uint(self._colorref("#303741")) if dark else default
            text = ctypes.c_uint(self._colorref("#E8EBF0")) if dark else default
            for attribute, color in ((DWMWA_CAPTION_COLOR, caption),
                                     (DWMWA_BORDER_COLOR, border),
                                     (DWMWA_TEXT_COLOR, text)):
                dwm.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(color), ctypes.sizeof(color))
            self._titlebar_dark = dark
            return result == 0
        except Exception:
            logging.getLogger("timetrace").exception("Unable to update native title bar theme")
            return False

    def show(self, view=None):
        if view is not None and view not in VIEWS:
            raise ValueError("Unknown view")
        self._startup_hidden = False
        if not self.ready.is_set():
            self.pending_view = view or "today"
            # WebView2 may defer navigation while the initial window is hidden.
            # Showing must not depend on the page's loaded event.
            self.window.show()
            return
        self.window.show()
        if self.minimized:
            self.window.restore()
        else:
            self._send_visibility(self.window,True)
        if view:
            self.window.evaluate_js("window.openWork('番茄钟')" if view=='work' else f"showView({json.dumps(view)})")

    def _listen(self):
        while not self.stop_event.is_set():
            if self.api.WaitForSingleObject(self.activation_handle, 500) == 0:
                try:
                    self.show()
                except Exception:
                    logging.getLogger("timetrace").exception("Unable to activate window")

    def show_pomodoro(self):
        if self.quitting:
            return
        if self.pomodoro is None:
            x,y=18,110
            try:
                px,py=map(int,settings.get('pomodoro_position','').split(','))
                _,area,scale=self._monitor(px,py)
                x=max(area.left,min(px,area.right-round(268*scale)))
                y=max(area.top,min(py,area.bottom-round(54*scale)))
            except (TypeError,ValueError,OSError):
                pass
            self.pomodoro=self.webview.create_window(
                'TimeTrace · Pomodoro',self.url+'/pomodoro.html',js_api=PomodoroAPI(self),
                width=268,height=54,min_size=(268,54),x=x,y=y,
                # DWM's default shadow draws a rectangular frame beyond the capsule region.
                resizable=False,frameless=True,easy_drag=False,on_top=True,shadow=False,
                hidden=True,transparent=True,background_color='#000000',text_select=False)
            self.pomodoro.events.closing += self._pomodoro_closing
            self.pomodoro.events.shown += self._style_pomodoro
            self.pomodoro.events.moved += self._timer_moved
        self._pomo_revision+=1
        self._pomo_width=144
        self.pomodoro.show()
        set_card_transparency(self.pomodoro,True)
        self._style_pomodoro()
        lang=json.dumps(settings.get('language','zh-CN'))
        self._post_script(self.pomodoro,'window.ttLanguage==='+lang+'?window.wakeTimer?.():location.reload()',True)

    def _style_pomodoro(self):
        handle=self.pomodoro.native.Handle
        hwnd=wt.HWND(handle.ToInt64() if hasattr(handle,'ToInt64') else int(handle))
        self._round_widget_window(hwnd,capsule=self._pomo_width)

    def _timer_moved(self,x,y):
        if self.quitting or x<=-30000 or y<=-30000:
            return
        if self._pomo_move:
            self._pomo_move.cancel()
        self._pomo_move=threading.Timer(.35,settings.set_value,args=('pomodoro_position',f'{int(x)},{int(y)}'))
        self._pomo_move.daemon=True
        self._pomo_move.start()

    def _animate_timer(self,opened):
        # Clip the native hit area too, so the collapsed tail passes desktop clicks through.
        self._pomo_revision+=1
        rev=self._pomo_revision
        start=self._pomo_width
        target=268 if opened else 144
        if target==start:
            return
        # The compositor draws the antialiased edge. Only shrink the hit region
        # after the CSS transition so the native clip never cuts into the curve.
        if not opened:
            time.sleep(.21)
        if rev==self._pomo_revision and not self.quitting:
            self._pomo_width=target
            self._style_pomodoro()

    def hide_pomodoro(self):
        if self.pomodoro and not self.quitting:
            self._post_script(self.pomodoro,'window.sleepTimer?.()',False)
            self._hide_view(self.pomodoro)

    def _pomodoro_closing(self):
        if self.quitting or self.stop_event.is_set():
            return True
        self.hide_pomodoro()
        return False

    def run(self):
        self.listener = threading.Thread(target=self._listen, daemon=True)
        self.listener.start()
        self.webview.settings["ALLOW_FILE_URLS"] = False
        self.webview.start(gui="edgechromium", private_mode=False,
                           storage_path=os.path.join(paths.data_dir(), "webview"),
                           icon=os.path.join(paths.resource_dir(), "icon.ico"))

    def quit(self):
        self.quitting = True
        if getattr(self,"goal_popup",None):
            self.goal_popup.destroy()
        if getattr(self,"reminder",None):
            self.reminder.destroy()
        if getattr(self,"pomodoro",None):
            self.pomodoro.destroy()
        if getattr(self, "widget", None):
            self.widget.destroy()
        self.window.destroy()

    def close(self):
        if getattr(self,'_power_hook',None):
            from Microsoft.Win32 import SystemEvents
            SystemEvents.PowerModeChanged -= self._power_hook
            self._power_hook = None
        self._save_position(flush=True)
        if self.listener:
            self.listener.join(timeout=2)
        if self.activation_handle:
            self.api.CloseHandle(self.activation_handle)
            self.activation_handle = None
