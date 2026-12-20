"""Local snapshots. Only named data files are eligible. Rotate only app-owned daily slots."""
import hashlib
import json
import os
import shutil
import sqlite3
import threading
import uuid
from contextlib import closing
from datetime import datetime,timedelta
from pathlib import Path
import ledger

FILES=('activity.db','categories.json','category_colors.json','goals.json','exclude.json',
       'settings.json','sedentary_history.json','sedentary_stats.json','card-display.json')
lock=threading.RLock()

def checksum(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()

def readonly(path):
    return closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True))

def metrics(path):
    with readonly(path) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        if db.execute('PRAGMA quick_check').fetchone()[0]!='ok':
            raise ValueError('备份数据库损坏')
        ledger.config(db)
        return list(db.execute('SELECT count(*),coalesce(sum(active_ms),0) FROM activity').fetchone())

def verify(folder):
    folder=Path(folder)
    meta=json.loads((folder/'manifest.json').read_text('utf8'))
    if meta['version']!=1 or not set(meta['files'])<=set(FILES) or 'activity.db' not in meta['files']:
        raise ValueError('备份版本或文件不兼容')
    for name,sha in meta['files'].items():
        path=folder/name
        if path.is_symlink() or checksum(path)!=sha:
            raise ValueError('校验失败 '+name)
        if name.endswith('.json'):
            json.loads(path.read_text('utf8'))
    if metrics(folder/'activity.db')!=meta['counts']:
        raise ValueError('条数或时长不符')
    return meta

def backup(root,dest,*,stage=None,when=None):
    root,dest=Path(root),Path(dest)
    with lock:
        dest.mkdir(parents=True,exist_ok=True)
        if shutil.disk_usage(dest).free<sum((root/n).stat().st_size for n in FILES if (root/n).exists())+1048576:
            raise ValueError('备份空间不足')
        when=when or datetime.now()
        folder=stage or dest/(when.strftime('TT-%Y%m%d-%H%M%S-')+uuid.uuid4().hex[:8])
        folder.mkdir(exist_ok=stage is not None)
        if stage and (folder.is_symlink() or folder.is_junction() or any(
                f.is_symlink() or not f.is_file() or f.stat().st_nlink!=1 or
                f.name not in (*FILES,'manifest.json','.timetrace') for f in folder.iterdir())):
            raise ValueError('自动备份暂存目录异常')
        config={name:(root/name).read_bytes() for name in FILES[1:] if (root/name).exists()}
        with readonly(root/'activity.db') as src,closing(sqlite3.connect(folder/'activity.db')) as dst:
            src.backup(dst, pages=256)
            # Distribute one self-contained file, even for a live WAL source.
            if dst.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
                raise RuntimeError("备份数据库未能转换为独立文件")
        for name,data in config.items():
            (folder/name).write_bytes(data)
        # These live samples are atomically published, not settings edits.
        # Keep the captured version and still verify its JSON and digest below.
        live={'sedentary_stats.json','sedentary_history.json'}
        if any(config.get(name)!=((root/name).read_bytes() if (root/name).exists() else None)
               for name in FILES[1:] if name not in live):
            raise ValueError('配置正在变化，请重试')
        meta=dict(version=1,date=when.isoformat(timespec='seconds'),counts=metrics(folder/'activity.db'),
                  files={name:checksum(folder/name) for name in ('activity.db',*config)})
        (folder/'manifest.json').write_text(json.dumps(meta),'utf8')
        verify(folder)
        return dict(path=str(folder),date=meta['date'],counts=meta['counts'])

def preview(root,folder):
    root=Path(root)
    meta=verify(folder)
    current=metrics(root/'activity.db')
    diff=[name for name in FILES[1:] if (checksum(root/name) if (root/name).exists() else None)!=meta['files'].get(name)]
    return dict(current=current,target=meta['counts'],date=meta['date'],changed=diff,token=ledger.digest(meta))

def migration_preferences(root,stage):
    # Preserve local machine bindings even if the source machine is unavailable.
    import settings
    config_path=stage/'settings.json'
    if config_path.exists():
        source=json.loads(config_path.read_text('utf8'))
        local_path=root/'settings.json'
        local=json.loads(local_path.read_text('utf8')) if local_path.exists() else {}
        clean={k:source[k] for k in settings.DEFAULTS if k in source}
        for k in ('widget_position','widget_positions','pomodoro_position','widget_click_through','auto_export_dir',
                  'auto_export_enabled','auto_review'):
            if k in settings.DEFAULTS:
                clean[k]=local.get(k,settings.DEFAULTS[k])
        config_path.write_text(json.dumps(clean,ensure_ascii=False),'utf8')
    with readonly(root/'activity.db') as present:
        local=ledger.config(present)
    with closing(sqlite3.connect(stage/'activity.db')) as migrated,migrated:
        migrated.execute('PRAGMA trusted_schema=OFF')
        if 'schema' in ledger.config(migrated):
            # Future rows on the two computers must not share the same device/ref pair.
            ledger.put(migrated,'device',uuid.uuid4().hex)
            for k in ('key','widget_key','directory','schedule','enabled_since','last'):
                ledger.put(migrated,k,local.get(k,{} if k=='last' else ''))


def restore(root,folder,token,swap=os.replace,migrate=False):
    """Called only before workers start, with application and recorder locks held."""
    root,folder=Path(root),Path(folder)
    with lock:
        meta=verify(folder)
        if ledger.digest(meta)!=token:
            raise ValueError('预览后备份已变化')
        # Read-only previews can leave WAL sidecars. Let SQLite checkpoint
        # and close them under the startup locks before swapping any files.
        live = root/'activity.db'
        if live.is_file() and not (root/'activity.db-journal').exists():
            try:
                with closing(sqlite3.connect(live, timeout=.5)) as db:
                    if db.execute("PRAGMA journal_mode").fetchone()[0] == "wal":
                        if db.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
                            raise ValueError('数据库仍在使用，无法恢复')
            except sqlite3.Error as exc:
                raise ValueError('数据库仍在使用或需要恢复日志') from exc
        if any((root/('activity.db'+suffix)).exists() for suffix in ('-wal','-shm','-journal')):
            raise ValueError('数据库仍在使用或需要恢复日志')
        safety=backup(root,root/'恢复前备份')
        stage=root/('restore-'+uuid.uuid4().hex)
        stage.mkdir()
        for name in meta['files']:
            shutil.copyfile(folder/name,stage/name)
            if checksum(stage/name)!=meta['files'][name]:
                raise ValueError('恢复副本校验失败')
        if migrate:
            migration_preferences(root,stage)
        # Never redirect future automatic backups to a path from an imported database.
        with readonly(root/'activity.db') as source:
            local=ledger.config(source)
        with closing(sqlite3.connect(stage/'activity.db')) as target,target:
            target.execute('PRAGMA trusted_schema=OFF')
            if 'schema' in ledger.config(target):
                for key,default in dict(directory='',schedule=preferences(root,local)['schedule'],
                        enabled_since='',last={},last_daily={},backup_error='').items():
                    ledger.put(target,key,local.get(key,default))
        moved=[]
        try:
            for name in FILES:
                if name == "card-display.json" and name not in meta["files"]:
                    continue
                if (root/name).exists():
                    swap(root/name,stage/('old-'+name))
                    moved.append(name)
                if name in meta['files']:
                    swap(stage/name,root/name)
            if metrics(root/'activity.db')!=meta['counts']:
                raise ValueError('恢复后复核失败')
        except Exception:
            for name in FILES:
                if name in moved:
                    os.replace(stage/('old-'+name),root/name)
                elif name not in safety_files(safety) and (root/name).exists():
                    os.replace(root/name,stage/('failed-'+name))
            raise
        return safety

def safety_files(safety):
    return json.loads((Path(safety['path'])/'manifest.json').read_text('utf8'))['files']

def due(cfg,clock):
    if not cfg.get('schedule') or not cfg.get('directory'):
        return False
    h,m=map(int,cfg['schedule'].split(':'))
    target=clock.replace(hour=h,minute=m,second=0,microsecond=0)
    if target>clock:
        target-=timedelta(days=1)
    return max(cfg.get('enabled_since',''),cfg.get('last',{}).get('date',''))<target.isoformat()

def retention(directory):
    """Keep one per recent day, week and month. Return suggestions only."""
    days,weeks,months=set(),set(),set()
    suggestions=[]
    for path in sorted(Path(directory).glob('TT-????????-??????-????????'),reverse=True):
        if not (path/'manifest.json').is_file():
            continue
        try:
            date=datetime.strptime(path.name[3:11],'%Y%m%d')
        except ValueError:
            continue
        day,week,month=date.date(),date.isocalendar()[:2],date.strftime('%Y%m')
        keep=((day not in days and len(days)<7) or (week not in weeks and len(weeks)<4) or month not in months)
        days.add(day)
        weeks.add(week)
        months.add(month)
        if not keep:
            suggestions.append(path.name)
    return suggestions

def preferences(root,cfg):
    # Respect explicit opt-outs and old manual-only destinations.
    default = '' if cfg.get('directory') else '20:00'
    return dict(directory=cfg.get('directory') or str(Path(root)/'备份'),
                schedule=cfg.get('schedule',default), last=cfg.get('last') or {},
                error=cfg.get('backup_error',''))


def daily_directory(root,dest):
    # Keep different installations independent even in a shared sync folder.
    marker=Path(root)/'backup-id.txt'
    if not marker.exists():
        with marker.open('x',encoding='ascii') as out:
            out.write(uuid.uuid4().hex)
    key=uuid.UUID(hex=marker.read_text('ascii')).hex
    return Path(dest)/('TimeTrace-Daily-'+key)


def daily_backup(root,dest,when):
    with lock:
        parent=daily_directory(root,dest)
        if parent.is_symlink() or parent.is_junction():
            raise ValueError('自动备份目录异常')
        parent.mkdir(parents=True,exist_ok=True)
        stage=parent/'writing'
        # Recover a directory swap interrupted between its two renames.
        for i in range(1,8):
            previous=parent/('previous-'+str(i))
            if not previous.exists():
                continue
            slot=parent/str(i)
            if previous.is_symlink() or previous.is_junction() or verify(previous).get('daily')!=parent.name:
                raise ValueError('自动备份目录异常')
            previous.rename(stage if slot.exists() else slot)
        slots=[]
        for i in range(1,8):
            slot=parent/str(i)
            if slot.is_symlink() or slot.is_junction():
                raise ValueError('自动备份目录异常')
            if not slot.exists():
                slots.append(('',slot))
                continue
            manifest=slot/'manifest.json'
            if manifest.is_symlink() or not manifest.is_file():
                raise ValueError('自动备份目录异常')
            meta=json.loads(manifest.read_text('utf8'))
            if meta.get('daily')!=parent.name:
                raise ValueError('自动备份目录冲突')
            slots.append((meta['date'],slot))
        today=when.date().isoformat()
        slot=next((path for date,path in slots if date[:10]==today),min(slots)[1])
        if stage.exists() and any(stage.iterdir()):
            # Only reuse our own work area, never a user-created database.
            if not (stage/'.timetrace').is_file():
                raise ValueError('自动备份暂存目录冲突')
        stage.mkdir(exist_ok=True)
        if stage.is_symlink() or stage.is_junction():
            raise ValueError('自动备份暂存目录异常')
        if not (stage/'.timetrace').exists():
            (stage/'.timetrace').touch(exist_ok=False)
        result=backup(root,parent,stage=stage,when=when)
        meta=verify(stage)
        meta['daily']=parent.name
        (stage/'manifest.json').write_text(json.dumps(meta),'utf8')
        previous=parent/('previous-'+slot.name)
        if slot.exists():
            verify(slot)
            slot.rename(previous)
        try:
            stage.rename(slot)
        except Exception:
            if previous.exists():
                previous.rename(slot)
            raise
        if previous.exists():
            previous.rename(stage)
        return dict(result,path=str(slot))


def history(root,cfg):
    root=Path(root)
    prefs=preferences(root,cfg)
    dest=Path(prefs['directory'])
    rows=[]
    with lock:
        sources=[(dest,'manual'),(root/'恢复前备份','safety'),(root/'升级前备份','upgrade'),
                 (root/'合并前备份','merge'),(root/'迁移导出','export')]
        if (root/'backup-id.txt').exists():
            sources.append((daily_directory(root,dest),'daily'))
        seen=set()
        for parent,kind in sources:
            for folder in parent.glob('[1-7]' if kind=='daily' else 'TT-????????-??????-????????'):
                if folder in seen or folder.is_symlink() or folder.is_junction():
                    continue
                seen.add(folder)
                try:
                    meta=json.loads((folder/'manifest.json').read_text('utf8'))
                    if not set(meta['files'])<=set(FILES) or 'activity.db' not in meta['files']:
                        raise ValueError()
                    size=sum((folder/n).stat().st_size for n in (*meta['files'],'manifest.json'))
                    rows.append(dict(folder=str(folder),date=datetime.fromisoformat(meta['date']).isoformat(),
                                     count=int(meta['counts'][0]),size=size,kind=kind))
                except (OSError,ValueError,KeyError,TypeError,IndexError):
                    rows.append(dict(folder=str(folder),date='',kind=kind,invalid=True))
    return dict(prefs,rows=sorted(rows,key=lambda r:r['date'],reverse=True))


def run_backup(db,root,when=None):
    dest=preferences(root,ledger.config(db))['directory']
    result=daily_backup(root,dest,when) if when else backup(root,dest)
    with db:
        ledger.put(db,'last',result)
        if when:
            ledger.put(db,'last_daily',result)
        ledger.put(db,'backup_error','')
    return result


def check_daily(path,now,notify=None):
    with closing(sqlite3.connect(path)) as db:
        cfg=ledger.config(db)
        prefs=preferences(Path(path).parent,cfg)
        last=cfg.get('last_daily') or {}
        if last.get('date'):
            # A catch-up counts for that day, even if it ran before the chosen hour.
            last=dict(date=last['date'][:10]+'T23:59:59')
        if last.get('date','')[:10]==now.date().isoformat() or not due(
                dict(prefs,last=last,enabled_since=cfg.get('enabled_since','')),now):
            return
        try:
            return run_backup(db,Path(path).parent,now)
        except Exception:
            message='备份失败，请检查目录、权限、空间和数据完整性'
            with db:
                ledger.put(db,'backup_error',message)
            if notify and not prefs['error']:
                notify(message)
            raise


def scheduled(path,stop,notify=None):
    delay=30
    while not stop.wait(delay):
        try:
            if Path(path).exists():
                check_daily(path,datetime.now(),notify)
            delay=30
        except Exception:
            import logging
            logging.getLogger("timetrace").exception("Daily backup failed")
            delay=900


def pending(root):
    from runtime import InstanceLock
    root=Path(root)
    req=root/'pending-restore.json'
    if req.exists():
        with InstanceLock('recorder'):
            args=json.loads(req.read_text('utf8'))
            os.replace(req,root/('request-'+uuid.uuid4().hex+'.json'))
            try:
                result=restore(root,args['folder'],args['token'],migrate=args.get('migrate',False))
                return '恢复成功。原数据已备份至 '+result['path']
            except Exception as exc:
                return '恢复未成功，请检查恢复前备份。'+str(exc)


class UpgradeBackupError(RuntimeError):
    pass


def prepare_release(root, version):
    # Called before initialization or pending restores, under the application lock.
    root = Path(root)
    marker = root / 'installed-version.txt'
    if marker.exists() and marker.read_text('utf8').strip() == version:
        return
    try:
        if (root / 'activity.db').exists():
            backup(root, root / '升级前备份')
        temp = root / 'installed-version.tmp'
        temp.write_text(version, encoding='utf8')
        temp.replace(marker)
    except Exception as exc:
        raise UpgradeBackupError('升级前备份未完成，请检查磁盘空间、目录权限及数据文件。') from exc
