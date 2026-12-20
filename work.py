"""Local project ledger. All times and allocations use integer milliseconds."""
import json
import math
import sqlite3
from bisect import bisect_left
import uuid
from collections import Counter
from datetime import date, timedelta, datetime
from contextlib import closing

import activity_data as activity
import ledger

MIN=60000
DAY=timedelta(days=1)


def initialize(db,cfg):
    for sql in (
        "CREATE TABLE IF NOT EXISTS tt_switch(id INTEGER PRIMARY KEY,stamp INTEGER,task TEXT)",
        "CREATE INDEX IF NOT EXISTS tt_switch_time ON tt_switch(stamp,id)",
        "CREATE TABLE IF NOT EXISTS tt_links(source INTEGER PRIMARY KEY,task TEXT,session INTEGER)",
        "CREATE TABLE IF NOT EXISTS tt_work(seq INTEGER PRIMARY KEY,kind TEXT,uid TEXT,stamp INTEGER,body TEXT)",
        "CREATE INDEX IF NOT EXISTS tt_work_kind ON tt_work(kind,uid,seq)",
        "CREATE TABLE IF NOT EXISTS tt_notices(key TEXT PRIMARY KEY,stamp INTEGER)",
        "CREATE TABLE IF NOT EXISTS tt_imports(device TEXT,ref TEXT,source INTEGER,batch TEXT,fingerprint TEXT,PRIMARY KEY(device,ref))"):
        db.execute(sql)
    if 'work_version' not in cfg:
        ledger.put(db,'work_version',1)


def uid():
    return uuid.uuid4().hex


def save(db,kind,item):
    db.execute('INSERT INTO tt_work(kind,uid,stamp,body) VALUES(?,?,?,?)',
               (kind,item['id'],ledger.now(),json.dumps(item)))
    return item


def items(db,kind):
    query="""SELECT body FROM tt_work WHERE seq IN (
        SELECT max(seq) FROM tt_work WHERE kind=? GROUP BY uid) ORDER BY seq DESC"""
    return [x for body, in db.execute(query,(kind,)) if not (x:=json.loads(body)).get('void')]


def valid_name(name):
    if not isinstance(name,str) or not 1<=len(name.strip())<=80:
        raise ValueError('名称应为 1 至 80 字')
    return name.strip()


def positive(n,limit=1000000):
    if not isinstance(n,(int,float)) or not 0<n<=limit:
        raise ValueError('请输入有效的正数')
    return n


def switch(db,tid,now):
    db.execute('INSERT INTO tt_switch(stamp,task) VALUES(?,?)',(now,tid))
    ledger.put(db,'current',tid)
    ledger.put(db,'resume_task','')


def interval(p):
    a,b=int(p['start']),int(p['end'])
    if not 0<b-a<=31*86400000:
        raise ValueError('结束须晚于开始，单次不超过 31 天')
    return a,b


def clipped(r,a,b):
    s,e=r['start'],r['end']
    l,h=max(s,a),min(e,b)
    if e<=s:
        return r if a<=s<b else None
    if h<=l:
        return None
    m=r['active_ms']
    return dict(r,start=l,end=h,active_ms=m*(h-s)//(e-s)-m*(l-s)//(e-s))


def gaps(a,b,spans):
    left=a
    for s,e in sorted(spans):
        if s>=b:
            break
        if left<s:
            yield left,s
        left=max(left,e)
    if left<b:
        yield left,b


def spans(rows):
    return [(r['start'],r['end']) for r in rows]


def union(a,b,rows):
    return b-a-sum(y-x for x,y in gaps(a,b,spans(rows)))


def manual(db,a,b,tasks):
    for entry in items(db,'offline'):
        for s,e in entry['ranges']:
            if s<b and e>a:
                t=tasks.get(entry['task'],{})
                yield dict(entry,start=max(a,s),end=min(b,e),active_ms=min(b,e)-max(a,s),
                           app='补录',title=entry['note'],domain='',offline=True,
                           project=t.get('project',''),tags=t.get('tags',[]))


def offline(db,p,cfg,now):
    a,b=interval(p)
    if b>now:
        raise ValueError('不能补录未来时间')
    category=valid_name(p['category'])
    rows=list(ledger.sources(db,a,b))+list(manual(db,a,b,cfg.get('tasks',{})))
    ranges=list(gaps(a,b,spans(rows)))
    if not ranges:
        raise ValueError('没有可保存的空白时间')
    token=ledger.digest([a,b,ranges,category,p['task'],p['note'],p.get('replace')])
    if not p.get('token'):
        return dict(token=token,ranges=ranges,added=sum(y-x for x,y in ranges),span=b-a)
    if token!=p['token']:
        raise ValueError('活动已变化，请重新预览')
    return save(db,'offline',dict(id=uid(),ranges=ranges,category=category,task=p['task'],note=p['note'][:500]))


def blocks(rows,breaks):
    result=[]
    for r in rows:
        tid=r.get('task','')
        if (not result or not tid or result[-1]['task']!=tid or result[-1]['end']!=r['start']
                or r['start'] in breaks or result[-1]['rows'][-1].get('session')!=r.get('session')):
            result.append(dict(task=tid,start=r['start'],rows=[],active_ms=0,switches=0,apps=Counter()))
        g=result[-1]
        app=r['app'] or '仅时长'
        if g['rows'] and g['rows'][-1]['app']!=r['app']:
            g['switches']+=1
        g['rows'].append(r)
        g['apps'][app]+=r['active_ms']
        g['end']=r['end']
        g['active_ms']+=r['active_ms']
    return result


def focus(rows,events,stops,minimum,away,a,b,now):
    """Qualify whole sessions first, then allocate the selected day's share."""
    result=[]
    current=[]
    def finish(reason,at):
        if not current or sum(r['active_ms'] for r in current)<minimum:
            return
        parts=[v for r in current if (v:=clipped(r,a,b))]
        if parts:
            end=current[-1]['end']
            result.append(dict(task=current[0]['task'],start=current[0]['start'],end=end,
                               active_ms=sum(r['active_ms'] for r in parts),reason=reason,
                               interrupted=reason=='离开任务',returned=at-end if at is not None else None,
                               evidence=[r['id'] for r in parts]))
    events=sorted((s,e,v) for s,e,v in events if v in ('暂停','锁屏'))
    starts=[s for s,e,v in events]
    stops=sorted(stops)
    by_task={}
    for r in rows:
        if r.get('task'):
            by_task.setdefault(r['task'],[]).append(r)
    for group in by_task.values():
        current=[]
        for r in [*group,None]:
            if current:
                end=current[-1]['end']
                until=r['start'] if r else now
                i=bisect_left(starts,end)
                j=bisect_left(stops,end)
                hard=next((state for s,e,state in events[max(0,i-1):i+1] if s<=until and e>end),None)
                reason=('主动结束' if j<len(stops) and stops[j]<=until else hard or
                        ('离开任务' if until-end>away else ''))
                if reason or not r:
                    finish(reason or '进行中',until if r and reason=='离开任务' else None)
                    current=[]
            if r:
                current.append(r)
    return sorted(result,key=lambda x:x['start'])


def planned(day,rule):
    return rule=='每天' or (day.weekday()<5)==(rule=='工作日')


def status(goal,rows):
    used=sum(r['active_ms'] for r in rows if (goal['include'] or not r.get('offline'))
             and (not goal['project'] or r.get('project')==goal['project'])
             and (not goal['category'] or r['category']==goal['category']))
    target=goal['target']
    if goal['direction']=='至少':
        state='完成' if used>=target else '未完成'
    else:
        state='超限' if used>target else '已用完' if used==target else '预警' if used*5>=target*4 else '剩余'
    return dict(goal,used=used,state=state)


def progress(goal,rows,today):
    daily=Counter()
    details=Counter()
    coverage=set()
    first=date.fromisoformat(goal['since'])
    # Allocate overlapping project spans once, with recorded activity before manual entries.
    until=-1
    for r in sorted(rows,key=lambda x:(x['start'],bool(x.get('offline')))):
        lower=until if r.get('project')==goal['project'] else None
        if lower is not None:
            until=max(until,r['end'])
        for s,e,ms in activity.hour_slices(r['start'],r['end'],r['active_ms'],lower):
            k=ledger.day(s)
            if goal['since']<=k<=today.isoformat():
                coverage.add(k)
                if r.get('project')==goal['project']:
                    daily[k]+=ms
                    details[(k,r['task'])]+=ms
    recent=[v for k,v in daily.items() if today-30*DAY<=date.fromisoformat(k)<today and v]
    avg=sum(recent)/len(recent) if recent else 0
    total=sum(daily.values())
    left=max(0,goal['target']-total)
    streak=0
    d=today
    unknown=False
    while d>=first:
        k=d.isoformat()
        if planned(d,goal['schedule']):
            if daily[k]>=goal['minimum']:
                streak+=1
            elif d!=today:
                unknown=k not in coverage
                break
        d-=DAY
    return dict(goal,total=total,average=avg,streak=streak,unknown=unknown,
                remaining=0 if not left else math.ceil(left/avg) if avg else None,
                details=[[k,t,v] for (k,t),v in sorted(details.items())])


def plan_result(plan,rows,events,now):
    a,b=plan['start'],plan['end']
    limit=min(b,max(a,now))
    same=other=outside=0
    occupied=[]
    for r in rows:
        piece=clipped(r,a,limit)
        ms=piece['active_ms'] if piece else 0
        if piece:
            occupied.append(piece)
        if r.get('task')==plan['task']:
            same+=ms
            outside+=r['active_ms']-ms
        else:
            other+=ms
    idle=0
    for l,h in gaps(a,limit,spans(occupied)):
        idle+=union(l,h,[dict(start=s,end=e) for s,e,state in events if state in ('空闲','锁屏')])
    return dict(plan,same=same,other=other,outside=outside,idle=idle,
                unknown=max(0,limit-a-same-other-idle),future=b-limit,ratio=same/(b-a))


def remaining(timer,now):
    return max(0,timer['left']-(max(0,now-timer['since']) if timer['running'] else 0))


def pomodoro_today(db,now, hourly=False):
    """Count natural completions and clip running intervals to the configured day."""
    start,end=activity.day_bounds_ms(activity.day_label(now))
    total=count=0
    prev=None
    hour = 60 * MIN
    if hourly:
        buckets = [0] * ((end - start + hour - 1) // hour)

    def segment(t,until):
        first = max(start, t['since'])
        last = min(until, end, t['since'] + t['left'])
        if hourly:
            cursor = first
            while cursor < last:
                index = (cursor - start) // hour
                stop = min(last, start + (index + 1) * hour)
                buckets[index] += stop - cursor
                cursor = stop
        return max(0, last - first)
    # Include the last transition before midnight for an ongoing round.
    query="""SELECT body FROM tt_work WHERE kind='timer' AND seq>=COALESCE(
        (SELECT max(seq) FROM tt_work WHERE kind='timer' AND stamp<?),0) ORDER BY seq"""
    for body, in db.execute(query,(start,)):
        event=json.loads(body)
        if prev and prev['id']==event['id']:
            total+=segment(prev,min(now,event['since']))
            finish=prev['since']+prev['left']
            if event['action'] in ('到时','锁屏暂停') and not event['left'] and start<=finish<end and finish<=now:
                count+=1
        prev=event if event['kind']=='开始' and event['running'] else None
    if prev:
        total+=segment(prev,now)
    result = dict(count=count, ms=total)
    if hourly:
        result.update(start=start, hourly=buckets)
    return result


def timer_action(db,cfg,op,now,p=None):
    t=cfg.get('timer')
    if op not in ('开始','休息','继续','暂停','修改','到时','锁屏暂停','重启','结束'):
        raise ValueError('无效的计时操作')
    if op in ('开始','休息'):
        if t and t['left']:
            raise ValueError('请先结束当前轮次')
        minutes=positive(p['minutes'],1440)
        t=dict(id=uid(),kind=op,task=cfg.get('current',''),left=round(minutes*MIN),
               started=now,since=now,running=True,checkpoint=now,duration=round(minutes*MIN))
    elif t:
        t=dict(t)
        if op=='重启':
            now=t['checkpoint']
        t.update(left=remaining(t,now),running=False,since=now,checkpoint=now)
        if op=='修改':
            t['left']=round(positive(p['minutes'],1440)*MIN)
            t['duration']=t['left']
            t['running']=cfg['timer']['running']
        if op=='继续':
            t['running']=True
        if op=='结束':
            t['left']=0
    else:
        raise ValueError('没有正在进行的轮次')
    save(db,'timer',dict(t,action=op))
    ledger.put(db,'timer',t if t['left'] else None)
    return t


def restart(db):
    cfg=ledger.config(db)
    if cfg.get('timer'):
        timer_action(db,cfg,'重启',ledger.now())
    if cfg.get('current'):
        switch(db,'',ledger.now())
        ledger.put(db,'resume_task',cfg['current'])


def day_rows(db,k,cfg):
    a,b=activity.day_bounds_ms(k)
    return ledger.search(db,dict(date=k)),list(manual(db,a,b,cfg.get('tasks',{})))


def read(db,p,cfg,now):
    k=p['date']
    a,b=activity.day_bounds_ms(k)
    d=date.fromisoformat(k)
    rows,extra=day_rows(db,k,cfg)
    tasks=cfg.get('tasks',{})
    limits=cfg.get('focus',dict(minimum=15,away=120,version=1))
    state=dict(tasks=tasks,projects=cfg.get('projects',{}),current=cfg.get('current',''),
               resume=cfg.get('resume_task',''),timer=cfg.get('timer'),limits=limits,now=now,
               prompt=cfg.get('prompt',False),widget=cfg.get('widget_mode','大号'),
               widget_key=cfg.get('widget_key',''),offline=extra,
               computer=sum(r['active_ms'] for r in rows),union=union(a,b,rows+extra),
               goals=[status(g,rows+extra) for g in items(db,'goal') if planned(d,g['schedule'])],
               personal=Counter(),targets=[],plans=[],sessions=[])
    if p.get('tab')=='任务':
        state['recent']=next((tid for tid, in db.execute(
            "SELECT task FROM tt_switch WHERE task<>'' ORDER BY stamp DESC,id DESC")
            if tid in tasks and not tasks[tid].get('archived')), '')
    for r in rows+extra:
        state['personal'][r['category']]+=r['active_ms']
    events=list(db.execute('SELECT start,end,state FROM tt_events WHERE end>=? AND start<=?',(a,b)))
    state['blocks']=blocks(rows,{s for s,e,v in events}|{e for s,e,v in events})
    if p.get('tab') in ('专注','番茄钟',None) and tasks:
        all_rows=sorted((r for r in ledger.sources(db) if r.get('task')),key=lambda r:r['start'])
        breaks=list(db.execute("SELECT start,end,state FROM tt_events WHERE state IN ('暂停','锁屏')"))
        stops=[t for t, in db.execute("SELECT stamp FROM tt_switch WHERE task=''")]
        state['sessions']=focus(all_rows,breaks,stops,limits['minimum']*MIN,limits['away']*1000,a,b,now)
    for g in items(db,'target') if p.get('tab') in ('目标',None) else []:
        lo=activity.day_bounds_ms(g['since'])[0]
        hi=activity.day_bounds_ms(activity.day_label(now))[1]
        data=list(ledger.sources(db,lo,hi))+list(manual(db,lo,hi,tasks))
        state['targets'].append(progress(g,data,date.fromisoformat(activity.day_label(now))))
    for plan in items(db,'plan') if p.get('tab') in ('计划',None) else []:
        if plan['start']<b and plan['end']>a:
            left,right=min(a,plan['start']),max(b,plan['end'])
            window=[piece for r in ledger.sources(db,left,right) if (piece:=clipped(r,left,right))]
            ev=list(db.execute('SELECT start,end,state FROM tt_events WHERE end>? AND start<?',(left,right)))
            state['plans'].append(plan_result(plan,window,ev,now))
    if p.get('tab') not in (None,'项目','番茄钟','按任务'):
        state['blocks']=[]
    return state


def command(db,p,now=None):
    now=ledger.now() if now is None else now
    op=p['op']
    cfg=ledger.config(db,pulse=op=='pulse' and not (p.get('task') or p.get('project')))
    tasks=cfg.get('tasks',{})
    projects=cfg.get('projects',{})
    tid=p.get('task','')
    pid=p.get('project','')
    if tid and (tid not in tasks or tasks[tid].get('archived')):
        raise ValueError('请选择未归档的任务')
    if pid and pid not in projects:
        raise ValueError('项目不存在')
    if op=='card_timer':
        minutes=p.get('minutes',0)
        if type(minutes)!=int or minutes not in (0,15,25,45,60):
            raise ValueError('Invalid preset')
        timer=cfg.get('timer')
        if timer and minutes:
            return dict(busy=True)
        action=('暂停' if timer['running'] else '继续') if timer else '开始'
        result=timer_action(db,cfg,action,now,dict(minutes=minutes or 25))
        return dict(running=result['running'],busy=False)
    if op=='pulse':
        result=dict(timer=cfg.get('timer'),now=now,candidate=cfg.get('candidate') if cfg.get('prompt') else None)
        if p.get('stats'):
            result['focus']=pomodoro_today(db,now, hourly=p.get('hourly') is True)
        return result
    if op=='dismiss':
        if cfg.get('candidate')==p['range']:
            ledger.put(db,'candidate',None)
        return True
    if op=='read':
        return read(db,p,cfg,now)
    if op=='quick_start':
        name=valid_name(p['name'])
        if cfg.get('current'):
            raise ValueError('请先结束当前任务')
        if cfg.get('timer'):
            if not p.get('finish'):
                raise ValueError('请确认结束番茄轮次')
            timer_action(db,cfg,'结束',now)
        tid=next((k for k,t in tasks.items() if not t.get('project') and
                  not t.get('archived') and t['name']==name),None)
        if not tid:
            tid=uid()
            tasks[tid]=dict(name=name,project='',category='',tags=[])
            ledger.put(db,'tasks',tasks)
        switch(db,tid,now)
        return tid
    if op=='project':
        name=valid_name(p['name'])
        if name in projects.values():
            raise ValueError('项目已存在')
        pid=uid()
        ledger.put(db,'projects',{**projects,pid:name})
        return pid
    if op=='task':
        if not pid:
            raise ValueError('请先创建项目')
        name=valid_name(p['name'])
        if any(x['name']==name and x['project']==pid for x in tasks.values()):
            raise ValueError('该项目已有同名任务')
        if p['category']:
            ledger.validate_category(p['category'])
        tid=uid()
        tasks[tid]=dict(name=name,project=pid,category=p['category'],
                        tags=list(dict.fromkeys(valid_name(t) for t in p['tags'] if t.strip())))
        ledger.put(db,'tasks',tasks)
        return tid
    if op in ('switch','archive'):
        if op=='archive':
            tasks[tid]['archived']=True
            ledger.put(db,'tasks',tasks)
            if tid==cfg.get('resume_task'):
                ledger.put(db,'resume_task','')
            if tid!=cfg.get('current'):
                return True
            tid=''
        recovering=tid and tid==cfg.get('resume_task') and tid==(cfg.get('timer') or {}).get('task')
        if cfg.get('timer') and not recovering:
            if not p.get('finish'):
                raise ValueError('请确认结束番茄轮次')
            timer_action(db,cfg,'结束',now)
        switch(db,tid,now)
    elif op=='offline':
        return offline(db,p,cfg,now)
    elif op=='focus':
        value=dict(minimum=positive(p['minimum'],1440),away=positive(p['away'],3600),
                   version=cfg.get('focus',{}).get('version',1)+1)
        ledger.put(db,'focus',value)
        save(db,'threshold',dict(value,id=uid()))
    elif op=='timer':
        if p.get('timer_id') and p['timer_id']!=(cfg.get('timer') or {}).get('id'):
            raise ValueError('计时已结束')
        return timer_action(db,cfg,p['action'],now,p)
    elif op=='prompt':
        ledger.put(db,'prompt',bool(p['value']))
        ledger.put(db,'candidate',None)
    elif op=='widget':
        if p['mode'] not in ('小号','中号','大号','自定义','原版','极简','学习','综合','透明文字'):
            raise ValueError('组件模式无效')
        ledger.put(db,'widget_mode',p['mode'])
    elif op=='void':
        kind=p['kind']
        if kind not in ('offline','goal','target','plan'):
            raise ValueError('不能撤销该类型')
        old=next(x for x in items(db,kind) if x['id']==p['id'])
        save(db,kind,dict(old,void=True))
    elif op=='plan':
        a,b=interval(p)
        if not tid:
            raise ValueError('请选择任务')
        for old in items(db,'plan'):
            if old['id']!=p.get('id') and a<old['end'] and b>old['start']:
                raise ValueError('计划时间重叠，请调整')
        return save(db,'plan',dict(id=p.get('id') or uid(),start=a,end=b,task=tid,updated=now))
    elif op in ('goal','target'):
        schedule=p['schedule']
        if schedule not in ('每天','工作日','周末'):
            raise ValueError('计划日无效')
        goal=dict(id=uid(),version=1,schedule=schedule,project=pid,created=now)
        if op=='target':
            if not pid:
                raise ValueError('请选择项目')
            date.fromisoformat(p['since'])
            goal.update(target=max(1,round(positive(p['hours'])*60*MIN)),since=p['since'],
                        minimum=round(positive(p['minimum'])*MIN),
                        marks=sorted(set(positive(x) for x in p['marks'])))
        else:
            if p['direction'] not in ('至少','不超过'):
                raise ValueError('请选择方向')
            for clock in [p['remind'],p['quiet'],p['until']]:
                datetime.strptime(clock,'%H:%M')
            goal.update(target=max(1,round(positive(p['minutes'],1440)*MIN)),direction=p['direction'],
                        category=p['category'],include=bool(p['include']),remind=p['remind'],
                        quiet=p['quiet'],until=p['until'])
        return save(db,op,goal)
    else:
        raise ValueError('无此操作')
    return True


def call(path,p):
    with closing(sqlite3.connect(path)) as db,db:
        db.execute('BEGIN' if p['op'] in ('read','pulse') else 'BEGIN IMMEDIATE')
        return command(db,p)


def notifications(db,now):
    cfg=ledger.config(db)
    k=activity.day_label(now)
    today=date.fromisoformat(k)
    clock=datetime.fromtimestamp(now/1000).strftime('%H:%M')
    messages=[]
    def emit(key,text):
        if db.execute("INSERT OR IGNORE INTO tt_notices VALUES(?,?)",(key,now)).rowcount:
            messages.append(text)
    goals=items(db,'goal')
    if goals:
        rows,extra=day_rows(db,k,cfg)
        for g in goals:
            start,end=g['quiet'],g['until']
            quiet=start<=clock<end if start<=end else clock>=start or clock<end
            if quiet or not planned(today,g['schedule']):
                continue
            state=status(g,rows+extra)['state']
            if state=='剩余' or (state=='未完成' and clock<g['remind']):
                continue
            label=g['category'] or cfg.get('projects',{}).get(g['project'],'全部活动')
            emit(g['id']+k+state,label+' · '+state)
    for goal in items(db,'target'):
        lo,hi=activity.day_bounds_ms(goal['since'])[0],activity.day_bounds_ms(k)[1]
        data=list(ledger.sources(db,lo,hi))+list(manual(db,lo,hi,cfg.get('tasks',{})))
        total=progress(goal,data,today)['total']
        for mark in goal['marks']:
            if total>=mark*3600000:
                emit(goal['id']+str(mark),cfg['projects'][goal['project']]+f' · 达到 {mark} 小时')
    return messages


def heartbeat(db,now,locked):
    cfg=ledger.config(db)
    timer=cfg.get('timer')
    if timer and timer['running']:
        if locked or not remaining(timer,now):
            t=timer_action(db,cfg,'锁屏暂停' if locked else '到时',now)
            if not t['left']:
                return '休息结束' if t['kind']=='休息' else '专注轮次结束，请起身休息'
        elif now-timer['checkpoint']>=5000:
            ledger.put(db,'timer',dict(timer,checkpoint=now))
    return ''


def worker(path,stop,live,notify):
    with closing(sqlite3.connect(path)) as db:
        while not stop.wait(1):
            try:
                if not db.execute("SELECT 1 FROM tt_config WHERE key='timer' AND value!='null'").fetchone():
                    continue
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    message=heartbeat(db,ledger.now(),live.get('locked',False))
                if message:
                    notify(message)
            except (sqlite3.Error,OSError):
                continue

def widget(path,live,mode=None):
    import performance
    import settings
    with performance.snapshot(path, "widget config") as db:
        cfg=ledger.config(db)
        mode=mode or cfg.get('widget_mode','大号')
        private=live.get('locked') or live.get('excluded') or live.get('health')!='running'
        result=dict(mode=mode,hidden=bool(private),limit=settings.get('sedentary_minutes',60)*60)
    # Close the config snapshot before daily() opens another connection or icons touch the OS.
    if mode in ('大号','中号','小号','自定义'):
        import goals,dashboard
        k=activity.day_label()
        import card_options
        yesterday=(date.fromisoformat(k)-timedelta(days=1)).isoformat()
        days=performance.daily(path,[yesterday,k])
        day,prior=days[k],days[yesterday]
        stats=dashboard.sedentary_stats(k) or {}
        result['card']=dict(total=day.total/1000,study=day.cats['学习']/1000,
            goal=goals.load_goals().get('学习',0)*60,
            apps=[] if live.get('locked') or live.get('excluded') else
                [[app,ms/1000] for app,ms in day.apps.most_common(4)],
            hours=[[day.card_hours_index[h,c]/1000 for c in range(4)] for h in range(24)],
            rest=dict(stale=stats.get('stale',True),sit_s=stats.get('sit_s',0),breaks=stats.get('breaks',0)))
        card=result['card']
        timer=cfg.get('timer')
        card['timerStatus']=('running' if timer['running'] else 'paused') if timer else 'idle'
        if (mode=='自定义' or settings.get('pomodoro_card',False)) and not private:
            with performance.snapshot(path, "widget focus") as focus_db:
                card['focus']=pomodoro_today(focus_db,ledger.now())
        card.update(options=card_options.preferences(),icons=card_options.icons(card['apps']),
                    work=day.cats['工作']/1000,
                    previous=[prior.total/1000,prior.cats['学习']/1000,prior.cats['工作']/1000],
                    limit=result['limit'] if settings.get('sedentary_enabled',True) else 0)
        if mode=='自定义':
            opts=card['options']
            opts['custom']=True
            opts['主题']=opts['layout']['theme']
            opts['透明度']=opts['layout']['opacity']
            opts['主指标']='屏幕时间'
        return result
    if private or mode not in ('学习','综合'):
        return result
    category='学习' if mode=='学习' else '工作'
    k=activity.day_label()
    current=performance.daily(path,[k])[k]
    result.update(name=category,ms=current.cats[category],goal='')
    return result
