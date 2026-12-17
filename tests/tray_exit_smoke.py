"""Exercise the actual Windows tray callback with two isolated WebView2 windows."""
import os
import sys
import threading
import time
import tempfile
import socket
import sqlite3
import faulthandler
from pathlib import Path

root=Path.cwd() if getattr(sys,'frozen',False) else Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import paths
(root/'tests/artifacts').mkdir(parents=True,exist_ok=True)
folder=Path(tempfile.mkdtemp(prefix='tray-exit-',dir=root/'tests/artifacts'))
paths.data_dir=lambda:str(folder)
import app,desktop_window,tracker,dashboard,settings,runtime,card_options
from pystray._util import win32

app.APP_NAME='TT 退出测试 '+folder.name
desktop_window.EVENT_NAME='Local\\TT-'+folder.name
app.InstanceLock=lambda name:runtime.InstanceLock(folder.name+'-'+name)
app._serve_browser_reports=lambda stop,logger:stop.wait()
app._sedentary_loop=lambda icon:app.stop_event.wait()
app._goal_checker=lambda icon:app.stop_event.wait()
app._auto_export_loop=lambda:app.stop_event.wait()
app.is_autostart=lambda:False
app.set_autostart=lambda enabled:None
dashboard.PORT=0
tracker.run=tracker._run
tracker.winapi.get_foreground_process_name=lambda:'Sample.exe'
tracker.winapi.get_foreground_window_title=lambda:'test'
tracker.winapi.get_idle_seconds=lambda:0
tracker.winapi.is_session_locked=lambda:False
tracker.audio.self_check=lambda:False
settings.set_value('widget_visible',True)
card_options.preferences(主题='全透明')
report={}
class TestWindow(desktop_window.DesktopWindow):
    def quit(self):
        report['deferred']=bool(report.get('returned'))
        super().quit()
app.DesktopWindow=TestWindow
def exercise():
    for _ in range(300):
        if app.desktop and app.desktop.ready.is_set() and app.status.get('active_ms',0)>0 and app.tray_icon.visible:
            break
        time.sleep(.1)
    assert app.desktop.ready.is_set()
    assert app.desktop.widget.events.loaded.wait(15)
    time.sleep(2)
    icon=app.tray_icon
    report['port']=dashboard._server.server_port
    report['credit']=app.status['active_ms']
    assert report['credit']>0
    from System import Action
    owner=app.desktop
    def wait_until(check):
        for _ in range(80):
            if check():
                return
            time.sleep(.05)
        raise AssertionError('Window state did not change')
    def drag():
        card=owner.widget
        x,y=card.x,card.y
        dx=24 if x<300 else -24
        card.evaluate_js(f"""
          (()=>{{
            const el=document.getElementById('live-card')
            el.dispatchEvent(new MouseEvent('mousedown',{{bubbles:true,clientX:20,clientY:20}}))
            window.dispatchEvent(new MouseEvent('mousemove',{{screenX:{x+dx+20},screenY:{y+20},buttons:1}}))
            window.dispatchEvent(new MouseEvent('mouseup'))
          }})()
        """)
        wait_until(lambda: abs(card.x-x-dx)<=2)
    if '--background' in sys.argv:
        owner.show()
    wait_until(lambda: owner.widget.evaluate_js("!!panel.querySelector('article.clear')"))
    js=owner.widget.evaluate_js
    assert js("(()=>{const old=panel.querySelector('article');drawLiveCard(latestCard.mode,latestCard.card);return old===panel.querySelector('article')})()")
    js("document.dispatchEvent(new MouseEvent('contextmenu',{bubbles:true}))")
    assert js("!menu.hidden && menu.querySelector('[data-action=大号]').getAttribute('aria-pressed')==='true' && menu.querySelector('[data-action=透明度]').hidden")
    js("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))")
    assert js("menu.hidden")
    js("menu.querySelector('[data-action=主题]').click()")
    wait_until(lambda:js("!!panel.querySelector('article:not(.clear)')"))
    owner.update_card_options(card_options.preferences(主题='全透明'))
    wait_until(lambda:js("!!panel.querySelector('article.clear')"))
    js("menu.querySelector('[data-action=主指标]').click()")
    wait_until(lambda:js("latestCard.card.options.主指标==='学习时间'"))
    assert js("panel.querySelector('.caption').textContent.includes('学习时间')")
    print('PASS stable redraw, menu, theme and metric',flush=True)
    drag()
    for n in range(3):
        if n:
            owner.show()
        wait_until(lambda: owner.window.evaluate_js('!document.hidden && !window.hostHidden'))
        # A real X click runs FormClosing synchronously on the WinForms thread.
        # Calling _closing from this test worker would miss an Invoke deadlock.
        owner.window.native.BeginInvoke(Action(owner.window.native.Close))
        wait_until(lambda: owner.window.evaluate_js('window.hostHidden===true'))
        drag()
    if '--hold' in sys.argv:
        time.sleep(16)
        drag()
    assert app.status['health']=='running'
    print('PASS native close, reopen and card drag',flush=True)
    def exit_command(*args):
        report['start']=time.monotonic()
        assert icon.menu.items[-1].text=='退出'
        icon._handler(icon.menu.items[-1])(icon)
        report['returned']=True
    # Use a private message on this test icon only, so the callback runs
    # on its native message thread, just as it does after a menu selection.
    msg=win32.WM_USER+399
    icon._message_handlers[msg]=exit_command
    win32.PostMessage(icon._hwnd,msg,0,0)
    time.sleep(14)
    if not report.get('done'):
        faulthandler.dump_traceback()
        os._exit(7)

faulthandler.dump_traceback_later(60 if '--hold' in sys.argv else 30,exit=True)
threading.Thread(target=exercise,daemon=True).start()
app.main()
report['done']=True
assert report.get('deferred') and report.get('returned') and app.status['health']=='stopped',report
with socket.socket() as sock:
    sock.settimeout(.5)
    assert sock.connect_ex(('127.0.0.1',report['port']))!=0
with sqlite3.connect(tracker.DB_PATH) as db:
    assert db.execute('select sum(active_ms) from activity').fetchone()[0]>=report['credit']
    assert db.execute('pragma integrity_check').fetchone()[0]=='ok'
print('PASS exit, flush, port release',round(time.monotonic()-report['start'],2),flush=True)
