"""Versioned overlays. No UPDATE or DELETE against raw activity."""
import json
import time
import hashlib
import uuid
from collections import Counter
from datetime import datetime
from urllib.parse import urlsplit
from pathlib import Path
import categories
import exclude
import write_buffer

def now():
    return time.time_ns() // 1000000

def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()

def initialize(db, fresh=False):
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS tt_config(key TEXT PRIMARY KEY,value TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS tt_meta(id INTEGER PRIMARY KEY,reason TEXT,basis TEXT,category TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS tt_events(start INTEGER,end INTEGER,state TEXT,browser TEXT)")
        db.execute("""CREATE TABLE IF NOT EXISTS tt_history(
            version INTEGER PRIMARY KEY, source INTEGER,batch TEXT,stamp INTEGER,
            action TEXT,previous TEXT,result TEXT,undo_of TEXT,device TEXT)""")
        db.execute("CREATE INDEX IF NOT EXISTS tt_source ON tt_history(source,version)")
        for k,v in dict(schema=1, device=uuid.uuid4().hex, audio='safe' if fresh else 'compat',
                        privacy={'*':int(fresh)}, rules=[]).items():
            db.execute("INSERT OR IGNORE INTO tt_config VALUES(?,?)",(k,json.dumps(v)))
        cfg=config(db)
        import work
        work.initialize(db,cfg)
        if cfg.get("projection_version",1)!=1:
            raise ValueError("统计索引版本不兼容")
        db.execute("INSERT OR IGNORE INTO tt_config VALUES('projection_version','1')")
        db.execute("CREATE INDEX IF NOT EXISTS tt_long_end ON activity(end_ts) WHERE end_ts-start_ts>3600000")
        db.execute("CREATE INDEX IF NOT EXISTS tt_bounds ON activity(start_ts,end_ts,active_ms) WHERE active_ms>0")
        db.execute("CREATE TABLE IF NOT EXISTS tt_epoch(generation INTEGER NOT NULL)")
        db.execute("INSERT INTO tt_epoch SELECT 0 WHERE NOT EXISTS(SELECT 1 FROM tt_epoch)")
        for event,condition in (("UPDATE","WHEN OLD.id!=(SELECT max(id) FROM activity)"),
                                ("DELETE",""),("INSERT","WHEN NEW.id!=(SELECT max(id) FROM activity)")):
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS tt_epoch_{event} AFTER {event} ON activity
                {condition} BEGIN UPDATE tt_epoch SET generation=generation+1; END""")

def config(db, *, recorder=False, pulse=False):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='tt_config'").fetchone():
        return dict(privacy={'*':0},rules=[],audio='compat')
    sql = "SELECT key,value FROM tt_config"
    if recorder:
        sql += " WHERE key IN ('schema','work_version','privacy','audio','rules','prompt')"
    elif pulse:
        sql += " WHERE key IN ('schema','work_version','timer','candidate','prompt')"
    cfg={k:json.loads(v) for k,v in db.execute(sql)}
    if cfg.get('work_version',1)!=1:
        raise ValueError('项目数据版本不兼容')
    if cfg.get('schema')!=1:
        raise ValueError('数据版本不兼容')
    return cfg

def put(db,key,value):
    db.execute("INSERT OR REPLACE INTO tt_config VALUES(?,?)",(key,json.dumps(value)))

def hostmatch(domain, pattern):
    domain=domain.rstrip(".")
    pattern=pattern.rstrip(".")
    return domain==pattern or domain.endswith('.'+pattern)

def level(policy,app,domain):
    app,domain=app.lower(),domain.lower()
    return max([policy.get('*',0),policy.get('app:'+app,0)] + [
        v for k,v in policy.items() if k.startswith('domain:') and hostmatch(domain,k[7:])])

def sanitize(url,mode):
    if not url or mode>=2:
        return ''
    try:
        u=urlsplit(url)
        if not u.hostname or u.scheme not in ('http','https') or any(c.isspace() or c=='\\' for c in url):
            return ''
        port=u.port
        if not mode:
            return url
        return u._replace(netloc=u.netloc.rsplit('@',1)[-1],query='',fragment='').geturl()
    except ValueError:
        return ''

def mask(row,mode):
    row['url']=sanitize(row['url'],mode)
    if mode>=2:
        row.update(title='',note='')
    if mode>=3:
        row.update(app='',domain='',browser=False)
    return row

# These are optional drafts. Saved versions keep their original keywords.
CONTENT_PRESETS = {
    '学习': '教程|公开课|入门课程|课程笔记|考试复习|考研|教学视频|tutorial|lecture notes|课程讲义|历年真题|知识点总结|刷题笔记|解题思路|单词复习|在线课程|课堂笔记|期末复习|网课回放',
    '工作': '项目周报|工作周报|需求评审|会议纪要|项目排期|代码审查|pull request|code review|需求文档|产品需求说明|项目进度|迭代计划|缺陷跟踪|上线清单|测试报告|客户报价单|会议记录|合并请求',
    '娱乐': '游戏实况|游戏解说|综艺节目|电影解说|搞笑合集|直播回放|游戏直播|哔哩哔哩直播|游戏集锦|赛事回放|番剧更新|影视解说|综艺片段',
    '社交': '微信聊天记录|群聊消息|好友申请|私信列表|群聊列表',
}

def content_word(rule, row):
    title = row['title'].casefold()
    if not title:
        return ''
    return next((word for word in rule['pattern'].split('|') if word and word.casefold() in title), '')


def matches(rule,row):
    k,p=rule['kind'],rule['pattern'].casefold()
    d=row['domain'].lower()
    if k=='remember':
        scope=rule['host']
        return row['title']==rule['pattern'] and (
            'domain:'+d==scope if d else 'app:'+row['app'].casefold()==scope)
    if k=='content':
        return bool(content_word(rule,row))
    if k=='title':
        return p in row['title'].casefold() and (not rule.get('host') or hostmatch(d,rule['host']))
    if k=='exact':
        return row['title']==rule['pattern']
    if k=='path':
        return bool(row['url']) and hostmatch(d,rule['host']) and (
            urlsplit(row['url']).path.rstrip('/')+'/').startswith(rule['pattern'].rstrip('/')+'/')
    return hostmatch(d,p) if k=='domain' else row['app'].casefold()==p

def classify(row,cfg,index,manual=None):
    if manual:
        return manual,True,'人工指定'
    if row.get('fixed'):
        return row['fixed'],True,'仅统计'
    domain_match=categories.categorize(row['domain'].lower(),index)
    for kind in ('remember','title','exact','path','domain','app','content'):
        if kind=='app' and domain_match[1]:
            continue
        hits={}
        for r in cfg['rules']:
            if r['kind']!=kind or not r['since']<=row['origin']<r.get('until',10**16):
                continue
            if kind=='content':
                word=content_word(r,row)
                if word:
                    hits.setdefault(r['category'],word)
            elif matches(r,row):
                if kind=='remember':
                    return r['category'],True,'已记住同来源标题'
                return r['category'],True,kind+' · '+r['pattern']
        if kind=='content' and len(hits)==1:
            category,word=next(iter(hits.items()))
            return category,True,'标题关键词 · '+word
    reason=''
    if len(hits)>1:
        reason='关键词冲突（'+'、'.join(cat+' · '+word for cat,word in hits.items())+'），沿用'
    if domain_match[1]:
        return domain_match[0],True,reason+'当前映射 · '+row['domain']
    cat,hit=categories.categorize(row['app'].lower(),index)
    if hit:
        return cat,True,reason+'当前映射 · '+row['app']
    return '其他',False,reason+'未分类'

def latest(db,ids=None):
    if ids is not None:
        # Seek the newest version per requested source via tt_source(source,version).
        # A card refresh normally needs just the current foreground row.
        query='''SELECT source,version,result FROM tt_history WHERE version IN (
                 SELECT (SELECT version FROM tt_history WHERE source=j.value
                         ORDER BY version DESC LIMIT 1) FROM json_each(?) AS j)'''
        return {i:(v,json.loads(data)) for i,v,data in db.execute(query,(json.dumps(ids),))}

    return {i:(v,json.loads(data)) for i,v,data in db.execute(
        'SELECT source,version,result FROM tt_history WHERE version IN (SELECT max(version) FROM tt_history GROUP BY source)')}

def sources(db,lower=None,upper=None,raw=False,overrides=None,ids=None):
    cfg=config(db)
    modern='schema' in cfg
    if ids is not None:
        ids=list(ids)
    changes=latest(db,ids) if modern else {}
    if overrides:
        changes.update({i:(0,parts) for i,parts in overrides.items()})
    index=categories.build_index(categories.load_config())
    mapped={}
    meta='m.reason,m.basis,m.category' if modern else 'NULL,NULL,NULL'
    join=' LEFT JOIN tt_meta m ON a.id=m.id ' if modern else ' '
    tasks=cfg.get('tasks',{})
    if tasks:
        join+=' LEFT JOIN tt_links l ON l.source=a.id '
        meta+=',l.task,l.session'
    else:
        meta+=',NULL,NULL'
    bounds=(lower if lower is not None else -10**16,upper if upper is not None else 10**16)
    lo,hi=bounds
    ex=exclude._get_sets()
    pending=write_buffer.position(db)
    if ids is not None:
        scope='a.id IN (SELECT value FROM json_each(?))'
        args=[json.dumps(ids)]
    elif lower is not None:
        # Only long legacy segments can start more than an hour before the range.
        scope="""a.id IN (SELECT id FROM activity WHERE start_ts>=? AND start_ts<?
               AND (end_ts>? OR start_ts>=?) UNION ALL SELECT id FROM activity
               WHERE end_ts-start_ts>3600000 AND end_ts>? AND start_ts<?"""
        args=[lo-3600000,hi,lo,lo,lo,lo-3600000]
        if changes:
            scope+=' UNION ALL SELECT source FROM tt_history'
        scope+=')'
    else:
        scope='start_ts<?'
        args=[hi]
    query=f"""SELECT a.id,start_ts,end_ts,active_ms,app,title,url,domain,is_browser,{meta}
              FROM activity a{join}WHERE (active_ms>0 OR a.id=?) AND {scope} ORDER BY start_ts,a.id"""
    args.insert(0,pending[0] if pending else None)
    for i,s,e,ms,app,title,url,domain,browser,reason,basis,fixed,task,session in db.execute(query,args):
        if pending and (i,s)==pending[:2] and pending[2]>=e:
            e,ms=pending[2:4]
        if ms<=0:
            continue
        app,domain=app or '',domain or ''
        mode=level(cfg['privacy'],app,domain)
        if mode==4 or app.lower() in ex['apps'] or any(hostmatch(domain.lower(),d) for d in ex['domains']):
            continue
        ver,parts=changes.get(i,(0,None))
        original=dict(start=s,end=e,active_ms=ms)
        if raw or parts is None:
            parts=[original]
        for n,part in enumerate(parts):
            if part.get('invalid') or part['start']>=hi or max(part['end'],part['start']+1)<=lo:
                continue
            row=dict(part,id=i,version=ver,part=n,origin=s,app=app,title=title or '',url=url or '',
                     domain=domain,browser=bool(browser),reason=reason or '未知',basis=basis or '未知',fixed=fixed)
            mask(row,min(mode,2))
            tid=part.get('task',task) or ''
            info=tasks.get(tid,{})
            if tid:
                row.update(task=tid,session=session,project=info.get('project',''),tags=info.get('tags',[]))
            if info.get('category') and not part.get('manual'):
                cat,hit,why=info['category'],True,'任务默认用途'
            elif not cfg['rules'] and not part.get('manual') and not fixed:
                key=(row['app'],row['domain'])
                if key not in mapped:
                    mapped[key]=classify(row,cfg,index)
                cat,hit,why=mapped[key]
            else:
                cat,hit,why=classify(row,cfg,index,part.get('manual'))
            row.update(category=cat,known=hit,why=why,mode=mode)
            if mode>=3:
                row['why']='仅统计'
                mask(row,3)
            yield row

def fold(rows,seconds):
    threshold=seconds*1000
    runs=[]
    def key(r):
        return tuple(r.get(k) for k in ('app','domain','title','category','known','task'))
    def linked(a,b):
        return (a['end']==b['start'] and not b.get('boundary') and
                a.get('task')==b.get('task') and a.get('day')==b.get('day'))
    for r in rows:
        if threshold and runs and linked(runs[-1][-1],r) and key(runs[-1][0])==key(r):
            runs[-1].append(r)
        else:
            runs.append([r])
    def span(run):
        return run[-1]['end']-run[0]['start']
    i=0
    while i<len(runs):
        group=list(runs[i])
        main=group[0]
        aux=0
        i+=1
        if threshold and span(group)>=threshold:
            j=i
            middle=0
            while j<len(runs) and linked(runs[j-1][-1],runs[j][0]):
                r=runs[j][0]
                if key(r)==key(main) and span(runs[j])>=threshold:
                    for run in runs[i:j]:
                        aux+=sum(x['active_ms'] for x in run)
                        group.extend(run)
                    group.extend(runs[j])
                    i=j=j+1
                    middle=0
                    continue
                middle+=span(runs[j])
                if middle>=threshold or (r['known'] and (not main['known'] or r['category']!=main['category'])):
                    break
                j+=1
        yield dict(main,end=group[-1]['end'],active_ms=sum(x['active_ms'] for x in group),children=group,aux=aux)

def day(ts):
    from activity_data import day_label
    return day_label(ts)

def search(db,p):
    from activity_data import day_bounds_ms,hour_slices
    lo=day_bounds_ms(p['date'])[0]
    hi=day_bounds_ms(p.get('to') or p['date'])[1]
    if hi<=lo:
        raise ValueError('结束日不能早于开始日')
    rows=[]
    for r in sources(db,lo,hi,p.get('raw')):
        # Legacy hour slices belong to the same source. Filter after daily clipping.
        daily={}
        for s,e,ms in hour_slices(r['start'],r['end'],r['active_ms'],lo,hi):
            d=day(s)
            if d not in daily:
                daily[d]=dict(r,start=s,active_ms=0,day=d,fullStart=r['start'],fullEnd=r['end'])
            daily[d]['end']=e
            daily[d]['active_ms']+=ms
        rows.extend(daily.values())
    rows.sort(key=lambda r:(r['start'],r['id'],r['part']))
    for r in rows:
        r['hit']=(all(p.get(k,'').casefold() in r[k].casefold() for k in ('app','domain'))
            and (not p.get('category') or r['category']==p['category'])
            and (not p.get('favorite') or r.get('favorite',False))
            and (not p.get('pending') or not r['known'])
            and r['active_ms']>=float(p.get('min') or 0)*1000
            and any(p.get('q','').casefold() in r.get(k,'').casefold() for k in ('title','note','app','domain')))
    if 'fold' in p:
        boundaries={s for s, in db.execute("SELECT end FROM tt_events WHERE end BETWEEN ? AND ?",(lo,hi))}
        for r in rows:
            r['boundary']=r['start'] in boundaries
        result=[g for g in fold(rows,int(p['fold'])) if any(x['hit'] for x in g['children'])]
    else:
        result=[r for r in rows if r['hit']]
    if p.get('pending'):
        result.sort(key=lambda r:-r['active_ms'])
    if p.get('combine') and not p.get('raw') and not p.get('locate') and 'fold' not in p:
        groups={}
        out=[]
        for r in result:
            if not r.get('group'):
                out.append(r)
                continue
            k=r['group']
            if k not in groups:
                groups[k]=dict(r,children=[],active_ms=0,aux=0,merged=True)
                out.append(groups[k])
            g=groups[k]
            g['children'].append(r)
            g['active_ms']+=r['active_ms']
            g['start']=min(g['start'],r['start'])
            g['end']=max(g['end'],r['end'])
        return out
    return result

def page(rows,p):
    pages=max(1,(len(rows)+49)//50)
    num=max(1,min(int(p.get('page',1)),pages))
    return dict(rows=rows[(num-1)*50:num*50],total=len(rows),pages=pages,page=num,
                days=len({x['day'] for r in rows for x in r.get('children',[r])}),ms=sum(r['active_ms'] for r in rows))

def revision(db,p):
    """Preview and commit use the same snapshot fingerprint under BEGIN IMMEDIATE."""
    db.execute('BEGIN IMMEDIATE' if p.get('token') else 'BEGIN')
    cfg=config(db)
    action=p['action']
    batch=uuid.uuid4().hex
    changes=latest(db)
    updates={}
    protected=0
    before=Counter()
    after=Counter()
    undo=None
    if action=='undo':
        last=db.execute("""SELECT batch FROM tt_history WHERE undo_of IS NULL AND batch NOT IN
            (SELECT undo_of FROM tt_history WHERE undo_of IS NOT NULL) ORDER BY version DESC LIMIT 1""").fetchone()
        if not last:
            raise ValueError('没有可撤销的操作')
        undo=last[0]
        for i,old,new in db.execute('SELECT source,previous,result FROM tt_history WHERE batch=?',(undo,)):
            if changes[i][1]!=json.loads(new):
                raise ValueError('存在后续修订，无法直接撤销')
            updates[i]=json.loads(old)
        visible=list(sources(db,ids=updates))
    else:
        selected={tuple(k) for k in p.get('keys',[])}
        if p.get('all'):
            matches_list=search(db,dict(p['filter'],combine=False))
            selected={(r['id'],r['part']) for r in matches_list if not p.get('exact') or r['title']==p['exact']}
        if not selected:
            raise ValueError('未选择记录')
        visible=list(sources(db,ids=None if action=='time' else {i for i,n in selected}))
        targets=[r for r in visible if (r['id'],r['part']) in selected]
        if len(targets)!=len(selected):
            raise ValueError('记录已改变，请刷新')
        if action not in ('batch','merge','region') and len(targets)!=1:
            raise ValueError('此操作只能选择一个片段')
        if action=='merge' and len(targets)<2:
            raise ValueError('请选择至少两个片段')
        for r in sorted(targets,key=lambda x:-x['part']):
            if 'versions' in p and p['versions'].get(str(r['id']))!=r['version']:
                raise ValueError('数据已变化，请刷新时间轴')
            i,n=r['id'],r['part']
            if p.get('only_unknown') and (r['known'] or r['mode']>=3):
                raise ValueError('该记录已有分类或受到隐私保护')
            if action=='batch' and r.get('manual'):
                protected+=1
                continue
            if i not in updates:
                old=changes.get(i,(0,None))[1]
                updates[i]=[dict(x) for x in old] if old is not None else [
                    {k:r[k] for k in ('start','end','active_ms')}]
            x=updates[i][n]
            s,e,m=x['start'],x['end'],x['active_ms']
            if action=='task':
                if p['value'] and p['value'] not in config(db).get('tasks',{}):
                    raise ValueError('任务不存在')
                x['task']=p['value']
            elif action=='region':
                validate_category(p['value'])
                cuts={s,e}
                spans=[]
                for a,b in p['ranges']:
                    if max(a,s)<min(b,e):
                        cuts.update((max(a,s),min(b,e)))
                        spans.append((a,b))
                if not spans:
                    raise ValueError('选区已变化')
                points=sorted(cuts)
                pieces=[]
                for a,b in zip(points,points[1:]):
                    piece=dict(x,start=a,end=b,active_ms=m*(b-s)//(e-s)-m*(a-s)//(e-s))
                    if any(l<=a<h for l,h in spans):
                        piece['manual']=p['value']
                    pieces.append(piece)
                updates[i][n:n+1]=pieces
            elif action in ('category','batch'):
                validate_category(p['value'])
                x['manual']=p['value']
            elif action=='split':
                t=int(p['value'])
                if not s<t<e:
                    raise ValueError('切点必须在片段内部')
                credit=m*(t-s)//(e-s)
                updates[i][n:n+1]=[dict(x,end=t,active_ms=credit),dict(x,start=t,active_ms=m-credit)]
            elif action=='time':
                a,b=map(int,p['value'])
                if b<=a or e<=s or a>=e or b<=s:
                    raise ValueError('时间范围无效或未包含原活动')
                if any(y is not r and y['start']<b and y['end']>a for y in visible):
                    raise ValueError('与其他片段重叠，已取消')
                x.update(start=a,end=b,active_ms=m*(min(b,e)-s)//(e-s)-m*(max(a,s)-s)//(e-s))
            elif action=='invalid':
                x['invalid']=True
            elif action=='note' and r['mode']<2 and r['app']:
                x['note']=str(p['value'])[:2000]
            elif action=='favorite':
                x['favorite']=not x.get('favorite')
            elif action=='merge':
                x['group']=digest(sorted(selected))[:12]
            else:
                raise ValueError('操作不可用或隐私级别不允许')
    if not updates:
        raise ValueError(f'没有可修改的记录，保护了 {protected} 条')
    fingerprint=[]
    matched=Counter()
    days=set()
    for r in visible:
        if action=='batch' and (r['id'],r['part']) in selected:
            matched[r['category']]+=r['active_ms']
        if r['id'] in updates:
            before[r['category']]+=r['active_ms']
            days.update([day(r['start']),day(max(r['start'],r['end']-1))])
            fingerprint.append(r)
    for i,parts in updates.items():
        original=changes.get(i,(0,None))[1]
        if parts:
            for part in parts:
                if part.get('manual'):
                    validate_category(part['manual'])
    detail=[]
    for r in sources(db,overrides=updates,ids=updates):
        if r['id'] in updates:
            after[r['category']]+=r['active_ms']
            days.update([day(r['start']),day(max(r['start'],r['end']-1))])
            detail.append([r['id'],r['start'],r['end'],r['active_ms'],r['category']])
    token=digest([action,undo,updates,fingerprint,detail,protected,changes])
    if p.get('token'):
        if token!=p['token']:
            raise ValueError('数据已变化，请重新预览')
        for i,parts in updates.items():
            original=changes.get(i,(0,None))[1]
            db.execute('INSERT INTO tt_history(source,batch,stamp,action,previous,result,undo_of,device) VALUES(?,?,?,?,?,?,?,?)',
                       (i,batch,now(),action,json.dumps(original),json.dumps(parts),undo,cfg['device']))
        db.commit()
    else:
        db.rollback()
    return dict(token=token,count=len(updates),protected=protected,before=dict(before),after=dict(after),
                matched=dict(matched),hits=len(selected) if action=='batch' else len(updates),
                delta=sum(after.values())-sum(before.values()),days=sorted(days),detail=detail[:8])

def validate_category(name):
    if name not in categories.category_names(categories.load_config()):
        raise ValueError('分类不存在，请重新选择')

def rules(db,p):
    db.execute('BEGIN IMMEDIATE')
    cfg=config(db)
    old=cfg['rules']
    stamp=now()
    new=[]
    for entry in p['rules']:
        r=dict(kind=entry['kind'],pattern=entry['pattern'].strip(),host=entry.get('host','').strip().lower(),
               category=entry['category'],since=stamp,version=stamp)
        validate_category(r['category'])
        if r['kind']=='remember':
            if not r['host'].startswith(('domain:','app:')) or not r['host'].split(':',1)[1]:
                raise ValueError('记忆规则需要限定来源')
            r['pattern']=entry['pattern']
        if r['kind']=='content':
            words = [w.strip() for w in r['pattern'].split('|')]
            if not all(words):
                raise ValueError('关键词不能为空')
            r['pattern']='|'.join(dict.fromkeys(words))
        if not r['pattern'].strip() or r['kind'] not in ('app','domain','title','path','exact','remember','content'):
            raise ValueError('无效条件')
        if r['kind']=='path' and (not r['host'] or not r['pattern'].startswith('/')):
            raise ValueError('路径须以 / 开头并指定域名')
        new.append(r)
    sample=dict(app=p.get('app',''),title=p.get('title',''),domain=p.get('domain','').lower(),
                url=p.get('url',''),origin=stamp)
    mode=level(cfg['privacy'],sample['app'],sample['domain'])
    mask(sample,mode)
    current=dict(cfg,rules=new)
    index=categories.build_index(categories.load_config())
    result=classify(sample,current,index)
    impact=Counter()
    affected=[]
    for row in sources(db):
        if row.get('manual') or row['why']=='任务默认用途':
            continue
        cat=classify(dict(row,origin=stamp),current,index)[0]
        if cat!=row['category']:
            impact[row['category']+' → '+cat]+=row['active_ms']
            affected.append((row['id'],row['part'],row['version'],row['active_ms'],cat))
    version=digest([old,affected,[(r['kind'],r['pattern'],r['host'],r['category']) for r in new]])
    if p.get('save'):
        if p.get('version')!=version:
            raise ValueError('规则已变化，请重新加载')
        if p.get('history'):
            old=[dict(r,until=r['since']) for r in old]
            new=[dict(r,since=0) for r in new]
        else:
            old=[r if 'until' in r else dict(r,until=stamp) for r in old]
        put(db,'rules',old+new)
        db.commit()
    else:
        db.rollback()
    conditions=[(content_word(r,sample) if r['kind']=='content' else r['pattern'])+' → '+r['category']
                for r in new if matches(r,sample)]
    return dict(result=result,conflicts=conditions,impact=dict(impact),
                count=len(affected),version=version)
