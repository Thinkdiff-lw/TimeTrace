"""Verified offline merge. The local device wins conflicts, originals stay in the backup."""
from bisect import bisect_left
from contextlib import closing
from pathlib import Path
import json
import sqlite3
import shutil
from datetime import datetime
import uuid
import zipfile
import hashlib

import ledger
import snapshots
import work


def export_package(root, target):
    """Keep the verified local snapshot as a recovery point. Never overwrite an archive."""
    root,target=Path(root),Path(target)
    if target.suffix.lower()!='.zip':
        target=target.with_name(target.name+'.zip')
    if target.exists():
        raise ValueError('同名文件已存在，请换一个文件名')
    result=snapshots.backup(root,root/'迁移导出')
    source=Path(result['path'])
    meta=snapshots.verify(source)
    with zipfile.ZipFile(target,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=3) as out:
        for name in (*meta['files'],'manifest.json'):
            out.write(source/name,name)
    with zipfile.ZipFile(target) as check:
        if check.testzip() is not None:
            raise ValueError('迁移包校验失败')
    return dict(path=str(target),size=target.stat().st_size,count=meta['counts'][0])


def unpack_package(root, archive):
    """Only materialize known files, under an app-owned location. Reuse verified copies."""
    root,archive=Path(root),Path(archive)
    with snapshots.lock, zipfile.ZipFile(archive) as src:
        names=src.namelist()
        if (len(names)!=len(set(names)) or 'manifest.json' not in names or 'activity.db' not in names
                or not set(names)<=set((*snapshots.FILES,'manifest.json'))
                or src.getinfo('manifest.json').file_size>65536):
            raise ValueError('迁移包文件清单异常')
        meta=json.loads(src.read('manifest.json'))
        if (not isinstance(meta,dict) or meta.get('version')!=1 or not isinstance(meta.get('files'),dict)
                or set(meta['files'])!=set(names)-{'manifest.json'}):
            raise ValueError('迁移包版本或清单不匹配')
        datetime.fromisoformat(meta['date'])
        parent=root/'迁移导入'
        parent.mkdir(exist_ok=True)
        if parent.is_symlink() or parent.is_junction():
            raise ValueError('迁移目录异常')
        folder=parent/ledger.digest(meta)
        if folder.exists():
            for name,digest in meta['files'].items():
                with src.open(name) as stream:
                    if hashlib.file_digest(stream,'sha256').hexdigest()!=digest:
                        raise ValueError('迁移包校验失败')
            if folder.is_symlink() or folder.is_junction() or snapshots.verify(folder)!=meta:
                raise ValueError('本地迁移副本校验失败')
            return folder
        size=sum(item.file_size for item in src.infolist())
        if size>shutil.disk_usage(root).free-16*1024**2:
            raise ValueError('解包空间不足')
        stage=parent/('pending-'+uuid.uuid4().hex)
        stage.mkdir()
        for name in names:
            with src.open(name) as reader, (stage/name).open('xb') as writer:
                shutil.copyfileobj(reader,writer,1024*1024)
        snapshots.verify(stage)
        stage.rename(folder)
        return folder


def merge(root,folder,token=None):
    root,folder=Path(root),Path(folder)
    meta=snapshots.verify(folder)
    if token and shutil.disk_usage(root).free<(folder/'activity.db').stat().st_size*2+1048576:
        raise ValueError('合并空间不足')
    with snapshots.readonly(folder/'activity.db') as src, closing(sqlite3.connect(root/'activity.db')) as db, db:
        src.execute('PRAGMA trusted_schema=OFF')
        src.execute('BEGIN')
        remote=ledger.config(src)
        device=remote.get('device') or 'legacy-'+meta['files']['activity.db']
        if token:
            # Back up a committed snapshot while the reserved lock prevents new writes.
            db.execute('BEGIN IMMEDIATE')
        else:
            db.execute('BEGIN')
        cfg=ledger.config(db)
        known={(d,k) for d,k in db.execute('SELECT device,ref FROM tt_imports')}
        occupied=sorted((x['start'],x['end']) for x in ledger.sources(db))
        starts=[s for s,e in occupied]
        ends=[]
        for s,e in occupied:
            ends.append(max(ends[-1] if ends else e,e))
        conflicts=[]
        duplicate=blocked=0
        incoming=[]
        last=-1
        rows=sorted(ledger.sources(src),key=lambda r:r['start'])
        for r in rows:
            ref=f"{r['id']}.{r['part']}"
            if device==cfg['device'] or (device,ref) in known:
                duplicate+=1
                continue
            mode=ledger.level(cfg['privacy'],r['app'],r['domain'])
            if mode==4:
                blocked+=1
                continue
            ledger.mask(r,mode)
            a,b=r['start'],r['end']
            if b<=a or not 0<r['active_ms']<=b-a:
                blocked+=1
                continue
            i=bisect_left(starts,b)
            if a<last or (i and ends[i-1]>a):
                conflicts.append((a,b))
                continue
            last=b
            incoming.append((ref,r))
        signature=ledger.digest([meta,device,incoming,conflicts,duplicate,blocked])
        report=dict(device=device,folder=str(folder),token=signature,added=len(incoming),
                    ms=sum(x['active_ms'] for _,x in incoming),conflicts=len(conflicts),
                    examples=conflicts[:10],duplicates=duplicate,blocked=blocked,legacy='device' not in remote)
        if not token:
            return report
        if token!=signature or snapshots.verify(folder)!=meta:
            raise ValueError('备份或本地活动变化，请重新预览')
        if not incoming:
            return report
        safety=snapshots.backup(root,root/'合并前备份')
        batch=work.uid()
        for ref,r in incoming:
            source=db.execute("""INSERT INTO activity(start_ts,end_ts,active_ms,app,title,url,domain,is_browser)
                VALUES(?,?,?,?,?,?,?,?)""",tuple(r[k] for k in ('start','end','active_ms','app','title','url','domain','browser'))).lastrowid
            db.execute('INSERT INTO tt_meta VALUES(?,?,?,?)',(source,'离线合并',device,r['category']))
            db.execute('INSERT INTO tt_imports VALUES(?,?,?,?,?)',(device,ref,source,batch,ledger.digest(r)))
        work.save(db,'batch',dict(id=batch,device=device,count=len(incoming),stamp=ledger.now(),backup=safety['path']))
        ledger.put(db,'imports_epoch',work.uid())
        return dict(report,batch=batch,backup=safety['path'])


def undo(db,p):
    with db:
        db.execute('BEGIN IMMEDIATE')
        batches=work.items(db,'batch')
        if not batches:
            raise ValueError('没有可撤销的合并')
        batch=batches[0]
        refs=[i for i, in db.execute('SELECT source FROM tt_imports WHERE batch=?',(batch['id'],))]
        if set(refs).intersection(ledger.latest(db)):
            raise ValueError('合并后已修订，不能直接撤销')
        if not p.get('token'):
            return batch
        if p['token']!=batch['id']:
            raise ValueError('批次已变化')
        device=ledger.config(db)['device']
        db.executemany("""INSERT INTO tt_history(source,batch,stamp,action,previous,result,undo_of,device)
            VALUES(?,?,?,'unmerge','null','[]',?,?)""",
            [(i,work.uid(),ledger.now(),batch['id'],device) for i in refs])
        db.execute("UPDATE tt_imports SET ref=ref||':'||batch WHERE batch=?",(batch['id'],))
        work.save(db,'batch',dict(batch,void=True))
        ledger.put(db,'imports_epoch',work.uid())
        return True
