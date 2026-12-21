"""Native WebView2 coverage of stage four, no personal data."""
import time
started=time.perf_counter()
from pathlib import Path
import json,threading,traceback,sys,sqlite3,tempfile
from datetime import datetime,timedelta
from http.server import ThreadingHTTPServer
from urllib.parse import urlsplit
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import paths
folder=Path(tempfile.mkdtemp(prefix='stage4-ui-',dir=root/'tests'/'artifacts'))
paths.data_dir=lambda:str(folder)
print(folder,flush=True)
import dashboard,tracker,desktop_window,settings,ledger,performance
settings.set_value('widget_visible',False)
desktop_window.EVENT_NAME='Local\\TimeTrace-stage4-test'
today=datetime.now().replace(hour=0,minute=0,second=0,microsecond=0)
date=today.date().isoformat()
old=(today-timedelta(days=1)).date().isoformat()
stamp=int(today.timestamp()*1000)
db=tracker.init_db()
with db:
    db.executemany("INSERT INTO activity(start_ts,end_ts,active_ms,app,title,domain,url) VALUES(?,?,?,?,?,?,?)",
                   ((stamp+i*8000,stamp+i*8000+5000,4000,'editor.exe',f'sample {i}','example.test','https://example.test/a')
                    for i in range(100)))
db.close()
import snapshots
from unittest.mock import patch
remote=folder/'device'
remote.mkdir()
with sqlite3.connect(remote/'activity.db') as demo:
    demo.execute("CREATE TABLE activity(id INTEGER PRIMARY KEY,start_ts INTEGER,end_ts INTEGER,active_ms INTEGER,app TEXT,title TEXT,url TEXT,domain TEXT,is_browser INTEGER)")
    ledger.initialize(demo)
    for delta in [0,3600000]:
        demo.execute("INSERT INTO activity VALUES(NULL,?,?,5000,'demo.exe','外部样本','','',0)",(stamp+delta,stamp+delta+5000))
demo.close()
backup=snapshots.backup(remote,folder/'snapshots')['path']
requests=[]
class Handler(dashboard._Handler):
    def _send(self,code,content,ctype='text/html; charset=utf-8'):
        requests.append([urlsplit(self.path).path,code,len(content.encode() if isinstance(content,str) else content)])
        return super()._send(code,content,ctype)
server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
threading.Thread(target=server.serve_forever,daemon=True).start()
stop=threading.Event()
owner=desktop_window.DesktopWindow(f'http://127.0.0.1:{server.server_port}',stop,lambda _:None,lambda:False,lambda _:None)
report={'count':100,'date':date,'requests':requests}
def work_mode():
    from contextlib import closing
    with closing(sqlite3.connect(dashboard.DB_PATH)) as db:
        return ledger.config(db).get('widget_mode')


def checks():
    try:
        assert owner.ready.wait(40)
        js=owner.window.evaluate_js
        def wait(cond,seconds=6):
            until=time.monotonic()+seconds
            while time.monotonic()<until:
                if js('Boolean('+cond+')'):return
                time.sleep(.04)
            raise AssertionError((cond,js("[document.getElementById('toast').textContent,document.querySelector('dialog')?.textContent.slice(0,100)]"),requests[-5:]))
        wait("window.pywebview?.api && lastData && document.getElementById('mode-fold')")
        wait("window.openWork")
        def click(css):
            wait(f'document.querySelector({json.dumps(css)})')
            js(f'document.querySelector({json.dumps(css)}).click()')
        def enter(selector,value):
            wait(f'document.querySelector({json.dumps(selector)})')
            js(f'document.querySelector({json.dumps(selector)}).value={json.dumps(value)}')
        def yes():
            js("window.previousDialog=document.querySelector('dialog[open]')")
            click("dialog[open] button[value=yes]")
            wait("!window.previousDialog?.isConnected")
        assert js("!!document.querySelector('[data-view=work]')")
        click('[data-view=calendar]')
        wait("!document.getElementById('rv-story').hidden && document.getElementById('rv-grid').hidden")
        click('[data-view=settings]')
        click('.pref-nav [aria-controls=card-controls]')
        wait("document.querySelector('#card-controls')?.offsetWidth")
        click('.pref-nav button:first-child')
        from unittest.mock import patch
        with patch('updater.latest',return_value=dict(version='9.0.0',digest='demo',size=1048576,notes='<b>demo</b>')):
            click('#update-check')
            wait("document.querySelector('#update-install').offsetWidth")
            assert js("document.querySelector('#update-notes').textContent==='<b>demo</b>' && !document.querySelector('#update-notes b')")
            click('#update-skip')
            wait("document.querySelector('#update-status').textContent.includes('跳过')")
            click('#update-check')
            wait("document.querySelector('#update-install').offsetWidth")
            click('#update-skip')
            wait("document.querySelector('#update-skip').hidden")
        click('[data-view=work]')
        wait("document.querySelector('[data-view=work]').classList.contains('active')")
        wait("document.querySelector('#work-min')")
        assert not js("document.querySelector('#wk-tabs,#wk-more,#wk-name')")
        for n in (15,45,60,25):
            click(f'[data-do=preset][data-ref="{n}"]')
            assert js("document.querySelector('#work-min').value")==str(n)
        wait("document.querySelector('#wk-clock').textContent==='25:00' && document.querySelectorAll('#focus-bars>div').length===24")
        click('.pomo-actions [popovertarget]')
        wait("document.querySelector('#pomo-options:popover-open')")
        click('#pomo-card')
        wait("document.querySelector('#pomo-card').checked")
        click('[popovertargetaction=hide]')
        click('[data-ref=开始]')
        wait("document.querySelector('#pomo-show')",15)
        assert owner.pomodoro.events.loaded.wait(10)
        assert not owner.pomodoro.shadow
        pop=owner.pomodoro.evaluate_js
        def until(check):
            for _ in range(100):
                if check():return
                time.sleep(.1)
            raise AssertionError(pop("document.body.innerText"))
        until(lambda:pop("!!data?.running"))
        assert pop("screenX>=0 && screenX<100 && document.body.scrollHeight<=innerHeight")
        pop("document.dispatchEvent(new MouseEvent('mouseleave'))")
        until(lambda:owner._pomo_width==144)
        def tail_visible():
            import ctypes as c
            from ctypes import wintypes as w
            gdi,user=c.windll.gdi32,c.windll.user32
            hwnd=w.HWND(owner.pomodoro.native.Handle.ToInt64())
            rect=w.RECT()
            assert user.GetClientRect(hwnd,c.byref(rect))
            gdi.CreateRectRgn.restype=c.c_void_p
            region=c.c_void_p(gdi.CreateRectRgn(0,0,0,0))
            try:
                assert user.GetWindowRgn(hwnd,region)>0
                return bool(gdi.PtInRegion(region,rect.right*3//4,rect.bottom//2))
            finally:
                gdi.DeleteObject(region)
        until(lambda:not tail_visible())
        assert not pop("el('kind').title")
        pop("document.dispatchEvent(new MouseEvent('mouseenter'))")
        until(lambda:owner._pomo_width==268)
        until(tail_visible)
        assert pop("el('hide').getBoundingClientRect().right<=innerWidth && !!el('arc')")
        def theme(value):
            js("var menu=document.querySelector('#pomo-theme');menu.value='"+value+"';menu.dispatchEvent(new Event('change'))")
            until(lambda:pop("document.body.dataset.theme")==value)
        theme('white')
        js("document.querySelector('#pomo-lock').click()")
        until(lambda:not pop("el('kind').classList.contains('pywebview-drag-region')"))
        assert settings.get('pomodoro_locked') and settings.get('pomodoro_theme')=='white'
        def drag():
            pop('''el("kind").dispatchEvent(new MouseEvent("mousedown",{bubbles:true,clientX:30,clientY:20}));
                window.dispatchEvent(new MouseEvent("mousemove",{screenX:230,screenY:240}));
                window.dispatchEvent(new MouseEvent("mouseup"))''')
            time.sleep(.5)
        start=owner.pomodoro.native.Left
        drag()
        assert owner.pomodoro.native.Left==start
        stored=settings.load_settings()
        assert stored['pomodoro_locked'] and stored['pomodoro_theme']=='white'
        theme('blue')
        js("document.querySelector('#pomo-lock').click()")
        until(lambda:pop("el('kind').classList.contains('pywebview-drag-region')"))
        drag()
        until(lambda:owner.pomodoro.native.Left!=start)
        assert settings.load_settings()['pomodoro_theme']=='blue'
        pop("el('toggle').click()")
        until(lambda:pop("data.running===false"))
        pop("el('edit').click();document.dispatchEvent(new MouseEvent('mouseleave'))")
        time.sleep(.5)
        assert tail_visible()
        pop("el('minutes').value=7;el('save').click()")
        until(lambda:pop("!data.running && data.left===420000"))
        pop("el('toggle').click()")
        until(lambda:pop("data.running"))
        pop("el('hide').click()")
        until(lambda:not owner.pomodoro.native.Visible)
        click('#pomo-show')
        until(lambda:owner.pomodoro.native.Visible and pop("!!data?.running"))
        click('[data-ref=暂停]')
        wait("document.querySelector('[data-ref=继续]')")
        click('[data-ref=结束]')
        wait("document.getElementById('work-min')")
        until(lambda:not owner.pomodoro.native.Visible)
        click('[data-do=mode][data-ref="2"]')
        wait("document.querySelector('#wk-clock').textContent==='15:00'")
        click('[data-do=mode][data-ref="1"]')
        wait("document.querySelector('#wk-clock').textContent==='05:00'")
        click('[data-ref=休息]')
        until(lambda:owner.pomodoro.native.Visible and pop("data?.kind==='休息'"))
        pop("el('edit').click();el('minutes').value=3;el('save').click()")
        until(lambda:pop("data.running && data.left===180000"))
        click('[data-ref=结束]')
        until(lambda:not owner.pomodoro.native.Visible)
        import app,work
        from unittest.mock import Mock
        with patch.object(app,'desktop',owner),patch.object(app,'stop_event',stop):
            app.start_focus(15)(Mock())
            until(lambda:pop("data?.kind==='开始'"))
            with sqlite3.connect(dashboard.DB_PATH) as conn:
                message=work.heartbeat(conn,ledger.now()+901000,False)
            app.round_notice(Mock(),message)
            until(lambda:pop("!el('done').hidden"))
            pop("el('rest-now').click()")
            until(lambda:pop("data?.kind==='休息' && data.left===300000"))
            wait("document.querySelector('[data-ref=结束]')")
            click('[data-ref=结束]')
            until(lambda:not owner.pomodoro.native.Visible)
        assert settings.get('pomodoro_card')
        click('[data-view=settings]')
        wait("currentView==='settings'")
        js("openWork('补录')")
        click('#wk-add')
        enter('dialog #from',old+'T14:00')
        enter('dialog #to',old+'T14:45')
        yes()
        wait("document.querySelector('dialog')?.textContent.includes('45 分')")
        yes()
        wait("document.querySelector('#wk-add')")
        js("dateInput.value="+json.dumps(old)+";dateInput.onchange()")
        wait("document.querySelector('[data-do=offline]')")
        click('[data-do=offline]')
        yes()
        wait("!document.querySelector('[data-do=offline]')")
        click('[data-view=settings]')
        wait("currentView==='settings'")
        assert not owner.is_widget_visible()
        import goals,ctypes
        goals.set_goal('娱乐',60)
        js("document.querySelector('#goal-edit').click()")
        wait("document.querySelector('#goals .gmin[data-name=娱乐]')")
        goal=owner.goal_popup
        assert js("document.querySelector('#goal-skin').value==='ring'")
        for style in ['pill','toast','ring']:
            enter('#goal-skin',style)
            js("document.querySelector('#goal-skin').dispatchEvent(new Event('change'))")
            until(lambda:settings.get('goal_skin')==style)
            click('#goal-preview')
            until(lambda:goal.visible)
            popup=goal.window.evaluate_js
            assert popup("document.querySelector('main').className")==style
            assert popup("document.querySelector('#badge').textContent.includes('12')")
            assert popup("document.body.scrollWidth<=innerWidth+1 && document.body.scrollHeight<=innerHeight+1")
            assert not ctypes.windll.user32.GetWindowLongW(goal.window.native.Handle.ToInt64(),-20)&desktop_window.WS_EX_APPWINDOW
            print('goal',style,popup("[innerWidth,innerHeight]"),flush=True)
            popup("document.querySelector('#close').click()")
            until(lambda:not goal.visible)
        owner._closing()
        if '--sleep-check' in sys.argv:
            time.sleep(15)
            from System import Action
            states=[]
            owner.window.native.Invoke(Action(lambda:states.append(owner.window.native.webview.CoreWebView2.IsSuspended)))
            print('goal released',goal.window is None,'main suspended',states,flush=True)
            assert goal.window is None and states==[True]
        assert goal.show('娱乐',3600,60)
        popup=goal.window.evaluate_js
        assert popup("document.querySelector('#badge').textContent==='已达上限'")
        popup("document.querySelector('#edit').click()")
        wait("currentView==='settings' && document.activeElement.dataset.name==='娱乐'")
        assert goals.load_goals()['娱乐']==60
        reminder=owner.reminder
        click('.pref-nav [aria-controls=break-settings]')
        for skin in ('pill','toast','center'):
            click(f'[data-skin={skin}]')
            wait(f"document.querySelector('[data-skin={skin}]').getAttribute('aria-pressed')==='true'")
            until(lambda:settings.get('sedentary_skin')==skin)
            click('#sed-preview')
            until(lambda:reminder.visible)
            import ctypes
            popup=reminder.window.evaluate_js
            frame = f"document.querySelector('iframe[data-skin={skin}]').contentDocument"
            wait(f"{frame}.getElementById('box').className==='{skin}'")
            for field in ('title', 'message', 'start', 'later'):
                text = popup(f"document.getElementById('{field}').textContent")
                assert js(f"{frame}.getElementById('{field}').textContent") == text
            if skin == 'center':
                wait(f"{frame}.querySelector('img').naturalWidth > 0")
            handle=reminder.window.native.Handle.ToInt64()
            assert ctypes.windll.user32.IsWindowVisible(handle)
            user=ctypes.windll.user32
            def pinned():
                return user.GetWindowLongW(handle,-20)&desktop_window.WS_EX_TOPMOST
            assert pinned(),skin
            # Simulate losing the topmost band while the reminder is visible.
            assert user.GetForegroundWindow()!=handle
            from ctypes import wintypes as wt
            assert user.SetWindowPos(wt.HWND(handle),wt.HWND(-2),0,0,0,0,0x13)
            until(pinned)
            assert user.GetForegroundWindow()!=handle
            rect=wt.RECT()
            assert user.GetWindowRect(handle,ctypes.byref(rect))
            x,y=(rect.left+rect.right)//2,(rect.top+rect.bottom)//2
            cover=user.CreateWindowExW(0x08000088,'BUTTON','Test cover',0x80000000,
                                       x-40,y-20,80,40,0,0,0,None)
            assert cover
            try:
                assert user.SetWindowPos(wt.HWND(cover),wt.HWND(-1),0,0,0,0,0x53)
                def at_center():
                    return user.GetAncestor(user.WindowFromPoint(wt.POINT(x,y)),2)
                assert at_center()==cover,(at_center(),cover,handle,x,y)
                until(lambda:at_center()==handle)
                assert user.GetForegroundWindow()!=handle
            finally:
                user.DestroyWindow(cover)
            assert user.GetForegroundWindow()!=handle
            print('PASS topmost restored without activation',skin,flush=True)
            assert not ctypes.windll.user32.GetWindowLongW(handle,-20)&desktop_window.WS_EX_APPWINDOW
            until(lambda:popup("innerWidth")==590 if skin=='pill' else abs(popup("innerWidth")-{'toast':366,'center':400}[skin])<=1)
            assert popup("screenX>=0 && screenY>=0 && screenX+innerWidth<=screen.width+2 && screenY+innerHeight<=screen.height+2")

            assert popup("document.querySelector('main').className")==skin
            assert popup("document.body.scrollWidth<=innerWidth+1 && document.body.scrollHeight<=innerHeight+1")
            print(skin,popup("[innerWidth,innerHeight,document.querySelector('img').naturalWidth]"),flush=True)
            for back in ("document.getElementById('back').click()", "document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))"):
                popup("document.getElementById('later').click()")
                assert popup("!document.getElementById('choices').hidden && document.body.scrollWidth<=innerWidth+1 && document.querySelector('#choices').getBoundingClientRect().right<=document.querySelector('#close').getBoundingClientRect().left+1 || (document.querySelector('main').classList.contains('pill')===false && document.body.scrollWidth<=innerWidth+1)")
                popup(back)
                assert popup("!document.getElementById('buttons').hidden")
            if skin=='center':
                assert popup("document.querySelector('img').naturalWidth>0")
                popup("document.getElementById('start').click()")
                until(lambda:popup("document.querySelector('main').className==='timer'"))
                assert popup("document.getElementById('time').textContent.startsWith('00:')")
                time.sleep(10.6)
                assert not reminder.visible
            else:
                popup("document.getElementById('later').click();document.querySelector('#choices button').click()")
            until(lambda:not reminder.visible)
            assert reminder.until==0
            until(lambda:not ctypes.windll.user32.IsWindowVisible(handle))
        for i,minutes in enumerate((5,10,15)):
            reminder.show(45)
            popup("document.getElementById('later').click();document.getElementById('close').click()")
            until(lambda:not reminder.visible)
            assert not reminder.until
            reminder.show(45)
            popup(f"document.getElementById('later').click();document.querySelectorAll('#choices button')[{i}].click()")
            until(lambda:not reminder.visible)
            assert not reminder.due(time.monotonic()+minutes*60-10,False,True)
            assert reminder.due(time.monotonic()+minutes*60+1,False,False)
            reminder.due(time.monotonic(),True,False)
        # A real snooze outlives the hidden form's 12-second retirement.
        assert reminder.show(45,skin='center')
        old_window=reminder.window
        popup("document.getElementById('later').click();document.querySelector('#choices button').click()")
        until(lambda:not reminder.visible)
        deadline=reminder.until
        assert deadline>time.monotonic()+290
        time.sleep(12.5)
        until(lambda:reminder.window is None)
        assert reminder.due(deadline+1,False,False)
        assert reminder.show(50,skin='center')
        assert reminder.window is not old_window
        popup=reminder.window.evaluate_js
        handle=reminder.window.native.Handle.ToInt64()
        time.sleep(1)
        assert user.IsWindowVisible(handle) and pinned()
        assert user.GetWindowRect(handle,ctypes.byref(rect))
        x=(rect.left+rect.right)//2
        y=rect.top+3*(rect.bottom-rect.top)//4
        cover=user.CreateWindowExW(0x08000088,'BUTTON','Snooze cover',0x80000000,
                                   x-50,y-18,100,36,0,0,0,None)
        assert cover
        try:
            assert user.SetWindowPos(wt.HWND(cover),wt.HWND(-1),0,0,0,0,0x53)
            assert at_center()==cover
            until(lambda:at_center()==handle)
            assert user.GetForegroundWindow()!=handle and pinned()
        finally:
            user.DestroyWindow(cover)
        popup("document.getElementById('close').click()")
        until(lambda:not reminder.visible)
        time.sleep(1)
        assert not user.IsWindowVisible(handle)
        print('PASS snoozed center recreated, uncovered and dismissed',flush=True)
        reminder.show(45)
        popup("document.getElementById('later').click();document.querySelector('#choices button:last-child').click()")
        until(lambda:reminder.timer and popup("document.querySelector('main').className==='timer'"))
        deadline=reminder.until
        win=reminder.window
        x,y=win.x,win.y
        assert popup("document.elementFromPoint(80,24).id==='timer-grip' && document.elementFromPoint(innerWidth-25,24).id==='close'")
        popup(f"""
          document.getElementById('timer-grip').dispatchEvent(new MouseEvent('mousedown',{{bubbles:true,clientX:40,clientY:20}}))
          window.dispatchEvent(new MouseEvent('mousemove',{{screenX:{x+80},screenY:{y+70},buttons:1}}))
          window.dispatchEvent(new MouseEvent('mouseup'))
        """)
        until(lambda:abs(win.x-x-40)<=2 and abs(win.y-y-50)<=2)
        moved=win.x,win.y
        print('PASS break timer drag',moved,flush=True)
        popup("document.getElementById('close').click()")
        until(lambda:not reminder.visible)
        if '--sleep-check' in sys.argv:
            time.sleep(14)
            assert reminder.window is None
        reminder.start_break()
        win=reminder.window
        assert reminder.visible and reminder.until==deadline
        until(lambda:abs(win.x-moved[0])<=2 and abs(win.y-moved[1])<=2)
        assert not reminder.due(time.monotonic()+10,False,True)
        reminder.due(time.monotonic(),True,False)
        assert not reminder.visible and not reminder.until
        click('.pref-nav [aria-controls=card-controls]')
        click('#customize-card')
        wait("document.querySelector('#ce-preview')?.shadowRoot?.querySelector('.chart')")
        click('#ce-full')
        full=js("document.querySelector('#ce-preview').shadowRoot.querySelector('article').offsetHeight")
        click('#ce-mini')
        assert js("document.querySelector('#ce-preview').shadowRoot.querySelector('article').offsetHeight")<full
        click('#ce-lock')
        js("for(const [k,v] of [['scale',85],['opacity',72]]){let b=document.querySelector('#ce-'+k);b.value=v;b.dispatchEvent(new Event('input',{bubbles:true}))}")
        click('#ce-apply')
        wait("!document.querySelector('#card-editor') && document.querySelector('#widget-mode').value==='自定义'")
        card=owner.widget.evaluate_js
        until(lambda:owner.is_widget_visible() and card("!!panel.querySelector('.custom.locked')"))
        until(lambda:abs(owner.card_size[0]-335)<=1)
        assert card("!panel.querySelector('.chart,.app') && !liveCard.classList.contains('pywebview-drag-region')")
        print('compact',owner.card_size,flush=True)
        compact=owner.card_size
        click('#customize-card')
        wait("document.querySelector('#ce-lock')?.checked")
        assert js("document.querySelector('#ce-opacity').value==='72'")
        click('#ce-reset')
        click('#ce-cancel')
        wait("!document.querySelector('#card-editor')")
        assert owner.card_size==compact
        click('#customize-card')
        click('#ce-reset')
        click('#ce-full')
        click('#ce-apply')
        until(lambda:owner.card_size[0]==394 and card("!!panel.querySelector('.chart') && liveCard.classList.contains('pywebview-drag-region')"))
        assert owner.card_size[1]>compact[1]
        print('full',owner.card_size,flush=True)
        import ctypes
        owner._closing()
        until(lambda:not owner.window.native.Visible)
        time.sleep(.5)
        assert owner.widget.native.Visible
        hwnd=owner.widget.native.Handle.ToInt64()
        style=ctypes.windll.user32.GetWindowLongW(hwnd,-20)
        assert not style & desktop_window.WS_EX_APPWINDOW, hex(style)
        assert style & desktop_window.WS_EX_TOOLWINDOW
        owner.window.show()
        until(lambda:owner.window.native.Visible and owner.window.native.webview.Visible)
        wait("!document.hidden")
        assert card("Math.abs(panel.querySelector('article').getBoundingClientRect().height-innerHeight)<=2")
        for mode in ['大号','小号','中号','学习','综合','透明文字','极简','原版']:
            wait("document.querySelector('#widget-mode')")
            js(f"""window.oldMode=document.querySelector('#widget-mode');
                 oldMode.value={json.dumps(mode)};
                 document.querySelector('#wk-mode').click()""")

            for _ in range(50):
                if settings.get('widget_visible') and work_mode()==mode:
                    break
                time.sleep(.05)
            assert work_mode()==mode,(mode,work_mode())
            assert owner.is_widget_visible()
            for _ in range(60):
                if owner.widget.evaluate_js('document.documentElement.dataset.mode')==mode:
                    break
                time.sleep(.05)
            assert owner.widget.evaluate_js('document.documentElement.dataset.mode')==mode,mode
            if mode in ('大号','中号','小号'):
                card=owner.widget.evaluate_js
                until(lambda:card("!!panel.querySelector('.logo')"))
                def tap():
                    card("panel.querySelector('.logo').click()")
                def presets(n):
                    card("panel.querySelector('.logo').dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,composed:true,cancelable:true}))")
                    assert card("!presetMenu.hidden && menu.hidden && presetMenu.getBoundingClientRect().bottom<=innerHeight")
                    card("presetMenu.querySelectorAll('button')["+str(n)+"].click()")
                if mode=='大号':
                    tap()
                    until(lambda:pop("data?.running && data.left===1500000"))
                    until(lambda:card("!!panel.querySelector('.logo.running')"))
                    tap()
                    until(lambda:pop("data?.running===false"))
                    until(lambda:card("!!panel.querySelector('.logo.paused')"))
                    presets(0)
                    until(lambda:card("!timerPending"))
                    assert pop("!data.running && data.duration===1500000")
                    tap()
                    until(lambda:pop("!!data?.running"))
                else:
                    presets(2)
                    until(lambda:pop("data?.running && data.duration===2700000"))
                work.call(dashboard.DB_PATH,dict(op='timer',action='结束'))
                until(lambda:not owner.pomodoro.native.Visible)
                size=owner.widget.evaluate_js("[innerWidth,innerHeight,panel.querySelector('article').scrollHeight,panel.querySelector('.num').textContent]")
                print(mode,size,flush=True)
                assert size[2]<=size[1] and '06' in size[3],size
                assert owner.widget.evaluate_js('''(()=>{
                    const sample={...latestCard.card,focus:{count:3,ms:4500000}}
                    drawLiveCard(latestCard.mode,sample)
                    const a=panel.querySelector('article')
                    const pass=a.innerText.includes('专注 3 轮 · 75 分')&&a.scrollWidth<=innerWidth&&a.scrollHeight<=innerHeight
                    drawLiveCard(latestCard.mode,latestCard.card)
                    return pass
                })()'''),mode
            assert owner.widget.evaluate_js("document.getElementById('work-line').textContent.includes('隐藏')")
        owner.set_widget_on_top(True)
        assert owner.is_widget_on_top()
        def wait_card(expr):
            for _ in range(60):
                if owner.widget.evaluate_js(expr):
                    return
                time.sleep(.05)
            raise AssertionError(expr)
        wait_card("menu.querySelector('[data-action=置顶]').textContent==='取消置顶'")
        owner.widget.evaluate_js("menu.querySelector('[data-action=置顶]').click()")
        wait_card("menu.querySelector('[data-action=置顶]').textContent==='置顶'")
        assert not owner.is_widget_on_top()
        owner.set_widget_click_through(True)
        assert owner.is_widget_click_through()
        owner.set_widget_click_through(False)
        assert not owner.is_widget_click_through()
        owner.set_widget_visible(False)
        click('#today')
        wait("lastData.date===todayStr() && lastData.total===400")
        click('[data-view=settings]')
        import transfer
        archive=folder/'local.zip'
        with patch.object(owner.window,'create_file_dialog',return_value=(str(archive),)):
            click('#wk-pack')
            wait("document.getElementById('wk-result').textContent.includes('已导出')")
            assert archive.is_file()
        remote_zip=transfer.export_package(remote,folder/'remote.zip')['path']
        with patch.object(owner.window,'create_file_dialog',return_value=(remote_zip,)):
            click('#wk-open')
            wait("document.querySelector('#transfer-choice')?.value==='merge'")
            yes()
            wait("document.querySelector('dialog')?.textContent.includes('重叠 1')")
            yes()
            wait("lastData.total===405")
            click('#wk-undo')
            wait("document.querySelector('dialog')?.textContent.includes('撤销最近合并')")
            yes()
            wait("lastData.total===400")
            click('#wk-open')
            wait("document.querySelector('#transfer-choice')")
            js("document.querySelector('#transfer-choice').value='replace'")
            yes()
            wait("document.querySelector('dialog')?.textContent.includes('整机迁移')")
            click('dialog button[value=cancel]')
            wait("!document.querySelector('dialog')")
            assert not (folder/'pending-restore.json').exists()
            print('PASS ZIP export, preview, merge, undo, cancel migration',flush=True)
        with patch.object(owner.window,'create_file_dialog',return_value=(backup,)):
            click('#wk-migrate')
            wait("document.querySelector('dialog')?.textContent.includes('整机迁移')")
            click('dialog button[value=cancel]')
            wait("!document.querySelector('dialog')")
            click('#wk-import')
            wait("document.querySelector('dialog')?.textContent.includes('重叠 1')")
            yes()
            wait("document.getElementById('toast').textContent.includes('已合并 1') && lastData.total===405")
            click('#wk-import')
            wait("document.querySelector('dialog')?.textContent.includes('新增 0')")
            click('dialog button[value=cancel]')
            wait("!document.querySelector('dialog')")
            click('#wk-undo')
            wait("document.querySelector('dialog')?.textContent.includes('撤销最近合并')")
            yes()
            wait("lastData.total===400")
        report['passed']=True
    except Exception:
        report['failure']=traceback.format_exc()
        print(report['failure'],flush=True)
    finally:
        (folder/'native.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),'utf8')
        stop.set()
        owner.quit()
threading.Thread(target=checks,daemon=True).start()
try:owner.run()
finally:
    stop.set()
    owner.close()
    server.shutdown()
    server.server_close()
assert report.get('passed')
print('PASS',flush=True)
