"""Run with unittest discover. All files are retained in isolated fixture directories."""
from datetime import datetime,timedelta
from pathlib import Path
from unittest.mock import patch
import json,sqlite3,time,unittest,os
import test_regressions as fixture
import ledger,controls,snapshots,dashboard,tracker,categories,settings,browser_server
from activity_data import day_bounds_ms

class Stage(unittest.TestCase):
    setUp=fixture.RegressionTests.setUp
    tearDown=fixture.RegressionTests.tearDown
    date='2026-12-13'
    start=day_bounds_ms(date)[0]+3600000

    def add(self,offset,seconds,title='A',domain='',app='test.exe',active=None):
        s=self.start+offset*1000
        cur=self.conn.execute("INSERT INTO activity(start_ts,end_ts,active_ms,app,title,url,domain,is_browser) VALUES(?,?,?,?,?,?,?,?)",
            (s,s+seconds*1000,seconds*1000 if active is None else active,app,title,
             'https://user:pass@'+domain+'/a?q=SECRET#fragment' if domain else '',domain,int(app=='chrome.exe')))
        self.conn.commit()
        return cur.lastrowid

    def search(self,**p):
        return ledger.search(self.conn,dict(date=self.date,**p))

    def apply(self,action,keys=(),value=None,**kw):
        p=dict(action=action,keys=keys,value=value,**kw)
        a=ledger.revision(self.conn,p)
        return ledger.revision(self.conn,dict(p,token=a['token']))

    def test_release_backup_and_card_restore(self):
        root=Path(self.folder)
        self.add(0,10)
        card=root/'card-display.json'
        card.write_text('{"size":"small"}')
        snapshots.prepare_release(root,'1.0.0')
        snapshots.prepare_release(root,'1.0.0')
        folder,=(root/'升级前备份').iterdir()
        self.assertIn(card.name,snapshots.verify(folder)['files'])
        card.write_text('{}')
        self.conn.close()
        try:
            snapshots.restore(root,folder,snapshots.preview(root,folder)['token'])
            self.assertEqual(json.loads(card.read_text()),dict(size='small'))
        finally:
            self.conn=sqlite3.connect(root/'activity.db')

    def test_upgrade_backup_failure_retry(self):
        root=Path(self.folder)
        with patch.object(snapshots,'backup',side_effect=OSError('full')):
            with self.assertRaises(snapshots.UpgradeBackupError):
                snapshots.prepare_release(root,'1.0.0')
        self.assertFalse((root/'installed-version.txt').exists())
        snapshots.prepare_release(root,'1.0.0')
        self.assertEqual((root/'installed-version.txt').read_text(),'1.0.0')

    def test_01_activity(self):
        self.add(0,60);self.add(60,5,'B');self.add(65,30)
        g,=self.search(fold=10,q='B')
        self.assertEqual((g['active_ms'],g['aux'],len(g['children'])),(95000,5000,3))
        self.assertEqual(sum(r['active_ms'] for r in self.search() if r['title']=='A'),90000)
        self.assertEqual(len(self.search(fold=0)),3)
        self.assertEqual(len(self.search(fold=5)),3)
        self.conn.execute("INSERT INTO tt_events VALUES(?,?,?,?)",(self.start+64000,self.start+65000,'暂停',''))
        self.assertEqual(len(self.search(fold=10)),3)

    def test_01_threshold(self):
        for t,n in ((0,60),(69,30)): self.add(t,n)
        self.add(60,4,'B');self.add(64,5,'C')
        rows=self.search()
        self.assertEqual(self.search(fold=10)[0]['active_ms'],99000)
        for field,value in [('end',rows[2]['end']+1000),('task',1),('boundary',True),('start',rows[2]['start']-1)]:
            alt=[dict(r) for r in rows];alt[2][field]=value
            if field=='end':alt[3]['start']+=1000
            self.assertGreater(len(list(ledger.fold(alt,10))),1)
        rows[1].update(known=True,category='娱乐')
        self.assertEqual(len(list(ledger.fold(rows,10))),4)

    def test_02_live(self):
        s=dict(health='running',heartbeat=time.monotonic(),app='X',title='private',active_ms=10)
        for key in ('paused','excluded','locked'):
            with patch.object(dashboard,'TRACKER_STATUS',dict(s,**{key:True})):
                self.assertEqual(controls.live()['title'],'')
        with patch.object(dashboard,'TRACKER_STATUS',dict(s,heartbeat=time.monotonic()-4)):
            self.assertEqual(controls.live()['health'],'error')

    def test_03_coverage(self):
        p=dict(date=self.date)
        self.assertIsNone(controls.diagnose(self.conn,p)['missing'])
        self.add(0,4800,domain='test.org',app='chrome.exe')
        self.add(4800,1200,app='chrome.exe')
        self.conn.execute("INSERT INTO tt_events VALUES(?,?,?,?)",(self.start+6000000,self.start+6600000,'隐私排除','chrome.exe'))
        r=controls.diagnose(self.conn,p)
        self.assertEqual((r['missing'],r['blocked'],r['reasons']),(.2,600000,{'未知':1200000}))
        with patch.dict(browser_server._states,{},clear=True):
            self.assertEqual(browser_server.connection('chrome.exe'),'未连接')
            browser_server._states['chrome.exe']=dict(received_mono=time.monotonic()-80)
            self.assertEqual(browser_server.connection('chrome.exe'),'上报过期')
            browser_server._states['chrome.exe']['received_mono']=time.monotonic()
            self.assertEqual(browser_server.connection('chrome.exe'),'已连接')
            self.assertIsNone(browser_server.get_state_for_exe('msedge.exe'))

    def test_04_idle(self):
        for mode,n in [('safe',60),('compat',90),('input',60)]:
            self.assertEqual(sum(tracker.decide(i,60,mode,True)[0] for i in range(90)),n)
            self.assertFalse(tracker.decide(0,60,mode,True,True)[0])
            self.assertFalse(tracker.decide(90,60,mode,False)[0])
        self.assertTrue(tracker.decide(90,60,'safe',True,foreground=True)[0])

    def test_05_privacy(self):
        self.add(0,30,'sensitive','test.org','chrome.exe')
        for mode in range(5):
            with self.conn:ledger.put(self.conn,'privacy',{'*':0,'app:chrome.exe':0,'domain:test.org':mode})
            rows=self.search()
            if mode==4:self.assertFalse(rows)
            if mode==1:self.assertEqual(rows[0]['url'],'https://test.org/a')
            for export in (dashboard.export_json,dashboard.export_csv):
                data=export(self.date,False)
                self.assertEqual(b'SECRET' in data,mode==0)
                self.assertEqual(b'sensitive' in data,mode<2)
                self.assertEqual(b'chrome.exe' in data,mode<3)
            if mode==3:
                summary=dashboard.query_summary(self.date)
                self.assertEqual((summary['total'],summary['by_app'],summary['by_domain']),(30,[],[]))
        self.assertIn('SECRET',self.conn.execute('SELECT url FROM activity').fetchone()[0])
        self.assertEqual(ledger.sanitize('https://[bad',1),'')

    def test_06_snapshot(self):
        i=self.add(0,42)
        self.apply('category',[[i,0]],'学习')
        settings.set_value('idle_threshold',123)
        categories.assign('test.exe','工作')
        b=snapshots.backup(self.folder,self.folder/'snap')
        self.add(50,30)
        settings.set_value('idle_threshold',40)
        f=Path(b['path'])
        p=snapshots.preview(self.folder,f)
        self.conn.close()
        def broken(a,b):
            if b==self.folder/'categories.json': raise OSError('disk')
            os.replace(a,b)
        with self.assertRaises(OSError): snapshots.restore(self.folder,f,p['token'],broken)
        self.assertEqual(snapshots.metrics(Path(dashboard.DB_PATH)),[2,72000])
        pre=snapshots.restore(self.folder,f,p['token'])
        self.assertEqual(snapshots.verify(Path(pre['path']))['counts'],[2,72000])
        self.assertEqual(settings.load_settings()['idle_threshold'],123)
        self.assertEqual(dashboard.query_summary(self.date)['by_category'][0]['name'],'学习')
        self.assertEqual(snapshots.metrics(Path(dashboard.DB_PATH)),[1,42000])
        (f/'settings.json').write_text('{}')
        with self.assertRaises(ValueError): snapshots.restore(self.folder,f,p['token'])
        cfg=dict(directory='x',schedule='09:00')
        t=datetime(2026,12,13,10)
        self.assertTrue(snapshots.due(cfg,t))
        self.assertFalse(snapshots.due(dict(cfg,last={'date':t.isoformat()}),t))

    def test_07_revision(self):
        self.date=datetime.now().strftime('%Y-%m-%d')
        self.start=day_bounds_ms(self.date)[0]
        i=self.add(0,1200);self.add(1200,2400)
        self.apply('category',[[i,0]],'学习')
        self.assertEqual(dashboard.query_trends(1)['days'][0]['cats']['学习'],1200)
        self.assertEqual(dashboard.query_summary(self.date)['total'],3600)
        self.assertEqual([r['分类'] for r in json.loads(dashboard.export_json(self.date,False))['按时间明细']],['学习','其他'])
        self.conn.close();self.conn=sqlite3.connect(dashboard.DB_PATH)
        self.apply('undo')
        self.assertEqual([r['category'] for r in self.search()],['其他','其他'])

    def test_08_rules(self):
        p=dict(rules=[dict(kind='title',pattern='课程',category='学习',host='test.org'),
                      dict(kind='domain',pattern='test.org',category='娱乐')],
               domain='sub.test.org',title='课程')
        v=ledger.rules(self.conn,p)
        self.assertEqual(len(v['conflicts']),2)
        self.assertEqual(ledger.config(self.conn)['rules'],[])
        with patch.object(ledger,'now',return_value=self.start+1000):
            ledger.rules(self.conn,dict(p,save=True,version=v['version']))
        self.add(0,1,'课程','test.org')
        i=self.add(2,1,'课程','sub.test.org')
        self.add(3,1,'电影','test.org');self.add(4,1,'课程','nottest.org')
        self.assertEqual([r['category'] for r in self.search()],['其他','学习','娱乐','其他'])
        self.apply('category',[[i,0]],'工作')
        self.assertEqual(self.search()[1]['category'],'工作')
        r=dict(kind='path',host='test.org',pattern='/course')
        self.assertFalse(ledger.matches(r,dict(domain='test.org',url='https://test.org/courses')))

    def test_content_rules(self):
        presets=[dict(kind='content',pattern=v,category=k) for k,v in ledger.CONTENT_PRESETS.items()]
        p=dict(rules=presets,title='Python 教程',domain='www.bilibili.com')
        categories.assign('bilibili.com','娱乐')
        with patch.object(ledger,'now',return_value=self.start+1000):
            preview=ledger.rules(self.conn,p)
            self.assertEqual(preview['result'],('学习',True,'标题关键词 · 教程'))
            ledger.rules(self.conn,dict(p,save=True,version=preview['version']))
        for i,title in enumerate(['Python 教程','Python 教程','代码审查','游戏实况','教程 电影解说','普通视频']):
            self.add(i,1,title,'www.bilibili.com','msedge.exe')
        self.assertEqual([r['category'] for r in self.search()],['娱乐','学习','工作','娱乐','娱乐','娱乐'])
        with self.conn:
            ledger.put(self.conn,'privacy',{'*':2})
        self.assertTrue(all(r['category']=='娱乐' for r in self.search()))

    def test_keyword_preview_conflicts_and_priority(self):
        rules=[dict(kind='content',pattern=v,category=k) for k,v in ledger.CONTENT_PRESETS.items()]
        categories.assign('bilibili.com','娱乐')
        p=dict(rules=rules,domain='www.bilibili.com',app='msedge.exe')
        for title,cat in [('课程讲义','学习'),('新需求文档','工作'),('哔哩哔哩直播','娱乐'),('群聊消息','社交')]:
            preview=ledger.rules(self.conn,dict(p,title=title))
            self.assertEqual(preview['result'][:2],(cat,True))
            self.assertEqual(len(preview['conflicts']),1)
        p['title']='项目进度 课程讲义'
        result=ledger.rules(self.conn,p)
        self.assertEqual(result['result'][:2],('娱乐',True))
        self.assertIn('关键词冲突',result['result'][2])
        self.assertCountEqual(result['conflicts'],['项目进度 → 工作','课程讲义 → 学习'])
        self.assertFalse(ledger.rules(self.conn,dict(p,domain='',app='unknown-test.exe'))['result'][1])
        rules.append(dict(kind='title',pattern='项目进度',category='工作'))
        self.assertEqual(ledger.rules(self.conn,p)['result'][0],'工作')
        self.assertEqual(ledger.config(self.conn)['rules'],[])

    def test_custom_content_words(self):
        p=dict(rules=[dict(kind='content',pattern=' A Word | 自习笔记 | 自习笔记 ',category='学习')],title='a word')
        v=ledger.rules(self.conn,p)
        self.assertEqual(v['result'],('学习',True,'标题关键词 · A Word'))
        ledger.rules(self.conn,dict(p,save=True,version=v['version']))
        self.assertEqual(ledger.config(self.conn)['rules'][0]['pattern'],'A Word|自习笔记')

    def test_record_categories(self):
        first=self.add(0,10,'same title')
        second=self.add(20,20,'same title')
        self.apply('category',[[first,0]],'学习')
        self.apply('category',[[second,0]],'娱乐')
        row=dashboard.query_records(self.date)['rows'][0]
        self.assertEqual(row['seconds'],30)
        self.assertEqual([r['category'] for r in row['categories']],['娱乐','学习'])
        self.assertEqual([r['category'] for r in dashboard.query_records(self.date,'time')['rows']],['娱乐','学习'])

    def test_remember_scope(self):
        rules=[dict(kind='remember',host=host,category=cat,pattern='Python 教程')
               for host,cat in [('domain:example.org','工作'),('app:editor.exe','娱乐')]]
        rules.append(dict(kind='title',category='学习',pattern='教程'))
        p=dict(rules=rules)
        with patch.object(ledger,'now',return_value=self.start+1000):
            preview=ledger.rules(self.conn,p)
            ledger.rules(self.conn,dict(p,save=True,version=preview['version']))
        for i,domain in enumerate(['example.org','example.org','sub.example.org','','example.net']):
            self.add(i,1,'Python 教程',domain,'editor.exe')
        self.assertEqual([r['category'] for r in self.search()],['其他','工作','学习','娱乐','学习'])
        self.apply('category',[[self.search()[1]['id'],0]],'社交')
        self.assertEqual(self.search()[1]['category'],'社交')

    def test_09_bulk(self):
        keys=[[self.add(i*60,60),0] for i in range(55)]
        self.apply('batch',keys[:5],'工作')
        p=dict(action='batch',all=True,filter=dict(date=self.date),value='学习')
        preview=ledger.revision(self.conn,p)
        self.assertEqual((preview['count'],preview['protected']),(50,5))
        self.assertEqual(self.conn.execute('SELECT count(*) FROM tt_history').fetchone()[0],5)
        ledger.revision(self.conn,dict(p,token=preview['token']))
        self.assertEqual(len(self.search(category='学习')),50)
        self.apply('undo')
        self.assertEqual(len(self.search(pending=True)),50)
        v=ledger.revision(self.conn,p)
        self.add(3400,1)
        with self.assertRaises(ValueError):ledger.revision(self.conn,dict(p,token=v['token']))
        self.conn.rollback()

    def test_10_edit(self):
        i=self.add(0,100,active=80000)
        self.apply('split',[[i,0]],self.start+25000)
        self.assertEqual([r['active_ms'] for r in self.search()],[20000,60000])
        self.apply('merge',[[i,0],[i,1]])
        a,b=self.search()
        self.assertEqual(a['group'],b['group'])
        self.apply('invalid',[[i,0]])
        self.assertEqual(len(self.search()),1)
        self.apply('undo')
        self.assertEqual(sum(r['active_ms'] for r in self.search()),80000)
        self.apply('note',[[i,1]],'学习+[]');self.apply('favorite',[[i,1]])
        self.assertEqual(len(self.search(q='+[]',favorite=True)),1)
        with self.assertRaises(ValueError): self.apply('time',[[i,0]],[self.start,self.start+30000])
        self.conn.rollback()
        self.apply('time',[[i,1]],[self.start+55000,self.start+100000])
        self.assertEqual(sum(r['active_ms'] for r in self.search()),56000)

    def test_11_search(self):
        for i in range(51): self.add(i*60+(86400 if i>=30 else 0),60,'中文A+[%]')
        p=dict(to='2026-12-14',q='中文a+[%]',min=60)
        rows=self.search(**p)
        result=ledger.page(rows,dict(page=2))
        self.assertEqual((result['total'],result['days'],result['ms'],len(result['rows'])),(51,2,3060000,1))
        with self.conn: ledger.put(self.conn,'privacy',{'*':2})
        self.assertFalse(self.search(**p))

    def test_12_diagnose(self):
        self.add(0,10);self.add(8,2);self.add(10,9);self.add(20,-1,active=-1)
        self.conn.execute("INSERT INTO tt_events VALUES(?,?,?,?)",(self.start+19000,self.start+400000,'锁屏',''))
        self.add(400,10)
        self.conn.commit()
        n=self.conn.total_changes
        with patch.object(dashboard,'TRACKER_STATUS',dict(health='running',heartbeat=time.monotonic(),state='锁屏')):
            r=controls.diagnose(self.conn,dict(date=self.date))
        self.assertEqual(r['health'],'锁屏')
        self.assertEqual([i['code'] for i in r['issues']],['重叠','时长异常','锁屏'])
        self.assertEqual(self.conn.total_changes,n)


    def simulate(self,steps,paused=(),locked=(),sound=False,exe='chrome.exe',idle=0):
        class Stop:
            n=0
            def is_set(self): return self.n>=steps
            def wait(self,timeout): self.n+=1
        stop=Stop()
        status={}
        with (patch.object(tracker.time,'monotonic',side_effect=lambda:100+stop.n),
              patch.object(tracker,'now_ms',side_effect=lambda:self.start+stop.n*1000),
              patch.object(tracker.audio,'self_check',return_value=True),
              patch.object(tracker.audio,'is_audio_playing',return_value=sound),
              patch.object(tracker.winapi,'get_idle_seconds',side_effect=lambda:stop.n if idle is None else idle(stop.n) if callable(idle) else idle),
              patch.object(tracker.winapi,'get_foreground_process_name',return_value=exe),
              patch.object(tracker.winapi,'is_session_locked',side_effect=lambda:stop.n in locked),
              patch.object(tracker.winapi,'get_foreground_window_title',return_value='window')):
            tracker._run(stop,type('Pause',(),{'is_set':lambda self:stop.n in paused})(),status,False)
        return status

    def test_02_pause_resume(self):
        with patch.dict(browser_server._states,{},clear=True):
            state=self.simulate(36,range(3,33))
        self.assertEqual(state['active_ms'],2000)
        self.assertEqual(sum(x['active_ms'] for x in self.search()),4000)
        self.assertEqual(self.conn.execute("select end-start from tt_events where state='暂停'").fetchone()[0],30000)

    def test_03_disconnect_and_05_capture(self):
        exe='chrome.exe'
        data=dict(url='https://u:p@test.org/a?q=SECRET#fragment',title='example')
        for n in (0,1,2,3,4):
            with self.conn:ledger.put(self.conn,'privacy',{'*':0,'domain:test.org':n})
            report=browser_server.filtered_report(exe,data)
            if n:self.assertNotIn('SECRET',str(report))
            if n>=2:self.assertNotIn('example',str(report))
            if n>=3:self.assertNotIn('test.org',str(report))
            with patch.dict(browser_server._states,{exe:dict(report,received_mono=100)},clear=True):
                state=self.simulate(3)
                self.assertEqual(state['excluded'],n==4)
                if n>=2:self.assertEqual(state['title'],'')
            self.start+=10000
        raw=self.conn.execute('SELECT title,url,app,domain FROM activity ORDER BY id').fetchall()
        self.assertEqual(len(raw),4)
        self.assertEqual(raw[1][1],'https://test.org/a')
        self.assertEqual(raw[3],('','','',''))
        with patch.dict(browser_server._states,{},clear=True):
            self.assertTrue(self.simulate(4)['excluded'])
        self.assertEqual(self.conn.execute('SELECT count(*) FROM activity').fetchone()[0],4)
        with self.conn:ledger.put(self.conn,'privacy',{'*':0})
        with patch.dict(browser_server._states,{},clear=True):
            self.simulate(3)
        self.assertEqual(self.conn.execute('SELECT reason FROM tt_meta ORDER BY id DESC LIMIT 1').fetchone()[0],'未连接')

    def test_04_media_and_lock(self):
        for mode in ('safe','compat','input'):
            with self.conn:ledger.put(self.conn,'audio',mode)
            state=self.simulate(3,sound=True,exe='lecture.exe',idle=90)
            self.assertEqual(state['active'],mode=='compat')
            self.start+=5000

    def test_recorder_reloads_policy_after_external_commit(self):
        def update(n):
            if n==2:
                with self.conn:
                    ledger.put(self.conn,'privacy',{'*':4})
            return 0
        with patch.object(ledger,'config',wraps=ledger.config) as read:
            status=self.simulate(10,exe='notes.exe',idle=update)
        self.assertTrue(status['excluded'])
        self.assertEqual(status['app'],'')
        self.assertEqual(sum(c.kwargs.get('recorder',False) for c in read.call_args_list),2)
        self.assertEqual(self.conn.execute('SELECT sum(active_ms) FROM activity').fetchone()[0],2000)

    def test_fractional_idle_threshold(self):
        self.simulate(5,exe='notes.exe',idle=lambda n:58.25+n)
        total=self.conn.execute('SELECT sum(active_ms) FROM activity').fetchone()[0]
        self.assertEqual(total,1750)

    def test_04_real_loop_threshold(self):
        for mode,expected in [('safe',60000),('compat',90000),('input',60000)]:
            with self.conn:ledger.put(self.conn,'audio',mode)
            self.simulate(91,sound=True,exe='lecture.exe',idle=None)
            ms=self.conn.execute('SELECT sum(active_ms) FROM activity WHERE start_ts>=?',(self.start,)).fetchone()[0]
            self.assertEqual(ms,expected)
            self.start+=100000
            self.assertFalse(self.simulate(3,locked=range(3),sound=True,exe='lecture.exe')['active'])
            self.start+=5000
            self.assertFalse(self.simulate(3,paused=range(3),sound=True,exe='lecture.exe')['active'])
            self.start+=5000

    def test_06_newer_version_or_no_space(self):
        from types import SimpleNamespace
        with patch.object(snapshots.shutil,'disk_usage',return_value=SimpleNamespace(free=0)):
            with self.assertRaises(ValueError):snapshots.backup(self.folder,self.folder/'snap')
        b=snapshots.backup(self.folder,self.folder/'snap')
        f=Path(b['path']);m=f/'manifest.json'
        m.write_text(json.dumps(dict(json.loads(m.read_text()),version=999)))
        with self.assertRaises(ValueError):snapshots.verify(f)

    def test_07_multiple_overrides_and_cross_day(self):
        self.start=day_bounds_ms(self.date)[1]-60000
        i=self.add(0,120)
        self.apply('category',[[i,0]],'学习')
        self.apply('category',[[i,0]],'工作')
        self.apply('undo')
        for d in ('2026-12-13','2026-12-14'):
            self.assertEqual(dashboard.query_summary(d)['by_category'][0]['name'],'学习')
        self.apply('undo')
        self.assertEqual(self.search()[0]['category'],'其他')

    def test_10_merge_gap(self):
        i=self.add(0,20)
        j=self.add(50,60)
        self.apply('category',[[j,0]],'学习')
        self.apply('merge',[[i,0],[j,0]])
        g,=self.search(combine=True)
        self.assertEqual((g['active_ms'],g['end']-g['start']),(80000,110000))
        self.assertEqual([x['category'] for x in g['children']],['其他','学习'])
        self.apply('undo')
        self.assertEqual(len(self.search(combine=True)),2)

    def test_old_db(self):
        db=sqlite3.connect(':memory:')
        db.execute('CREATE TABLE activity AS SELECT 1 id, 0 start_ts, 100 end_ts, 100 active_ms, "a" app, "" title, "" url, "" domain, 0 is_browser')
        self.assertEqual(list(ledger.sources(db))[0]['active_ms'],100)
        ledger.initialize(db)
        self.assertEqual(ledger.config(db)['audio'],'compat')
        with db:ledger.put(db,'schema',999)
        with self.assertRaises(ValueError):ledger.initialize(db)
        self.assertEqual(db.execute('SELECT count(*) FROM activity').fetchone()[0],1)
        db.close()


    def test_08_optional_history_recompute(self):
        i=self.add(0,45,'课程')
        j=self.add(50,45,'课程')
        self.apply('category',[[j,0]],'工作')
        with self.conn:ledger.put(self.conn,'directory',str(self.folder/'rules-backup'))
        p=dict(rules=[dict(kind='title',pattern='课程',category='学习')])
        preview=controls.call(None,'rules',p)
        self.assertEqual(preview['count'],1)
        controls.call(None,'rules',dict(p,save=True,history=True,version=preview['version']))
        self.assertEqual([r['category'] for r in self.search()],['学习','工作'])
        self.assertTrue(ledger.config(self.conn)['last']['path'])

    def test_daily_rotation_and_history(self):
        self.add(0,30)
        root=self.folder
        self.assertEqual(snapshots.preferences(root,{})['schedule'],'20:00')
        manual=controls.call(None,'backup',{})
        for day in range(1,10):
            now=datetime(2026,12,day,21)
            result=snapshots.check_daily(root/'activity.db',now)
            self.assertTrue(result)
            self.assertIsNone(snapshots.check_daily(root/'activity.db',now))
            self.assertIsNone(snapshots.check_daily(root/'activity.db',now+timedelta(hours=12)))
        rows=controls.call(None,'backups',{})['rows']
        daily=[r for r in rows if r['kind']=='daily']
        self.assertEqual([int(r['date'][8:10]) for r in daily],list(range(9,2,-1)))
        self.assertTrue(all(r['size'] and r['count']==1 for r in daily))
        self.assertEqual(snapshots.verify(manual['path'])['counts'],[1,30000])
        preview=controls.call(None,'preview_backup',daily[0])
        self.assertEqual(preview['target'],[1,30000])
        controls.call(None,'schedule',{'time':''})
        self.assertIsNone(snapshots.check_daily(root/'activity.db',datetime(2027,1,2,22)))

    def test_rotation_interruption(self):
        root=self.folder
        dest=root/'copies'
        for day in range(1,8):
            snapshots.daily_backup(root,dest,datetime(2026,12,day))
        rename=Path.rename
        def fail(src,target):
            if src.name=='writing':
                raise OSError('Interrupted swap')
            return rename(src,target)
        with patch.object(Path,'rename',fail),self.assertRaises(OSError):
            snapshots.daily_backup(root,dest,datetime(2026,12,8))
        parent=snapshots.daily_directory(root,dest)
        self.assertEqual(snapshots.verify(parent/'1')['date'][:10],'2026-12-01')
        snapshots.daily_backup(root,dest,datetime(2026,12,8))
        self.assertEqual(snapshots.verify(parent/'1')['date'][:10],'2026-12-08')

    def test_live_samples_do_not_invalidate_settings(self):
        stats=self.folder/'sedentary_stats.json'
        stats.write_text('{"sit_s":10}')
        original=Path.write_bytes
        def changing(path,data):
            result=original(path,data)
            if path.name==stats.name:
                stats.write_text('{"sit_s":15}')
            return result
        with patch.object(Path,'write_bytes',changing):
            b=snapshots.backup(self.folder,self.folder/'copies')
        snapshots.verify(b['path'])
        self.assertEqual(json.loads((Path(b['path'])/stats.name).read_text())['sit_s'],10)
        def edit_settings(path,data):
            result=original(path,data)
            if path.name==stats.name:
                (self.folder/'settings.json').write_text('{"idle_threshold":456}')
            return result
        with patch.object(Path,'write_bytes',edit_settings),self.assertRaisesRegex(ValueError,'配置正在变化'):
            snapshots.backup(self.folder,self.folder/'copies')

    def test_backup_retry_and_alert(self):
        notifications=[]
        path=self.folder/'activity.db'
        now=datetime(2026,12,8,22)
        with patch.object(snapshots.shutil,'disk_usage',return_value=type('Space',(),{'free':0})):
            for _ in range(2):
                with self.assertRaises(ValueError):
                    snapshots.check_daily(path,now,notifications.append)
        self.assertEqual(len(notifications),1)
        self.assertTrue(ledger.config(self.conn)['backup_error'])
        self.assertTrue(snapshots.check_daily(path,now))
        self.assertFalse(ledger.config(self.conn)['backup_error'])

    def test_06_startup_restore(self):
        self.add(0,30)
        dest=self.folder/'snap'
        b=snapshots.backup(self.folder,dest)
        self.add(40,40)
        plan=snapshots.preview(self.folder,b['path'])
        self.conn.close()
        controls.call(None,'pending',dict(plan,folder=b['path']))
        class IsolatedLock:
            def __init__(self,name):pass
            def __enter__(self):return self
            def __exit__(self,*args):pass
        with patch.object(fixture.runtime,'InstanceLock',IsolatedLock):
            self.assertIn('恢复成功',snapshots.pending(self.folder))
            self.assertIsNone(snapshots.pending(self.folder))
        self.assertEqual(snapshots.metrics(Path(dashboard.DB_PATH)),[1,30000])
        snapshots.backup(self.folder,dest)
        self.assertEqual(len(snapshots.retention(dest)),1)
        self.assertTrue(snapshots.due(dict(schedule='23:00',directory='d',enabled_since='2026-12-11'),datetime(2026,12,13,7)))

    def test_12_stopped_and_empty(self):
        with patch.object(dashboard,'TRACKER_STATUS',dict(health='stopped')):
            r=controls.diagnose(self.conn,dict(date=self.date))
        self.assertEqual((r['health'],r['issues']),('采集停止',[]))

    def test_01_paging_and_chain(self):
        for i in range(51):
            self.add(i*50,10);self.add(i*50+10,1,'B');self.add(i*50+11,10)
            self.add(i*50+21,1,'C');self.add(i*50+22,10)
        r=ledger.page(self.search(fold=10,q='C'),dict(page=2))
        self.assertEqual((r['total'],len(r['rows']),r['ms']),(51,1,51*32000))
        self.assertEqual(len(r['rows'][0]['children']),5)


    def test_03_report_endpoint(self):
        from http.server import ThreadingHTTPServer
        from http.client import HTTPConnection
        from threading import Thread
        with patch.dict(browser_server._states,{},clear=True):
            server=ThreadingHTTPServer(('127.0.0.1',0),browser_server._Handler)
            Thread(target=server.serve_forever,daemon=True).start()
            try:
                c=HTTPConnection('127.0.0.1',server.server_port)
                self.assertEqual(browser_server.connection('chrome.exe'),'未连接')
                c.request('POST','/report',json.dumps(dict(browser='chrome',url='https://test.org/a?test=SECRET',title='Test')))
                self.assertEqual(c.getresponse().status,200)
                c.close()
                self.assertEqual(browser_server.connection('chrome.exe'),'已连接')
                self.assertNotIn('SECRET',str(browser_server._states))
                self.assertEqual(browser_server.connection('msedge.exe'),'未连接')
            finally:
                server.shutdown()
                server.server_close()

    def test_11_hour_clipping(self):
        self.add(3595,10,'课程')
        self.assertEqual(len(self.search(min=9)),1)
        self.start=day_bounds_ms(self.date)[1]-5000
        self.add(0,10,'跨日')
        self.assertFalse(self.search(q='跨日',min=6))
        self.assertEqual(self.search(q='跨日')[0]['active_ms'],5000)

    def test_02_register_conflict(self):
        from unittest.mock import Mock
        import threading
        api=Mock()
        api.RegisterHotKey.side_effect=[True,False]
        api.PeekMessageW.return_value=0
        with patch.object(controls.ctypes.windll,'user32',api):
            controls.bind('CTRL+ALT+J',lambda:None)
            original=controls.hotkey
            try:
                with self.assertRaises(ValueError): controls.bind('CTRL+ALT+K',lambda:None)
                self.assertIs(controls.hotkey,original)
                self.assertTrue(api.RegisterHotKey.call_args.args[2]&0x4000)
            finally:
                controls.bind('',lambda:None)
                time.sleep(.08)
            api.UnregisterHotKey.assert_called_once()

