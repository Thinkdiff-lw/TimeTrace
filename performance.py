"""Read-only projections for date navigation and daily reports."""
import json
import logging
import sqlite3
import os
import time
import threading
from collections import Counter, OrderedDict
from pathlib import Path
from contextlib import contextmanager, closing
from datetime import datetime
import ledger
import categories
import exclude
import write_buffer
from activity_data import day_bounds_ms, hour_slices, day_label, offset


@contextmanager
def snapshot(path, feature="report"):
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('BEGIN')
        started = time.perf_counter()
        try:
            yield db
        finally:
            db.rollback()
            elapsed = time.perf_counter() - started
            if elapsed >= 2:
                logging.getLogger("timetrace").warning("Slow read snapshot: %s %.2fs", feature, elapsed)


_date_cache={}
_dates_lock=threading.Lock()


def dates(path):
    if not os.path.exists(path):
        return []
    with _dates_lock,snapshot(path, "date index") as db:
        stamp,tail=token(db,path)
        if stamp is not None:
            last=db.execute("SELECT start_ts,end_ts,active_ms,app,domain FROM activity WHERE id=?",(tail,)).fetchone()
            key=(stamp,tail,last,write_buffer.position(db))
            if key in _date_cache:
                return list(_date_cache[key])
        result=_observed_dates(db)
        if stamp is not None:
            _date_cache.clear()
            _date_cache[key]=tuple(result)
        return result


def _observed_dates(db):
    found=set()
    def include(s,e,ms):
        if ms<=0:
            return
        if e<=s:
            found.add(ledger.day(s))
            return
        left=s
        while left<e:
            date=ledger.day(left)
            right=min(e,day_bounds_ms(date)[1])
            if ms*(right-s)//(e-s)>ms*(left-s)//(e-s):
                found.add(date)
            left=right

    def scan():
        cfg=ledger.config(db)
        pending=write_buffer.position(db)
        changes=ledger.latest(db) if 'schema' in cfg else {}
        privacy=cfg['privacy']
        ex=exclude._get_sets()
        def visible(app,domain):
            app,domain=app or '',domain or ''
            return (app.lower() not in ex['apps'] and
                    not any(ledger.hostmatch(domain.lower(),d) for d in ex['domains']) and
                    ledger.level(privacy,app,domain)<4)
        mask=bool(ex['apps'] or ex['domains'] or 4 in privacy.values())
        db.create_function('tt_visible',2,visible)
        where='active_ms>0'
        if mask:
            where+=' AND tt_visible(app,domain)'
        if changes:
            where+=' AND id NOT IN (SELECT source FROM tt_history)'
            for i,s,e,ms,app,domain in db.execute(
                    'SELECT id,start_ts,end_ts,active_ms,app,domain FROM activity '
                    'WHERE id IN (SELECT source FROM tt_history) AND active_ms>0'):
                if not visible(app,domain):
                    continue
                parts=changes[i][1]
                if parts is None:
                    include(s,e,ms)
                else:
                    for part in parts:
                        if not part.get('invalid'):
                            include(part['start'],part['end'],part['active_ms'])
        if pending and pending[0] not in changes:
            entry=db.execute('SELECT app,domain FROM activity WHERE id=?',(pending[0],)).fetchone()
            if entry and visible(*entry):
                include(*pending[1:4])

        # Jump to the next observed day. Only the last hour and the partial
        # long-row index can contain segments crossing the next midnight.
        short=where+' AND end_ts-start_ts<=3600000'
        sql='SELECT start_ts,end_ts,active_ms FROM activity WHERE '
        cursor=-10**16
        while True:
            first=db.execute(sql+short+' AND start_ts>=? ORDER BY start_ts LIMIT 1',(cursor,)).fetchone()
            if not first:
                break
            date=ledger.day(first[0])
            cursor=day_bounds_ms(date)[1]
            if first[1]<=cursor:
                found.add(date)
            for row in db.execute(sql+short+' AND start_ts>=? AND start_ts<? AND end_ts>?',
                                  (cursor-3600000,cursor,cursor)):
                include(*row)
            if date not in found and db.execute('SELECT 1 FROM activity WHERE '+short+
                    ' AND start_ts>=? AND start_ts<? AND end_ts<=? LIMIT 1',(first[0],cursor,cursor)).fetchone():
                found.add(date)
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='index' AND name='tt_long_end'").fetchone():
            sql='SELECT start_ts,end_ts,active_ms FROM activity INDEXED BY tt_long_end WHERE '
        for row in db.execute(sql+where+' AND end_ts-start_ts>3600000'):
            include(*row)
    scan()
    return sorted(found,reverse=True)


_stats_cache=OrderedDict()
_stats_lock=threading.Lock()


def heat_hours(path,labels,metric=''):
    return _statistics(path,labels,metric,False)


def trend_totals(path,labels):
    return _statistics(path,labels,'',True)


def _statistics(path,labels,metric,trend):
    if not labels or not os.path.exists(path):
        return {k:Counter() for k in labels} if trend else []
    with snapshot(path, "category trend" if trend else "heat map") as db:
        version,tail=token(db,path)
        pending=write_buffer.position(db)
        if version is not None:
            last=ledger.digest(db.execute('SELECT * FROM activity WHERE id=?',(tail,)).fetchone())
            key=(version,tail,last,pending,tuple(labels),metric,trend)
            with _stats_lock:
                if key in _stats_cache:
                    _stats_cache.move_to_end(key)
                    return _stats_cache[key]
        data=_aggregate(db,labels,metric,trend,pending)
        if version is not None:
            with _stats_lock:
                _stats_cache[key]=data
                while len(_stats_cache)>6:
                    _stats_cache.popitem(last=False)
        return data


def _stat_rows(db,lo,hi,pending,classified,uniform):
    """Skip detail columns only if they cannot affect visibility or classification."""
    cfg=ledger.config(db)
    ex=exclude._get_sets()
    restricted=ex['apps'] or ex['domains'] or 4 in cfg['privacy'].values()
    if 'schema' not in cfg or (classified and (cfg.get('tasks') or cfg['rules'])):
        for r in ledger.sources(db,lo,hi):
            yield r['start'],r['end'],r['active_ms'],r['category']
        return
    changed={i for i, in db.execute('SELECT DISTINCT source FROM tt_history')}
    if pending:
        changed.add(pending[0])
    fields=',a.app,a.domain' if restricted or classified else ''
    join=''
    if classified:
        fields+=',m.category'
        join=' LEFT JOIN tt_meta m ON m.id=a.id'
        index=categories.build_index(categories.load_config())
    sql=f'SELECT a.id,a.start_ts,a.end_ts,a.active_ms{fields} FROM activity a{join} WHERE a.active_ms>0 AND '
    # Split ordinary segments and older multi-hour records to use the range indexes.
    query=sql+'a.start_ts>=? AND a.start_ts<? AND (a.end_ts>? OR a.start_ts>=?) UNION ALL '+sql+(
        'a.end_ts-a.start_ts>3600000 AND a.start_ts<? AND a.end_ts>?')
    args=(lo-3600000,hi,lo,lo,lo-3600000,lo)
    if uniform and not fields:
        # Collapse only samples wholly inside an hour. Keep crossing rows
        # separate so hour_slices can distribute their original milliseconds.
        skip='WHERE id NOT IN (SELECT value FROM json_each(?))' if changed else ''
        if changed:
            args+=(json.dumps(list(changed)),)
        grouped=f'''SELECT min(start_ts),max(end_ts),sum(active_ms) FROM ({query}) {skip}
            GROUP BY (start_ts-?)/3600000,
            CASE WHEN start_ts<? OR end_ts>start_ts+3600000-(start_ts-?)%3600000
                 THEN id END'''
        for a,b,ms in db.execute(grouped,args+(lo,lo,lo)):
            yield a,b,ms,None
        rows=()
    else:
        rows=db.execute(query,args)
    if not fields:
        for i,a,b,ms in rows:
            if i not in changed:
                yield a,b,ms,None
        rows=()
    mapped={}
    for row in rows:
        if row[0] in changed:
            continue
        cat=None
        if fields:
            app,domain=row[4] or '',row[5] or ''
            pair=(app,domain)
            if pair not in mapped:
                if restricted and (app.lower() in ex['apps'] or
                        any(ledger.hostmatch(domain.lower(),x) for x in ex['domains']) or
                        ledger.level(cfg['privacy'],app,domain)==4):
                    mapped[pair]=None
                else:
                    mapped[pair]=ledger.classify(dict(app=app,domain=domain),cfg,index)[0] if classified else True
            cat=mapped[pair]
            if cat is None:
                continue
            if classified:
                cat=row[6] or cat
        yield row[1],row[2],row[3],cat
    if changed:
        # A revision may move an activity into the range from outside it.
        for r in ledger.sources(db,lo,hi,ids=changed):
            yield r['start'],r['end'],r['active_ms'],r['category']


def _aggregate(db,labels,metric,trend,pending):
    from bisect import bisect_right
    from activity_data import next_hour_ms
    minutes=offset()
    starts=[]
    buckets=[]
    days={k:Counter() if trend else [0]*24 for k in labels}
    occupied=set()
    for key in labels:
        left,end=day_bounds_ms(key,minutes)
        if trend:
            starts.append(left)
            buckets.append((key,None))
        elif end-left==86400000 and minutes%60==0:
            starts.extend(range(left,end,3600000))
            buckets.extend((key,(minutes//60+h)%24) for h in range(24))
        else:
            while left<end:
                starts.append(left)
                buckets.append((key,datetime.fromtimestamp(left/1000).hour))
                left=next_hour_ms(left)
    lo,hi=starts[0],end
    starts.append(hi)
    uniform=not trend and all(b-a==3600000 for a,b in zip(starts,starts[1:]))
    for a,b,ms,cat in _stat_rows(db,lo,hi,pending,trend or bool(metric),uniform):
        slot=bisect_right(starts,a)-1
        if a>=lo and b<=starts[slot+1]:
            key,hour=buckets[slot]
            if trend:
                days[key][cat]+=ms
            else:
                occupied.add(key)
                if not metric or cat==metric:
                    days[key][hour]+=ms
            continue
        # Preserve cumulative integer rounding, local day offsets and DST.
        for t,_,amount in hour_slices(a,b,ms,lo,hi,minutes=minutes):
            key,hour=buckets[bisect_right(starts,t)-1]
            if trend:
                days[key][cat]+=amount
            else:
                occupied.add(key)
                if not metric or cat==metric:
                    days[key][hour]+=amount
    return days if trend else [[key,days[key]] for key in labels if key in occupied]


class Day:
    def __init__(self):
        self.tasks=Counter()
        self.apps=Counter()
        self.domains=Counter()
        self.pages=Counter()
        self.cats=Counter()
        self.unknown=Counter()
        self.hours=[0]*24
        self.card_hours_index=Counter()
        self.category_hours=Counter()
        self.total=0

    def add(self,r,start,ms):
        app,domain,cat=r['app'],r['domain'],r['category']
        if app:
            self.apps[app]+=ms
            self.pages[(app,domain,r['title'])]+=ms
        if domain:
            self.domains[domain.lower().rstrip('.')]+=ms
        if not r['known'] and (domain or app):
            self.unknown[domain or app]+=ms
        self.cats[cat]+=ms
        hour=datetime.fromtimestamp(start/1000).hour
        self.hours[hour]+=ms
        self.category_hours[cat,hour]+=ms
        self.card_hours_index[hour,{'学习':0,'工作':1,'娱乐':2}.get(cat,3)]+=ms
        if r.get('task'):
            self.tasks[r['task']]+=ms
        self.total+=ms

    def copy(self):
        result=Day()
        for name,value in vars(self).items():
            setattr(result,name,value.copy() if hasattr(value,'copy') else value)
        return result


_lock=threading.RLock()
_cache=OrderedDict()
_version=None
_tail=None
hits=0
LIMIT=370
PAGE_LIMIT=24000


def trim_days():
    # Days vary widely in size. Bound retained window titles as well as dates.
    # The caller holds _lock and already owns references for this response.
    pages=sum(len(d.pages) for d in _cache.values())
    while len(_cache)>LIMIT or (len(_cache)>2 and pages>PAGE_LIMIT):
        _,old=_cache.popitem(last=False)
        pages-=len(old.pages)


def build(db,lo,hi,days,skip=None,only=None):
    minutes=offset()
    for r in ledger.sources(db,lo,hi,ids=only):
        if r['id']==skip:
            continue
        for s,e,ms in hour_slices(r['start'],r['end'],r['active_ms'],lo,hi,minutes=minutes):
            key=day_label(s,minutes=minutes)
            if key in days:
                days[key].add(r,s,ms)


def token(db,path):
    stat=os.stat(path)
    cfg=ledger.config(db)
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='tt_epoch'").fetchone():
        return None,None
    tail=db.execute('SELECT max(id) FROM activity').fetchone()[0]
    epoch=db.execute('SELECT generation FROM tt_epoch').fetchone()[0]
    revision=db.execute('SELECT max(version) FROM tt_history').fetchone()[0]
    # Keep policy/config changes and a restored file out of the previous generation.
    key=(__import__("activity_data").offset(),str(path),stat.st_ino,cfg['device'],epoch,revision,time.tzname,time.timezone,
         os.getenv('TZ'),ledger.digest([cfg.get('tasks'),cfg.get('imports_epoch'),cfg['rules'],cfg['privacy'],categories.load_config(),exclude.load_exclude()]))
    return key,tail


def daily(path,labels,cache=True):
    global _version,_tail,hits
    if not os.path.exists(path):
        return {d:Day() for d in labels}
    lo,hi=day_bounds_ms(labels[0])[0],day_bounds_ms(labels[-1])[1]
    with _lock,snapshot(path, "daily totals") as db:
        if cache:
            try:
                key,tail=token(db,path)
                if key is not None:
                    if _version!=key or _tail is None or tail is None or tail<_tail:
                        _cache.clear()
                        _version=key
                    elif tail!=_tail:
                        # Invalidate only days touched by newly settled sources.
                        # The previous last row was deliberately absent from the cache.
                        settled=db.execute("SELECT start_ts,end_ts FROM activity WHERE id>=? AND id<? LIMIT 1001",
                                           (_tail,tail)).fetchall()
                        if len(settled)>1000:
                            _cache.clear()
                        else:
                            for start,end in settled:
                                first,last=ledger.day(start),ledger.day(max(start,end-1))
                                for d in tuple(_cache):
                                    if first<=d<=last:
                                        _cache.pop(d)
                    _tail=tail
                    missing={d:Day() for d in labels if d not in _cache}
                    if missing:
                        build(db,day_bounds_ms(min(missing))[0],day_bounds_ms(max(missing))[1],missing,skip=tail)
                        _cache.update(missing)
                    else:
                        hits+=1
                    result={d:_cache[d] for d in labels}
                    for d in labels:
                        _cache.move_to_end(d)
                    trim_days()
                    # The last source is read once at its current absolute position.
                    # Published cache entries never include it, even after a flush.
                    if tail is not None:
                        live={}
                        for r in ledger.sources(db,lo,hi,ids=[tail]):
                            for s,e,ms in hour_slices(r['start'],r['end'],r['active_ms'],lo,hi):
                                d=ledger.day(s)
                                if d not in live:
                                    live[d]=result[d].copy()
                                live[d].add(r,s,ms)
                        result.update(live)
                    return result
            except (sqlite3.Error,OSError,ValueError,KeyError,RuntimeError):
                _cache.clear()
                _version=None
        result={d:Day() for d in labels}
        build(db,lo,hi,result)
        return result


_windows=OrderedDict()
_window_lock=threading.Lock()


def _segments(db,path,a,b):
    # Store only numeric positions, source coordinates and category. Titles are
    # looked up for the visible IDs after the current policy has been applied.
    key,tail=token(db,path)
    last=db.execute("SELECT end_ts,active_ms FROM activity WHERE id=?",(tail,)).fetchone()
    version=(key,tail,last,write_buffer.position(db),a,b)
    if key is not None:
        with _window_lock:
            if version in _windows:
                _windows.move_to_end(version)
                return _windows[version]
    rows=[]
    for r in ledger.sources(db,a,b):
        s,e,m=r['start'],r['end'],r['active_ms']
        left,right=max(s,a),min(b,e)
        if e<=s:
            left=right=s
            amount=m
        else:
            amount=m*(right-s)//(e-s)-m*(left-s)//(e-s)
        if amount>0:
            rows.append((left,r['id'],r['part'],right,amount,s,e,m,r['category']))
    rows.sort(key=lambda x:x[:3])
    if key is not None and len(rows)<=30000:
        with _window_lock:
            # A new live sample supersedes the old projection of this same range.
            for old in tuple(_windows):
                if old[-2:]==(a,b):
                    _windows.pop(old)
            _windows[version]=rows
            while len(_windows)>3:
                _windows.popitem(last=False)
    return rows


def window(path,date,start=None,end=None,pixels=500,offset=None,limit=20):
    """A timeline window is half-open. Bins use differences of cumulative credit."""
    lo,hi=day_bounds_ms(date)
    a=lo if start is None else max(lo,int(start))
    b=hi if end is None else min(hi,int(end))
    if b<=a:
        raise ValueError('时间窗口无效')
    width=min(1600,max(1,int(pixels)),b-a)
    detail=offset is not None
    offset=max(0,int(offset or 0))
    limit=max(1,min(80,int(limit)))
    result=dict(date=date,lo=lo,hi=hi,start=a,end=b,count=0,ms=0)
    if not os.path.exists(path):
        if detail:
            result.update(rows=[],offset=0)
        else:
            result['bins']=[]
        return result
    with snapshot(path, "timeline") as db:
        rows=_segments(db,path,a,b)
        result.update(count=len(rows),ms=sum(r[4] for r in rows))
        if detail:
            subset=rows[offset:offset+limit]
            visible={(r['id'],r['part']):r for r in ledger.sources(db,a,b,ids={x[1] for x in subset})}
            result.update(offset=offset,rows=[])
            for left,i,n,right,amount,s,e,m,cat in subset:
                r=visible.get((i,n))
                if r is not None:
                    result['rows'].append(dict(start=left,end=right,id=i,part=n,ms=amount,app=r['app'],
                                               category=cat,title=r['title'],domain=r['domain'],origin=s))
            return result
    edges=[a+(b-a)*i//width for i in range(width+1)]
    bins={}
    for left,i,n,right,amount,s,e,m,cat in rows:
        idx=((left-a+1)*width-1)//(b-a)
        while idx<width:
            stop=min(right,edges[idx+1])
            credit=m if e<=s else m*(stop-s)//(e-s)-m*(left-s)//(e-s)
            if credit:
                if idx not in bins:
                    bins[idx]=[0,0,Counter()]
                entry=bins[idx]
                entry[0]+=credit
                entry[1]+=1
                entry[2][cat]+=credit
            if stop>=right:
                break
            left=stop
            idx+=1
    result['bins']=[dict(start=edges[i],end=edges[i+1],ms=ms,count=n,category=colors.most_common(1)[0][0])
                    for i,(ms,n,colors) in sorted(bins.items())]
    return result
