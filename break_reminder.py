"""Local break prompts. The tracker alone determines whether a break counts."""
import ctypes
from ctypes import wintypes as wt
import json
import threading
import time
import settings

SIZES = {'pill': (590, 82), 'toast': (366, 176), 'center': (400, 348), 'timer': (244, 56)}


class PopupAPI:
    def __init__(self, controller):
        self._controller = controller

    def choose(self, revision, action):
        return self._controller.choose(revision, action)


class Popup:
    page = 'break'
    sizes = SIZES

    def __init__(self, owner):
        self.owner = owner
        self.window = None
        self.lock = threading.RLock()
        self.revision = 0
        self.visible = False
        self.preview = False
        self._timer_origin = None
        self._timer_position = None
        self._retire = None

    def _prepare(self):
        native = self.window.native
        self.owner._guard_card_style(native, None, self)
        user = ctypes.windll.user32
        h = wt.HWND(native.Handle.ToInt64())
        user.SetWindowLongW(h, -20, self.owner._widget_exstyle(user.GetWindowLongW(h, -20)))
        if self.page == 'break':
            self._watch_prompt(native, h)

    def _watch_prompt(self, native, hwnd):
        """Run on the form thread, including when this form is reused."""
        from System.Windows.Forms import Timer
        from desktop_window import WS_EX_TOPMOST, HWND_TOPMOST, SWP_NOMOVE, SWP_NOSIZE, SWP_NOACTIVATE
        user = ctypes.WinDLL('user32')
        user.WindowFromPoint.argtypes = [wt.POINT]
        user.WindowFromPoint.restype = wt.HWND
        user.GetAncestor.argtypes = [wt.HWND, wt.UINT]
        user.GetAncestor.restype = wt.HWND
        timer = Timer()
        timer.Interval = 350
        window = self.window
        checked_revision = None

        def check(sender, event):
            nonlocal checked_revision
            # Never show a dismissed prompt or raise the draggable countdown.
            if (self.owner.quitting or self.window is not window or not self.visible
                    or self.timer or not user.IsWindowVisible(hwnd)):
                return
            revision = self.revision
            if user.IsIconic(hwnd):
                user.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
            rect = wt.RECT()
            if not user.GetWindowRect(hwnd, ctypes.byref(rect)):
                return
            # Reassert after the first native show/layout. A topmost flag alone
            # doesn't tell whether another pinned window covers the buttons.
            if checked_revision == revision and user.GetWindowLongW(hwnd, -20) & WS_EX_TOPMOST:
                width, height = rect.right-rect.left, rect.bottom-rect.top
                for x, y in ((2,2), (2,3), (1,3), (3,3), (2,1), (1,2), (3,2)):
                    point = wt.POINT(rect.left+width*x//4, rect.top+height*y//4)
                    above = user.WindowFromPoint(point)
                    if above and user.GetAncestor(above, 2) != hwnd.value:  # GA_ROOT
                        break
                else:
                    return
            if user.SetWindowPos(hwnd, wt.HWND(HWND_TOPMOST), 0, 0, 0, 0,
                                 SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE):
                checked_revision = revision

        timer.Tick += check
        native.Disposed += lambda sender, event: timer.Dispose()
        timer.Start()

    def _closing(self):
        if self.owner.quitting or self.owner.stop_event.is_set():
            return True
        self._hide()
        return False

    def _remember_timer(self):
        if self.visible and self._timer_origin is not None:
            rect = wt.RECT()
            hwnd = wt.HWND(self.window.native.Handle.ToInt64())
            if ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                position = rect.left, rect.top
                if position != self._timer_origin:
                    self._timer_position = position

    def _display(self, skin, **content):
        if self._retire:
            self._retire.cancel()
            self._retire = None
        self._remember_timer()
        self._timer_origin = None
        width, height = self.sizes[skin]
        point = wt.POINT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(point))
        _, area, scale = self.owner._monitor(point.x-190, point.y-129)
        saved = self._timer_position if skin == 'timer' else None
        if saved:
            _, area, scale = self.owner._monitor(saved[0]-190, saved[1]-129)
        w, h = round(width*scale), round(height*scale)
        x = (area.right+area.left-w)//2
        y = area.top+round(16*scale)
        if skin in ('toast','ring'):
            x, y = area.right-w-round(14*scale), area.bottom-h-round(14*scale)
        elif skin == 'center':
            y = (area.bottom+area.top-h)//2
        if skin == 'timer':
            if saved:
                x = max(area.left, min(saved[0], area.right-w))
                y = max(area.top, min(saved[1], area.bottom-h))
            self._timer_origin = x, y
        if self.window is None:
            self.window = self.owner.webview.create_window(
                'TimeTrace · '+self.page.title(), self.owner.url+'/'+self.page+'.html', js_api=PopupAPI(self),
                width=width, height=height, min_size=(180,48), x=x, y=y,
                resizable=False, frameless=True, easy_drag=False, on_top=True, focus=self.page!='break',
                shadow=False, hidden=True, transparent=self.page=='break',
                background_color='#000000' if self.page=='break' else '#ffffff', text_select=False)
            self.window.events.closing += self._closing
            self.window._tt_keep_awake = True  # Retired after a short reuse period.
        win = self.window
        if not win.events.loaded.wait(6):
            raise RuntimeError('Break reminder did not load')
        if not hasattr(self, '_card_style_proc'):
            # A dynamically created WebView can finish before handlers attach.
            from System import Action
            win.native.Invoke(Action(self._prepare))
            if self.page == 'break':
                from desktop_window import set_card_transparency
                set_card_transparency(win, True)
        self.revision += 1
        payload = dict(revision=self.revision, skin=skin, **content,
                       preview=self.preview, en=settings.get('language')=='en')
        # The monitor work area is physical. pywebview.move would scale it
        # twice on high-DPI screens and activate the reminder during typing.
        hwnd = wt.HWND(win.native.Handle.ToInt64())
        user = ctypes.windll.user32
        if not user.SetWindowPos(hwnd, wt.HWND(-1), x, y, w, h, 0x10):
            raise ctypes.WinError()
        win.evaluate_js('render('+json.dumps(payload)+')')
        if skin == 'timer':
            # The reused prompt has a hard-edged GDI region. Clear it so
            # WebView2 can composite the timer's antialiased outline.
            if not user.SetWindowRgn(hwnd, None, True):
                raise ctypes.WinError()
        else:
            self.owner._round_widget_window(hwnd, card_width=width,
                                            capsule=268 if skin == 'pill' else None)
        self.owner._post_script(win, 'void 0', True)
        user.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE restores the WinForms window.
        if self.page == 'break' and skin != 'timer':
            from desktop_window import HWND_TOPMOST, SWP_NOACTIVATE
            # Reapply monitor coordinates after Windows restores the hidden form.
            if not user.SetWindowPos(hwnd, wt.HWND(HWND_TOPMOST), x, y, w, h, SWP_NOACTIVATE):
                raise ctypes.WinError()
        self.visible = True

    def _hide(self):
        if self.visible:
            self._remember_timer()
            self.visible = False
            # Ignore a delayed hide if the reusable window has already been rendered again.
            self.owner._post_script(self.window, f'window.sleepPopup?.({self.revision})', False)
            ctypes.windll.user32.ShowWindow(wt.HWND(self.window.native.Handle.ToInt64()), 0)

            self._retire = threading.Timer(12, self._release_hidden, args=(self.revision,))
            self._retire.daemon = True
            self._retire.start()

    def _release_hidden(self, revision):
        with self.lock:
            if self.visible or self.revision != revision or self.window is None or self.owner.quitting:
                return
            win = self.window
            win.events.closing -= self._closing
            # Keep the native subclass callback alive until WM_NCDESTROY.
            win._tt_guard = getattr(self, '_card_style_proc', None)
            self.window = None
            self._retire = None
            if hasattr(self, '_card_style_proc'):
                del self._card_style_proc
        win.destroy()

    def destroy(self):
        if self._retire:
            self._retire.cancel()
        if self.window:
            self.window.destroy()


class Reminder(Popup):
    def __init__(self, owner):
        super().__init__(owner)
        self.until = 0
        self.timer = False
        self.timer_end = 0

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
            self._display(skin if skin in ('pill','toast','center') else 'pill', minutes=minutes, duration=self.duration)
            return True

    def start_break(self):
        with self.lock:
            if self.owner.quitting:
                return
            now = time.monotonic()
            if self.timer_end <= now:
                self.timer_end = now + int(settings.get('sedentary_break_minutes',5))*60
            self.preview = False
            self.timer = True
            self.until = self.timer_end
            self._display('timer', minutes=0, duration=max(1, round(self.timer_end-now)))

    def choose(self, revision, action):
        with self.lock:
            if revision != self.revision or not self.visible:
                return
            if action == 'start' and not self.timer:
                self.timer = True
                if not self.preview:
                    return self.start_break()
                self._display('timer',minutes=0,duration=10)
                return
            if action in ('5','10','15') and not self.preview and not self.timer:
                self.until = time.monotonic()+int(action)*60
            self._hide()

    def due(self, now, reset, normal, enabled=True):
        with self.lock:
            if not enabled and self.timer_end > now and not reset:
                return False
            if reset or not enabled:
                self.timer_end = 0
                self.until = 0
                if not self.preview:
                    self._hide()
                return False
            if self.timer_end and now >= self.timer_end:
                self.timer_end = self.until = 0
            return now >= self.until if self.until else normal


class GoalReminder(Popup):
    page = 'goal'
    sizes = {'pill': (468, 78), 'toast': (370, 152), 'ring': (416, 178)}

    def show(self, category, used, limit, skin=None, preview=False):
        import categories
        import localization
        with self.lock:
            if self.owner.quitting or (self.visible and not self.preview):
                return False
            skin = skin or settings.get('goal_skin','ring')
            if skin not in self.sizes:
                skin = 'ring'
            if self.owner.reminder.visible and not preview:
                return False
            self.preview = preview
            self.category = category
            label = localization.label(category) if category in categories.DEFAULTS else category
            self._display(skin, category=label, used=used, limit=limit)
            return True

    def choose(self, revision, action):
        with self.lock:
            if revision != self.revision or not self.visible:
                return
            self._hide()
            category = None if self.preview else self.category
        if action == 'edit':
            self.owner.show()
            self.owner.window.evaluate_js('window.editDailyGoal('+json.dumps(category)+')')
