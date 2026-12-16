"""Local break prompts. The tracker alone determines whether a break counts."""
import ctypes
from ctypes import wintypes as wt
import json
import threading
import time
import settings

SIZES = {'pill': (590, 82), 'toast': (366, 176), 'center': (400, 348), 'timer': (244, 56)}


class BreakAPI:
    def __init__(self, controller):
        self._controller = controller

    def choose(self, revision, action):
        return self._controller.choose(revision, action)


class Reminder:
    def __init__(self, owner):
        self.owner = owner
        self.window = None
        self.lock = threading.RLock()
        self.revision = 0
        self.visible = False
        self.preview = False
        self.until = 0
        self.timer = False

    def _prepare(self):
        native = self.window.native
        self.owner._guard_card_style(native, None, self)
        user = ctypes.windll.user32
        h = wt.HWND(native.Handle.ToInt64())
        user.SetWindowLongW(h, -20, self.owner._widget_exstyle(user.GetWindowLongW(h, -20)))

    def _closing(self):
        if self.owner.quitting or self.owner.stop_event.is_set():
            return True
        self._hide()
        return False

    def _display(self, skin, minutes, duration):
        width, height = SIZES[skin]
        point = wt.POINT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(point))
        _, area, scale = self.owner._monitor(point.x-190, point.y-129)
        w, h = round(width*scale), round(height*scale)
        x = (area.right+area.left-w)//2
        y = area.top+round(16*scale)
        if skin == 'toast':
            x, y = area.right-w-round(14*scale), area.bottom-h-round(14*scale)
        elif skin == 'center':
            y = (area.bottom+area.top-h)//2
        if self.window is None:
            self.window = self.owner.webview.create_window(
                'TimeTrace · Break', self.owner.url+'/break.html', js_api=BreakAPI(self),
                width=width, height=height, min_size=(180,48), x=x, y=y,
                resizable=False, frameless=True, easy_drag=False, on_top=True,
                shadow=False, hidden=True, background_color='#ffffff', text_select=False)
            self.window.events.closing += self._closing
        win = self.window
        if not win.events.loaded.wait(6):
            raise RuntimeError('Break reminder did not load')
        if not hasattr(self, '_card_style_proc'):
            # A dynamically created WebView can finish before handlers attach.
            from System import Action
            win.native.Invoke(Action(self._prepare))
        self.revision += 1
        payload = dict(revision=self.revision, skin=skin, minutes=minutes, duration=duration,
                       preview=self.preview, en=settings.get('language')=='en')
        # The monitor work area is physical. pywebview.move would scale it
        # twice on high-DPI screens and activate the reminder during typing.
        hwnd = wt.HWND(win.native.Handle.ToInt64())
        user = ctypes.windll.user32
        if not user.SetWindowPos(hwnd, wt.HWND(-1), x, y, w, h, 0x10):
            raise ctypes.WinError()
        win.evaluate_js('render('+json.dumps(payload)+')')
        self.owner._round_widget_window(wt.HWND(win.native.Handle.ToInt64()),
            card_width=width, capsule=268 if skin in ('pill','timer') else None)
        user.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
        self.visible = True

    def show(self, minutes, preview=False, skin=None):
        with self.lock:
            if self.owner.quitting or (preview and self.visible and not self.preview):
                return False
            self.preview = preview
            if not preview:
                self.until = 0
            self.timer = False
            self.duration = int(settings.get('sedentary_break_minutes',5))*60
            skin = skin or settings.get('sedentary_skin','pill')
            self._display(skin if skin in ('pill','toast','center') else 'pill', minutes, self.duration)
            return True

    def choose(self, revision, action):
        with self.lock:
            if revision != self.revision or not self.visible:
                return
            if action == 'start' and not self.timer:
                self.timer = True
                if not self.preview:
                    self.until = time.monotonic()+self.duration
                self._display('timer',0,10 if self.preview else self.duration)
                return
            if action in ('5','10','15') and not self.preview and not self.timer:
                self.until = time.monotonic()+int(action)*60
            self._hide()

    def _hide(self):
        if self.visible:
            self.visible = False
            ctypes.windll.user32.ShowWindow(wt.HWND(self.window.native.Handle.ToInt64()), 0)

    def due(self, now, reset, normal):
        with self.lock:
            if reset:
                self.until = 0
                if not self.preview:
                    self._hide()
                return False
            return now >= self.until if self.until else normal

    def destroy(self):
        if self.window:
            self.window.destroy()
