"""Exercise the native dashboard against a private synthetic database."""
import threading,time,traceback,sys,json
from http.server import ThreadingHTTPServer
from desktop_fixture import setup
folder,dashboard=setup()
import desktop_window
import sqlite3,ledger,controls,snapshots
from contextlib import closing
with closing(sqlite3.connect(dashboard.DB_PATH)) as db,db:
    ledger.put(db,'directory',str(folder/'snapshots'))
desktop_window.EVENT_NAME="Local\\TimeTrace-stage-smoke"
server=ThreadingHTTPServer(('127.0.0.1',0),dashboard._Handler)
threading.Thread(target=server.serve_forever,daemon=True).start()
stop=threading.Event()
owner=desktop_window.DesktopWindow(f"http://127.0.0.1:{server.server_port}",stop,lambda _:None,lambda:False,lambda _:None)
failed=[]
def checks():
    try:
        assert owner.ready.wait(35)
        js=owner.window.evaluate_js
        def wait(cond):
            for i in range(75):
                if js("Boolean("+cond+")"):
                    return
                time.sleep(.12)
            raise AssertionError((cond,js("document.getElementById('toast').textContent"),js("document.getElementById('record-count').textContent")))
        wait("document.getElementById('mode-fold')")
        js("showView('records');document.getElementById('mode-fold').click()")
        wait("document.querySelector('#bypage summary')")
        js("document.querySelector('#bypage summary').click()")
        wait("document.querySelector('#bypage details[open]')")
        js("document.querySelector('[data-child]').click()")
        wait("document.querySelector('.tt-current')")
        js("document.getElementById('tt-back').click()")
        wait("document.querySelector('#bypage summary')")
        js("document.getElementById('mode-find').click()")
        wait("document.querySelector('[data-index]')")
        js("document.getElementById('records-next').click()")
        wait("document.querySelector('[data-index]') && recordsPage===2 && document.getElementById('records-page').textContent==='2 / 2'")
        js("document.querySelector('[data-index]').click();document.getElementById('tt-locate').click()")
        wait("document.querySelector('.tt-current')")
        js("document.getElementById('tt-back').click()")
        wait("document.querySelector('[data-index]') && recordsPage===2 && document.getElementById('records-page').textContent==='2 / 2'")
        js("document.querySelector('[data-index]').click()")
        wait("document.getElementById('tt-op')")
        yes="document.querySelector('dialog[open] button[value=yes]').click()"
        js(yes)
        wait("document.querySelector('dialog #tt-value')")
        js("document.getElementById('tt-value').value='学习';document.getElementById('tt-remember').value='yes';"+yes)
        wait("document.querySelector('dialog[open] h3')?.textContent==='确认修订范围'")
        js(yes)
        wait("document.querySelector('dialog[open] h3')?.textContent==='记住这次修正'")
        js(yes)
        wait("document.querySelector('#tt-rule-list').textContent.includes('同来源标题')")
        wait("document.getElementById('bypage').textContent.includes('有修订')")
        js("document.getElementById('tt-undo').click()")
        wait("document.querySelector('dialog[open] h3')?.textContent==='确认修订范围'")
        js(yes)
        time.sleep(.4)
        wait("!document.querySelector('dialog') && document.querySelector('[data-index]')")
        wait("document.getElementById('toast').textContent.includes('已更新')")
        js("document.getElementById('tt-all').checked=true;document.getElementById('tt-batch').click()")
        wait("document.querySelector('#tt-exact')")
        js("document.getElementById('tt-value').value='娱乐';"+yes)
        wait("document.querySelector('dialog[open]')?.textContent.includes('63 条')")
        js(yes)
        wait("document.querySelectorAll('#bypage .tt-line').length===13 && Array.from(document.querySelectorAll('#bypage .tt-line')).every(e=>e.textContent.includes('娱乐') && e.textContent.includes('有修订'))")
        js("document.getElementById('tt-undo').click()")
        wait("document.querySelector('dialog[open] h3')?.textContent==='确认修订范围'")
        js(yes)
        time.sleep(.4)
        wait("!document.querySelector('dialog') && document.querySelector('[data-index]')")
        js("document.querySelector('[data-index]').click();document.getElementById('tt-op').value='split';"+yes)
        wait("document.querySelector('dialog #tt-value')")
        js(yes)
        wait("document.querySelector('dialog[open] h3')?.textContent==='确认修订范围'")
        js(yes)
        wait("document.getElementById('record-count').textContent.includes('64 条')")
        js("document.querySelectorAll('#bypage input')[0].click();document.querySelectorAll('#bypage input')[1].click();document.getElementById('tt-merge').click()")
        wait("document.querySelector('dialog[open] h3')?.textContent==='确认修订范围'")
        js(yes)
        wait("document.querySelector('#bypage summary')?.textContent.includes('合并')")
        owner.window.resize(1000,720)
        time.sleep(.4)
        for theme in ['dark','light']:
            js(f"applyTheme('{theme}',false)")
            assert js("document.documentElement.scrollWidth<=innerWidth+1")
        js("showView('settings');document.querySelectorAll('#view-settings .pref-group > details').forEach(d=>d.open=true);document.getElementById('tt-check').click()")
        wait("document.getElementById('tt-report').textContent.includes('缺失率')")
        assert js("document.documentElement.scrollWidth<=innerWidth+1")
        js("document.getElementById('tt-backup').click()")
        wait("document.getElementById('tt-last').textContent.includes('校验通过')")
        wait("document.querySelector('#tt-history button')")
        js("document.querySelector('#tt-history button').click()")
        wait("document.querySelector('dialog[open]')?.textContent.includes('当前记录')")
        js("document.querySelector('dialog[open] button[value=cancel]').click()")
        assert not (folder/'pending-restore.json').exists()
        js("document.getElementById('tt-daily').checked=true;document.getElementById('tt-time').value='19:35';document.getElementById('tt-schedule').click()")
        wait("document.getElementById('toast').textContent.includes('已保存备份计划')")
        with closing(sqlite3.connect(dashboard.DB_PATH)) as db:
            assert ledger.config(db)['schedule']=='19:35'
        print('PASS backup history, cancel restore, save schedule',flush=True)
        js("document.getElementById('tt-content').click();document.getElementById('tt-content').click()")
        assert js("document.querySelectorAll('.local-words textarea').length") == 4
        js("document.querySelector('.local-words textarea').value+='、自习笔记';document.querySelector('.local-words textarea').dispatchEvent(new Event('input'));document.getElementById('tt-test').click()")
        wait("document.querySelector('dialog[open]')?.textContent.includes('标题关键词 · 教程')")
        js(yes)
        wait("document.getElementById('toast').textContent.includes('保存规则')")
        wait("document.querySelector('.local-words textarea').value.includes('自习笔记')")
        with closing(sqlite3.connect(dashboard.DB_PATH)) as db:
            assert any('自习笔记' in r['pattern'] for r in ledger.config(db)['rules'])
        js("document.getElementById('tt-rt').value='自习笔记 项目进度';document.getElementById('tt-test').click()")
        wait("document.querySelector('dialog[open]')?.textContent.includes('关键词冲突')")
        js("document.querySelector('dialog[open] button[value=cancel]').click()")
        wait("!document.querySelector('dialog[open]')")
        js("document.getElementById('tt-pattern').value='课程';document.getElementById('tt-rt').value='课程';document.getElementById('tt-cat').value='学习';document.getElementById('tt-add').click();document.getElementById('tt-test').click()")
        wait("document.querySelector('dialog[open]')?.textContent.includes('样例 学习')")
        js(yes)
        wait("document.getElementById('toast').textContent.includes('保存规则')")
        js("document.getElementById('tt-audio').value='compat';document.getElementById('tt-audio').dispatchEvent(new Event('change'))")
        wait("document.getElementById('toast').textContent.includes('策略已更新')")
        js("document.getElementById('tt-level').selectedIndex=2;document.getElementById('tt-private').click()")
        wait("document.querySelector('dialog[open]')?.textContent.includes('隐私变更')")
        js(yes)
        time.sleep(1)
        wait("document.getElementById('tt-policies')?.textContent.includes('简洁')")
        js("showView('records');document.getElementById('mode-find').click();document.getElementById('record-search').value='项目开发';document.getElementById('record-search').dispatchEvent(new Event('input'))")
        wait("document.getElementById('record-count').textContent.startsWith('0 条')")
        restart=threading.Event()
        owner.restart_after_restore=restart.set
        js("showView('settings');document.getElementById('tt-backup').closest('details').open=true;document.getElementById('tt-refresh').click()")
        wait("document.querySelector('#tt-history button')")
        js("document.querySelector('#tt-history button').click()")
        wait("document.querySelector('dialog[open]')?.textContent.includes('当前记录')")
        js(yes)
        assert restart.wait(8) and (folder/'pending-restore.json').exists()
        print('PASS batch, split, merge, narrow layout, snapshot, rule preview, audio, privacy reload',flush=True)
        print('PASS native WebView2 fold, expand, raw, back, page 2, locate, revise, undo, themes, diagnostics',flush=True)
    except Exception:
        failed.append(traceback.format_exc())
        print(failed[0],flush=True)
    finally:
        stop.set()
        owner.quit()
threading.Thread(target=checks,daemon=True).start()
try:
    owner.run()
finally:
    stop.set()
    owner.close()
    server.shutdown()
    server.server_close()
if not failed:
    from unittest.mock import patch
    from contextlib import nullcontext
    with patch('runtime.InstanceLock',return_value=nullcontext()):
        assert '恢复成功' in snapshots.pending(folder)
    assert any((folder/'恢复前备份').glob('TT-*'))
    with closing(sqlite3.connect(dashboard.DB_PATH)) as db:
        assert ledger.config(db)['schedule']=='19:35'
        assert not any('自习笔记' in r['pattern'] for r in ledger.config(db)['rules'])
    print('PASS confirmed restore, safety copy, local schedule retained',flush=True)
sys.exit(int(bool(failed)))

