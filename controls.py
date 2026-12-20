"""Desktop-only commands, called after DesktopAPI origin checks."""
from contextlib import closing
from datetime import datetime
from pathlib import Path
import sqlite3
import json
import time
import threading
import ctypes
from ctypes import wintypes
from collections import Counter
import ledger
import snapshots
import browser_server
import settings
import dashboard
from activity_data import day_bounds_ms,hour_slices

hotkey=None
notice=''
cancel=threading.Event()

class Binding:
    def __init__(self,combo,callback):
        self.ready=threading.Event()
        self.stop=threading.Event()
        self.ok=False
        self.key=combo.upper()
        self.callback=callback
        threading.Thread(target=self.listen,daemon=True).start()
        if not self.ready.wait(3) or not self.ok:
            self.stop.set()
            raise ValueError('快捷键无效或已被占用，保留原组合')

    def listen(self):
        bits={'CTRL':2,'SHIFT':4,'ALT':1,'WIN':8}
        fields=self.key.split('+')
        last=fields.pop()
        if (not fields or any(k not in bits for k in fields) or
                len(last)!=1 or not last.isascii() or not last.isalnum()):
            self.ready.set()
            return
        api=ctypes.windll.user32
        self.ok=bool(api.RegisterHotKey(None,1,0x4000+sum(bits[k] for k in set(fields)),ord(last)))
        self.ready.set()
        if self.ok:
            try:
                msg=wintypes.MSG()
                while not self.stop.wait(.05):
                    if api.PeekMessageW(ctypes.byref(msg),None,0x312,0x312,1):
                        self.callback()
            finally:
                api.UnregisterHotKey(None,1)

def bind(combo,callback):
    global hotkey
    if hotkey and hotkey.key==combo.upper():
        return
    new=Binding(combo,callback) if combo else None
    if hotkey:
        hotkey.stop.set()
    hotkey=new

widget_binding=None

def bind_widget(key,owner):
    global widget_binding
    if widget_binding and widget_binding.key==key.upper():
        return
    new=Binding(key,lambda:owner.set_widget_visible(not owner.is_widget_visible())) if key else None
    if widget_binding:
        widget_binding.stop.set()
    widget_binding=new


def live():
    state=dict(dashboard.TRACKER_STATUS or {})
    grace=6 if state.get('resumed') else 3
    if state.get('health')=='running' and time.monotonic()-state.get('heartbeat',0)>grace:
        state.update(health='error',error='采集停止 / 数据过期')
    if state.get('health')!='running' or any(state.get(k) for k in ('paused','locked','excluded')):
        state.update(app='',title='',active_ms=0)
    return state

def diagnose(db,p):
    cancel.clear()
    lo,hi=day_bounds_ms(p['date'])
    browser=p.get('browser','')
    issues=[]
    events=list(db.execute('SELECT start,end,state,browser FROM tt_events WHERE start<? AND end>? ORDER BY start',(hi,lo)))
    blocked=sum(min(hi,b)-max(lo,a) for a,b,c,d in events if c=='隐私排除' and d and (not browser or d==browser))
    prev=None
    seen=set()
    def issue(code,s,i,severity=1):
        issues.append(dict(code=code,time=s,ref=i,severity=severity))
    for i,s,e,m,app,title,domain in db.execute("""SELECT id,start_ts,end_ts,active_ms,app,title,domain FROM activity
        WHERE start_ts<? AND (start_ts>=? OR end_ts>?) ORDER BY start_ts,id""",(hi,lo,lo)):
        if cancel.is_set():
            raise ValueError('已取消')
        if e<s or m<0 or m>e-s:
            issue('时长异常',s,i,0)
        if e-s>4*3600000:
            issue('异常长记录',s,i)
        key=(s,e,m,app,title,domain)
        if key in seen:
            issue('疑似重复',s,i)
        seen.add(key)
        if prev is not None and s<prev and e>s:
            issue('重叠',s,i,0)
        if prev is not None and s-prev>=300000:
            cursor=prev
            for a,b,c,d in events:
                if a>=s or b<=cursor:
                    continue
                if a-cursor>=300000:
                    issue('未知空白',cursor,i,2)
                issue(c,max(cursor,a),i,2)
                cursor=max(cursor,b)
            if s-cursor>=300000:
                issue('未知空白',cursor,i,2)
        prev=max(prev or e,e)
    total=0
    reasons=Counter()
    for r in ledger.sources(db,lo,hi):
        if cancel.is_set():
            raise ValueError('已取消')
        if r['browser'] and (not browser or r['app']==browser):
            ms=sum(t[2] for t in hour_slices(r['start'],r['end'],r['active_ms'],lo,hi))
            total+=ms
            if not r['domain']:
                reasons[r['reason'] or '未知']+=ms
    cfg=ledger.config(db)
    state=live()
    health={'error':'采集故障','stopped':'采集停止','starting':'正在启动'}.get(state.get('health'),state.get('state','不可用'))
    return dict(issues=sorted(issues,key=lambda x:x['severity']),total=total,reasons=dict(reasons),blocked=blocked,
                missing=sum(reasons.values())/total if total else None,health=state.get('error') or health,
                browsers={k:browser_server.connection(k) for k in browser_server.BROWSER_ID_TO_EXE.values() if not browser or k==browser},
                backup=cfg.get('backup_error') or cfg.get('last',{}).get('date','未成功备份' if cfg.get('schedule') else '未启用'))

def call(owner,cmd,p):
    if cmd=='ai':
        return owner.assistant.call(p)
    if cmd=='card_layout':
        import work,card_options
        if 'layout' in p:
            card_options.preferences(layout=p['layout'])
            work.call(dashboard.DB_PATH,dict(op='widget',mode='自定义'))
            if not owner.is_widget_visible():
                owner.set_widget_visible(True)
            owner._post_script(owner.widget,'refresh()')
            return True
        return dict(card=work.widget(dashboard.DB_PATH,dashboard.TRACKER_STATUS or {},'自定义')['card'],
                    defaults=card_options.layout_defaults())
    if cmd=='card_display':
        import card_options
        changes = {}
        if p:
            key, value = p['key'], p['value']
            if key == '置顶' and isinstance(value, bool):
                owner.set_widget_on_top(value)
            elif key in card_options.OPTIONS and value in card_options.OPTIONS[key]:
                changes[key] = value
            else:
                raise ValueError('无效的卡片选项')
        prefs = card_options.preferences(**changes)
        if changes:
            owner.update_card_options(prefs)
        return {'values': {k: prefs[k] for k in card_options.OPTIONS},
                'choices': card_options.OPTIONS, 'pinned': owner.is_widget_on_top()}
    if cmd=='review':
        import review
        return review.query(dashboard.DB_PATH,p)
    if cmd=='live':
        state=live()
        if p.get('compact'):
            return {k:state[k] for k in ('health','active','paused','locked','excluded','basis','startup_warning','startup_enabled') if k in state}
        return state
    if cmd=='cancel':
        cancel.set()
        return True
    path=Path(dashboard.DB_PATH)
    root=path.parent
    if not path.exists():
        raise ValueError('采集数据库未就绪')
    if cmd=='work':
        import work
        result=work.call(path,p)
        if p.get('op')=='timer' and owner and owner.is_widget_visible():
            owner._post_script(owner.widget,'refresh()')
        if p.get('op')=='widget' and p.get('show') is True:
            if owner.is_widget_visible():
                owner.widget.evaluate_js("refresh();true")
            else:
                owner.set_widget_visible(True)
        return result
    if cmd in ('export_package','open_package'):
        import transfer
        saving=cmd=='export_package'
        options=dict(file_types=('TimeTrace (*.zip)',))
        if saving:
            options['save_filename']=datetime.now().strftime('TimeTrace-%Y%m%d-%H%M%S.zip')
        kind=owner.webview.FileDialog
        selected=owner.window.create_file_dialog(kind.SAVE if saving else kind.OPEN,**options)
        if not selected:
            return None
        chosen=Path(selected[0] if isinstance(selected,(tuple,list)) else selected)
        if saving:
            return transfer.export_package(root,chosen)
        try:
            folder=transfer.unpack_package(root,chosen)
            return dict(snapshots.preview(root,folder),folder=str(folder))
        except Exception as exc:
            raise ValueError('无法读取迁移包，请检查完整性、版本和磁盘空间') from exc
    if cmd=='preview_merge':
        import transfer
        folder=Path(p['folder'])
        if folder.parent!=root/'迁移导入' or folder.name!=ledger.digest(snapshots.verify(folder)):
            raise ValueError('迁移副本已变化，请重新导入')
        return transfer.merge(root,folder)
    if cmd in ('directory','restore','import'):
        selected=owner.window.create_file_dialog(owner.webview.FileDialog.FOLDER)
        if not selected:
            return None
        folder=selected[0] if isinstance(selected,(tuple,list)) else selected
        if cmd=='import':
            import transfer
            return transfer.merge(root,folder)
        if cmd=='restore':
            return dict(snapshots.preview(root,folder),folder=folder)
    with closing(sqlite3.connect(path)) as db:
        if cmd=='merge':
            import transfer
            return transfer.merge(root,p['folder'],p['token'])
        if cmd=='unmerge':
            import transfer
            return transfer.undo(db,p)
        if cmd=='widgetkey':
            bind_widget(p['key'],owner)
            with db:
                ledger.put(db,'widget_key',p['key'])
            return True
        if cmd in ('search','diagnose','config','issue'):
            db.execute('BEGIN')
        cfg=ledger.config(db)
        if cmd=='config':
            return dict(cfg,content_presets=ledger.CONTENT_PRESETS,rules=[r for r in cfg['rules'] if 'until' not in r],notice=notice,
                        audio=cfg['audio'] if settings.get('audio_active',True) else 'input')
        if cmd=='search':
            rows=ledger.search(db,p)
            if p.get('locate'):
                pos=next((i for i,r in enumerate(rows) if r['id']==p['locate'] and
                    (not p.get('at') or r['start']==p['at'])),None)
                if pos is None:
                    raise ValueError('当前视图没有对应片段')
                p['page']=pos//50+1
            return ledger.page(rows,p)
        if cmd=='diagnose':
            return diagnose(db,p)
        if cmd=='issue':
            row=db.execute('SELECT start_ts,end_ts,active_ms FROM activity WHERE id=?',(p['ref'],)).fetchone()
            if not row:
                raise ValueError('数据已变更，请重新扫描')
            return dict(start=row[0],end=row[1],ms=row[2])
        if cmd=='revise':
            return ledger.revision(db,p)
        if cmd=='rules':
            if p.get('save') and p.get('history'):
                snapshots.run_backup(db,root)
            return ledger.rules(db,p)
        if cmd=='backups':
            return snapshots.history(root,cfg)
        if cmd=='preview_backup':
            if not any(r['folder']==p['folder'] for r in snapshots.history(root,cfg)['rows']):
                raise ValueError('备份已变化')
            return dict(snapshots.preview(root,p['folder']),folder=p['folder'])
        if cmd=='backup':
            try:
                return snapshots.run_backup(db,root)
            except Exception:
                with db:
                    ledger.put(db,'backup_error','备份失败，请检查目录、权限、空间和数据完整性')
                raise
        if cmd=='retention':
            return snapshots.retention(cfg['directory']) if cfg.get('directory') else []
        if cmd=='pending':
            if snapshots.preview(root,p['folder'])['token']!=p['token']:
                raise ValueError('备份已变化')
            restart=p.get('restart') and getattr(owner,'restart_after_restore',None)
            if restart and cfg.get('timer'):
                raise ValueError('请先结束番茄钟，再恢复备份')
            request=root/'pending-restore.json'
            with snapshots.lock:
                if request.exists():
                    raise ValueError('已安排下次启动恢复')
                temp=request.with_suffix('.tmp')
                temp.write_text(json.dumps(p),'utf8')
                temp.replace(request)
            if restart:
                owner.restart_after_restore()
            return bool(restart)
        with db:
            if cmd=='directory':
                if Path(folder).resolve()==root.resolve() or (Path(folder)/'manifest.json').exists():
                    raise ValueError('请选择独立的备份目录')
                ledger.put(db,'schedule',snapshots.preferences(root,cfg)['schedule'])
                ledger.put(db,'directory',folder)
                ledger.put(db,'last_daily',{})
                ledger.put(db,'last',{})
                ledger.put(db,'backup_error','')
                return folder
            if cmd=='schedule':
                if p['time']:
                    datetime.strptime(p['time'],'%H:%M')
                ledger.put(db,'schedule',p['time'])
                ledger.put(db,'enabled_since',datetime.now().isoformat())
            elif cmd=='audio' and p['value'] in ('input','safe','compat'):
                ledger.put(db,'audio',p['value'])
                settings.set_value('audio_active',p['value']!='input')
            elif cmd=='privacy':
                if any(not k or v not in range(5) for k,v in p.items()):
                    raise ValueError('隐私级别无效')
                ledger.put(db,'privacy',p)
                if dashboard.TRACKER_STATUS is not None:
                    dashboard.TRACKER_STATUS.update(app='',title='')
                with browser_server._lock:
                    browser_server._states.clear()
            elif cmd=='bind':
                bind(p['key'],lambda:owner.bridge._set_paused(not live().get('paused')))
                ledger.put(db,'key',p['key'])
            else:
                raise ValueError('未知指令')
        return True
