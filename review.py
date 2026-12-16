"""Desktop-only calendar, aggregate views and local Markdown reports."""
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
import calendar
import categories
import html
import re
import time

import activity_data as activity
import goals
import ledger
import performance
import settings

DAY = timedelta(days=1)


def labels(a,b):
    if not 0 <= (b-a).days <= 730:
        raise ValueError('区间应在 1 至 731 天之间')
    return [(a+i*DAY).isoformat() for i in range((b-a).days+1)]


def period(d,kind):
    if kind=='周':
        a=d-d.weekday()*DAY
        return a,a+6*DAY
    if kind=='月':
        return d.replace(day=1),d.replace(day=calendar.monthrange(d.year,d.month)[1])
    if kind=='年':
        return date(d.year,1,1),date(d.year,12,31)
    return d,d


def duration(ms):
    return f'{ms//3600000}时{ms//60000%60:02}分{ms%60000/1000:06.3f}秒'


def delta(x,y):
    if x is None or y is None:
        return '无可比记录'
    if x==y:
        return '持平'
    return ('增加' if x>y else '减少')+duration(abs(x-y))+('（新增）' if not y else f'（{(x-y)/y:+.1%}）')


def markdown_label(value):
    # Keep window titles literal even in Markdown viewers with HTML enabled.
    text=html.escape(' '.join(value.splitlines()),quote=False)
    return re.sub(r'([\\`*_{}\[\]()!|])', r'\\\1',text)


def report(path,d,kind,visual=False):
    a,b=period(d,kind)
    today=date.fromisoformat(activity.day_label())
    days=labels(a,b)
    previous=period(a-DAY,kind)
    base=labels(*previous)
    elapsed=max(0,min(len(days),(today-a).days+1))
    base=base[:elapsed] if today<=b else base
    stats=performance.daily(path,base+days)
    covered=[stats[k] for k in days[:elapsed] if stats[k].total]
    prev=sum(stats[k].total for k in base)
    total=sum(x.total for x in covered)
    n=activity.offset()
    import localization
    en=localization.english()
    if en:
        period_name={'日':'Daily','周':'Weekly','月':'Monthly','年':'Yearly'}[kind]
        def elapsed_text(ms):
            return f'{ms//3600000}h {ms//60000%60:02}m {ms%60000/1000:06.3f}s'
        lines=[f'# TimeTrace · {period_name} report  {a} — {b}', '',
               f'Generated {datetime.now():%Y-%m-%d %H:%M:%S} local time · Day starts at {n//60:02}:{n%60:02}',
               '', 'Active computer time only. Includes edits and privacy filters.', '',
               f'Days with activity: {len(covered)}/{len(days)}. Missing elapsed days: {elapsed-len(covered)}.'+
               (' Period in progress.' if b>=today else ''), '',
               'Active time: '+elapsed_text(total) if covered else 'No records']
        if base:
            change='No comparable data'
            if total and prev:
                change=elapsed_text(abs(total-prev))+f' ({(total-prev)/prev:+.1%})'
            lines+=['',f'Change vs {base[0]} — {base[-1]}: {change}']
    else:
        lines=[f'# TimeTrace · {kind}报  {a} — {b}', '',
               f'生成于 {datetime.now():%Y-%m-%d %H:%M:%S} · 本地 {time.tzname[0]} · 日界线 {n//60:02}:{n%60:02}',
               '','当前有效修订与分类 · 已按隐私设置过滤 · 仅电脑有效时间',
               '',f'有记录 {len(covered)}/{len(days)} 天，已过日期缺失 {elapsed-len(covered)} 天。'+
               ('周期未结束，截至生成时刻。' if b>=today else ''),
               '', '有效合计 '+duration(total) if covered else '无记录']
        if base:
            lines+=['',f'对比 {base[0]} — {base[-1]}（按日合计） '+delta(total or None,prev or None)]
    if covered:
        for title,attr in [('时间用途','cats'),('主要应用','apps'),('网站','domains'),('主要窗口与页面','pages')]:
            counts=Counter()
            for x in covered:
                counts.update(getattr(x,attr))
            if counts:
                if en:
                    title={'cats':'Categories','apps':'Top apps','domains':'Websites','pages':'Windows and pages'}[attr]
                lines+=['','## '+title,'']
                for k,v in counts.most_common(10):
                    name=" · ".join(filter(None,k)) if isinstance(k,tuple) else k
                    if en and attr=='cats' and name in categories.DEFAULTS:
                        name=localization.label(name)
                    lines.append(f'- {markdown_label(name)}  {elapsed_text(v) if en else duration(v)}')
        hours=[sum(x.hours[i] for x in covered) for i in range(24)]
        lines+=['',('Peak hours: ' if en else '累计最多的时段起点 ')+ (', ' if en else '、').join(f'{i:02}:00' for i,v in enumerate(hours) if v==max(hours))]
        for cat,limit in goals.load_goals().items():
            if limit:
                met=sum(x.cats[cat]<limit*60000 for x in covered)
                if en:
                    name=localization.label(cat) if cat in categories.DEFAULTS else cat
                    lines+=['',f'{markdown_label(name)} · Daily limit {limit} min, below limit on {met}/{len(covered)} tracked days (including partial days)']
                    continue
                lines+=['',f'{markdown_label(cat)} · 每日上限 {limit} 分钟，未触及上限 {met}/{len(covered)} 个记录日（含未结束日）']
    body='\n'.join(lines)
    if not visual or kind not in ('周','月'):
        return body
    import card_options
    # Windows process names can vary in case between sessions.
    names={}
    def merged(items):
        result=Counter()
        for name,ms in items.items():
            result[names.setdefault(name.casefold(),name)]+=ms
        return result
    apps=Counter()
    cats=Counter()
    for x in covered:
        apps.update(merged(x.apps))
        cats.update(x.cats)
    colors=categories.load_colors()
    parts=[]
    for name,ms in cats.most_common():
        color=colors.get(name,'')
        parts.append([localization.label(name) if en and name in categories.DEFAULTS else name,
                      ms,color if re.fullmatch('#[0-9a-fA-F]{6}',color) else '#8893a5'])
    rows=[dict(date=k,total=stats[k].total,apps=merged(stats[k].apps).most_common(5)) if i<elapsed
          else dict(date=k,total=None,apps=[]) for i,k in enumerate(days)]
    return dict(body=body,days=rows,total=total,count=len(covered),prev=prev,
                partial=today<=b,apps=apps.most_common(5),cats=parts,icons=card_options.icons(apps.most_common(16)))


def save(path,d,kind,body,auto=False):
    folder=Path(path).parent/'reports'
    folder.mkdir(exist_ok=True)
    boundary=activity.offset()
    version='-auto-v1'+(f'-start{boundary}' if boundary else '')
    stem=f'TimeTrace-{period(d,kind)[0]}-{kind}报'+(version if auto else '')
    for i in range(10000):
        target=folder/(stem+(f'-{i}' if i else '')+'.md')
        if auto and target.exists():
            return
        try:
            if body is None:
                body=report(path,d,kind)
            with target.open('x',encoding='utf8') as f:
                f.write(body)
            return str(target)
        except FileExistsError:
            continue
    raise ValueError('同名文件过多')


def scheduled(path):
    d=date.fromisoformat(activity.day_label())-DAY
    for kind in '周月':
        save(path,period(d+DAY,kind)[0]-DAY,kind,None,True)


def query(path,p):
    mode=p['mode']
    d=date.fromisoformat(p['date'])
    today=date.fromisoformat(activity.day_label())
    metric=p.get('metric','')
    if mode=='报告':
        kind=p['kind']
        if kind not in ('日','周','月','年'):
            raise ValueError('周期无效')
        if p.get('body'):
            return save(path,d,kind,p['body'])
        return report(path,d,kind,p.get("visual",False))
    if mode=='起点':
        n=int(p['minutes'])
        if not 0<=n<1440:
            raise ValueError('请选择起点')
        if p.get('apply'):
            settings.set_value('day_start',n)
            return True
        with performance.snapshot(path) as db:
            def total(label,minutes):
                lo,hi=activity.day_bounds_ms(label,minutes)
                return sum(ms for r in ledger.sources(db,lo,hi) for _,_,ms in
                           activity.hour_slices(r['start'],r['end'],r['active_ms'],lo,hi))
            return [[k,total(k,activity.offset()),total(k,n)] for k in labels(d-DAY,d)]
    if mode=='日历':
        keys=labels(*period(d,p['kind']))
        with performance.snapshot(path) as db:
            result=[]
            for k in keys:
                lo,hi=activity.day_bounds_ms(k)
                rows=ledger.search(db,dict(date=k))
                events=list(db.execute("SELECT start,end,state FROM tt_events WHERE start<? AND end>? AND state!='计时'",(hi,lo)))
                import work
                offline=[]
                plans=[]
                cfg=ledger.config(db)
                if cfg.get('work_version'):
                    offline=list(work.manual(db,lo,hi,cfg.get('tasks',{})))
                    plans=[x for x in work.items(db,'plan') if x['start']<hi and x['end']>lo]
                result.append(dict(date=k,lo=lo,hi=hi,events=events,rows=rows,offline=offline,plans=plans))
        if result and p.get('icons'):
            from collections import Counter
            import card_options
            usage=Counter()
            for day in result:
                for row in day['rows']:
                    if row['app']:
                        usage[row['app']]+=row['active_ms']
            result[0]['icons']=card_options.icons(usage.most_common(12))
        return result
    if mode in ('年度','时段') and p.get('heatmap'):
        if mode=='年度':
            start,end=period(d,'年')
        else:
            span=int(p['span'])
            if span not in (30,90):
                raise ValueError('请选择 30 或 90 天')
            end=min(today-DAY,d)
            start=end-(span-1)*DAY
        keys=labels(start,end)
        rows=performance.heat_hours(path,[k for k in keys if k<=today.isoformat()],metric)
        return dict(start=keys[0],end=keys[-1],today=today.isoformat(),rows=rows)
    if mode=='年度':
        keys=labels(*period(d,'年'))
        stats=performance.daily(path,keys)
        return [[k,None if not x.total else x.cats[metric] if metric else x.total] for k in keys for x in [stats[k]]]
    if mode=='时段':
        if int(p['span']) not in (30,90):
            raise ValueError('请选择 30 或 90 天')
        end=min(today-DAY,d)
        keys=labels(end-(int(p['span'])-1)*DAY,end)
        groups=[dict(days=[],hours=[0]*24) for _ in range(7)]
        with performance.snapshot(path) as db:
            seen=set()
            lo,hi=activity.day_bounds_ms(keys[0])[0],activity.day_bounds_ms(keys[-1])[1]
            for r in ledger.sources(db,lo,hi):
                for s,_,ms in activity.hour_slices(r['start'],r['end'],r['active_ms'],lo,hi):
                    key=ledger.day(s)
                    g=groups[date.fromisoformat(key).weekday()]
                    if key not in seen:
                        g['days'].append(key)
                        seen.add(key)
                    if not metric or metric==r['category']:
                        g['hours'][datetime.fromtimestamp(s/1000).hour]+=ms
        return groups
    if mode=='对比':
        now=datetime.now()
        kind=p['kind']
        if kind=='自定义':
            left=labels(d,date.fromisoformat(p['end']))
            right=labels(date.fromisoformat(p['base']),date.fromisoformat(p['until']))
        elif kind=='工作日与周末':
            keys=labels(d-29*DAY,d)
            left=[k for k in keys if date.fromisoformat(k).weekday()<5]
            right=[k for k in keys if k not in left]
        elif kind in ('上周','上月'):
            a,b=period(d,kind[-1])
            c,e=period(a-DAY,kind[-1])
            size=min((b-a).days,(e-c).days,(d-a).days if p['same'] else 366)
            left,right=labels(a,a+size*DAY),labels(c,c+size*DAY)
        else:
            left,right=[d.isoformat()],[(d-DAY).isoformat()]
        with performance.snapshot(path) as db:
            def measure(keys,cut):
                allowed=set(keys)
                amounts={}
                spans=[]
                for k in keys:
                    lo,hi=activity.day_bounds_ms(k)
                    if cut and k==keys[-1]:
                        # Both intervals use the same clock reading.
                        t=datetime.combine(date.fromisoformat(k)+(now.date()-today),now.time())
                        hi=min(hi,int(t.timestamp()*1000))
                    spans.append((lo,hi))
                for r in ledger.sources(db,spans[0][0],spans[-1][1]):
                    for s,_,ms in activity.hour_slices(r['start'],r['end'],r['active_ms'],spans[0][0],spans[-1][1]):
                        k=ledger.day(s)
                        if k in allowed:
                            amounts[k]=amounts.get(k,0)+(ms if not metric or metric==r['category'] else 0)
                return dict(keys=keys,values=amounts,total=sum(amounts.values()) if amounts else None,
                            until=datetime.fromtimestamp(spans[-1][1]/1000).isoformat(timespec='seconds'))
            result=[]
            cut=p['same'] and left[-1]==today.isoformat() and kind!='工作日与周末'
            for keys in (left,right):
                result.append(measure(keys,cut))
            return dict(groups=result,delta=delta(*(g['total'] for g in result)))
    raise ValueError('未知统计方式')
