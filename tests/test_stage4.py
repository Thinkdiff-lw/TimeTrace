"""Isolated project, planning, notification and migration fixtures."""
from datetime import date
from unittest.mock import patch
from pathlib import Path
from contextlib import closing
import sqlite3
import unittest

import test_stage
import tracker, ledger, dashboard, work, activity_data, snapshots, transfer

M=60000


class Project(unittest.TestCase):
    setUpFixture=test_stage.Stage.setUp
    tearDown=test_stage.Stage.tearDown
    add=test_stage.Stage.add
    apply=test_stage.Stage.apply
    search=test_stage.Stage.search
    date='2024-01-01'
    start=activity_data.day_bounds_ms(date)[0]

    def setUp(self):
        self.setUpFixture()
        self.now=self.start+20*60*M
        self.project=self.cmd('project',name='语言')
        self.task=self.cmd('task',name='课程',project=self.project,tags=['甲','乙'],category='学习')

    def cmd(self,op,**kw):
        with self.conn:
            return work.command(self.conn,dict(op=op,**kw),self.now)

    def read(self):
        return self.cmd('read',date=self.date)

    def test_simple_task(self):
        with self.assertRaises(ValueError):
            self.cmd('quick_start',name='  ')
        key=self.cmd('quick_start',name=' 听力 ')
        with self.assertRaises(ValueError):
            self.cmd('quick_start',name='另一件事')
        self.cmd('switch',task='')
        self.assertEqual(self.cmd('quick_start',name='听力'),key)
        data=self.cmd('read',date=self.date,tab='任务')
        self.assertEqual(data['recent'],key)
        self.assertEqual(data['current'],key)
        self.assertEqual(data['tasks'][key]['project'],'')
        self.assertEqual(len(data['projects']),1)

    def test_28_switch_and_manual_priority(self):
        self.now=self.start
        self.cmd('switch',task=self.task)
        row=tracker.Segment(self.conn,'code.exe','a',start_ts=self.start)
        self.now+=1250
        self.cmd('switch',task='')
        row.tick(True,self.start+3000,3000)
        first,second=self.search()
        self.assertEqual([first['active_ms'],second['active_ms']],[1250,1750])
        self.assertFalse(second.get('task'))
        self.assertEqual(first['tags'],['甲','乙'])
        self.assertEqual(first['category'],'学习')
        self.apply('category',[[first['id'],0]],'娱乐')
        self.assertEqual(self.search()[0]['category'],'娱乐')
        self.apply('undo')
        self.assertEqual(self.search()[0]['category'],'学习')

    def test_28_backups(self):
        for i in range(3):
            key=self.add(i*600,600,app=str(i))
            self.apply('task',[[key,0]],self.task)
        self.cmd('switch',task=self.task)
        self.cmd('archive',task=self.task)
        state=self.read()
        self.assertFalse(state['current'])
        self.assertEqual(state['blocks'][0]['active_ms'],30*M)
        self.assertEqual(dashboard.query_summary(self.date)['total'],1800)
        folder=snapshots.backup(self.folder,self.folder/'copy')['path']
        with snapshots.readonly(Path(folder)/'activity.db') as src:
            self.assertTrue(ledger.config(src)['tasks'][self.task]['archived'])
            self.assertEqual(len(ledger.search(src,dict(date=self.date))),3)

    def test_29_return(self):
        for start,n,app in [(0,10,'IDE'),(10,5,'文档'),(15,5,'问答'),(20,1,'游戏'),(21,5,'IDE')]:
            i=self.add(start*60,n*60,app=app)
            if app!='游戏':
                self.apply('task',[[i,0]],self.task)
        groups=self.read()['blocks']
        self.assertEqual([g['active_ms']//M for g in groups],[20,1,5])
        self.assertEqual(groups[0]['switches'],2)
        self.assertEqual(len(work.blocks(self.search(),{self.start+10*M})),4)

    def test_30_evidence(self):
        def run(gap,events=(),first=8):
            rows=[dict(id=1,start=-first*M,end=0,task='a',active_ms=first*M),
                  dict(id=2,start=gap,end=gap+7*M,task='a',active_ms=7*M)]
            return work.focus(rows,events,[],15*M,2*M,-24*M,100*M,100*M)
        self.assertEqual(run(120000)[0]['active_ms'],15*M)
        self.assertFalse(run(121000))
        self.assertEqual(run(M,[(0,M,'锁屏')],20)[0]['reason'],'锁屏')
        self.assertEqual(run(3*M,first=20)[0]['returned'],3*M)
        self.assertEqual(run(3*M,first=20)[0]['active_ms'],20*M)

    def test_31_gap(self):
        self.add(20*60,600)
        p=dict(start=self.start,end=self.start+45*M,category='阅读',task=self.task,note='书')
        x=self.cmd('offline',**p)
        self.assertEqual(x['added'],35*M)
        self.assertFalse(self.read()['offline'])
        item=self.cmd('offline',**p,token=x['token'])
        state=self.read()
        self.assertEqual((state['computer'],state['union'],state['personal']['阅读']),(10*M,45*M,35*M))
        with self.assertRaises(ValueError):
            self.cmd('offline',**p)
        self.cmd('void',kind='offline',id=item['id'])
        self.assertEqual(self.read()['union'],10*M)
        with self.assertRaises(ValueError):
            self.cmd('offline',**dict(p,end=self.now+1))

    def test_32_notice(self):
        for direction in ['不超过','至少']:
            self.cmd('goal',schedule='工作日',minutes=60,direction=direction,include=False,
                     category='',remind='21:00',quiet='22:00',until='07:00')
        self.add(0,48*60)
        with self.conn:
            self.assertIn('预警',work.notifications(self.conn,self.now)[0])
        with closing(sqlite3.connect(dashboard.DB_PATH)) as fresh, fresh:
            self.assertEqual(work.notifications(fresh,self.now),[])
        self.add(48*60,12*60)
        self.assertEqual({g['state'] for g in self.read()['goals']},{'已用完','完成'})
        self.add(3600,60)
        self.assertIn('超限',[g['state'] for g in self.read()['goals']])

    def test_33_progress(self):
        g=dict(project='a',since='2023-01-01',target=100*60*M,schedule='工作日',minimum=M)
        def entry(k,n):
            s=activity_data.day_bounds_ms(k)[0]
            return dict(start=s,end=s+n*60*M,active_ms=n*60*M,task='x',project='a')
        rows=[entry('2023-01-01',18),entry('2023-01-02',19),entry('2023-12-30',3)]
        today=date.fromisoformat(self.date)
        out=work.progress(g,rows,today)
        self.assertEqual((out['total'],out['average'],out['remaining']),(40*60*M,3*60*M,20))
        self.assertIsNone(work.progress(g,[],today)['remaining'])

    def test_34_plans(self):
        s=self.start
        self.cmd('plan',start=s,end=s+120*M,task=self.task)
        self.assertEqual(self.read()['computer'],0)
        for start,n in [(0,90),(90,10),(120,30)]:
            i=self.add(start*60,n*60)
            if start!=90:
                self.apply('task',[[i,0]],self.task)
        with self.conn:
            self.conn.execute("INSERT INTO tt_events VALUES(?,?,'空闲','')",(s+100*M,s+105*M))
        plan=self.read()['plans'][0]
        self.assertEqual([plan[k] for k in ('ratio','other','idle','unknown','outside')],[.75,10*M,5*M,15*M,30*M])
        with self.assertRaises(ValueError):
            self.cmd('plan',start=s+90*M,end=s+150*M,task=self.task)

    def test_standalone_timer(self):
        t=self.cmd('timer',action='开始',minutes=25)
        self.assertFalse(t['task'])
        self.now+=M
        self.assertEqual(self.cmd('timer',action='暂停')['left'],24*M)
        self.assertFalse(self.cmd('timer',action='修改',minutes=7)['running'])
        self.assertEqual(self.cmd('timer',action='继续')['left'],7*M)
        self.assertTrue(self.cmd('timer',action='修改',minutes=4)['running'])
        with self.assertRaises(ValueError):
            self.cmd('timer',action='修改',minutes=0)
        with self.assertRaises(ValueError):
            self.cmd('timer',action='暂停',timer_id='stale')
        self.cmd('timer',action='结束')
        self.assertIsNone(self.read()['timer'])

    def test_pomodoro_intervals(self):
        self.cmd('timer',action='开始',minutes=15)
        self.now+=3*M
        self.cmd('timer',action='暂停')
        self.now+=10*M
        self.cmd('timer',action='修改',minutes=5)
        self.cmd('timer',action='继续')
        self.now+=5*M+1000
        with self.conn:
            work.heartbeat(self.conn,self.now,False)
        self.cmd('timer',action='休息',minutes=5)
        self.now+=5*M
        with self.conn:
            work.heartbeat(self.conn,self.now,False)
        self.cmd('timer',action='开始',minutes=25)
        self.now+=M
        self.cmd('timer',action='结束')
        self.assertEqual(self.cmd('pulse',stats=True)['focus'],dict(ms=9*M,count=1))

    def test_hourly_focus_clips_pauses_and_breaks(self):
        self.now = self.start + 55*M
        self.cmd('timer', action='开始', minutes=25)
        self.now += 8*M
        self.cmd('timer', action='暂停')
        self.now += 5*M
        self.cmd('timer', action='继续')
        self.now += 2*M
        self.cmd('timer', action='结束')
        self.cmd('timer', action='休息', minutes=5)
        self.now += M
        focus = self.cmd('pulse', stats=True, hourly=True)['focus']
        self.assertEqual(focus['hourly'][:2], [5*M, 5*M])
        self.assertEqual(sum(focus['hourly']), focus['ms'])

    def test_pomodoro_midnight(self):
        self.now=self.start-3*M
        with patch.object(ledger,'now',side_effect=lambda:self.now):
            self.cmd('timer',action='开始',minutes=10)
            self.now+=10*M
            with self.conn:
                work.heartbeat(self.conn,self.now,False)
            self.assertEqual(self.cmd('pulse',stats=True)['focus'],dict(ms=7*M,count=1))
            with patch.object(work.ledger,'now',return_value=self.now):
                with patch('settings.get',side_effect=lambda k,d=None:True if k=='pomodoro_card' else d):
                    self.assertEqual(work.widget(dashboard.DB_PATH,dict(health='running'),'大号')['card']['focus']['count'],1)

    def test_tray_presets(self):
        import app
        from unittest.mock import Mock
        with patch.object(app,'desktop',Mock()),patch.object(app,'stop_event',Mock(is_set=lambda:False)):
            for minutes in [15,25,45,60]:
                app.start_focus(minutes)(Mock())
                self.assertEqual(self.read()['timer']['left'],minutes*M)
                app.start_focus(25)(Mock())
                self.assertEqual(self.read()['timer']['left'],minutes*M)
                self.cmd('timer',action='结束')

    def test_card_timer(self):
        with self.assertRaises(ValueError):
            self.cmd('card_timer',minutes=42)
        for minutes in (0,15,25,45,60):
            self.assertTrue(self.cmd('card_timer',minutes=minutes)['running'])
            self.assertEqual(self.read()['timer']['left'],(minutes or 25)*M)
            self.now+=M
            self.assertFalse(self.cmd('card_timer')['running'])
            self.assertTrue(self.cmd('card_timer',minutes=60)['busy'])
            self.assertTrue(self.cmd('card_timer')['running'])
            self.assertEqual(self.read()['timer']['left'],((minutes or 25)-1)*M)
            self.cmd('timer',action='结束')

    def test_35_timer(self):
        self.cmd('switch',task=self.task)
        self.cmd('timer',action='开始',minutes=25)
        self.add(0,1200)
        with self.conn:
            work.heartbeat(self.conn,self.now+20*M,True)
        self.now+=25*M
        self.assertEqual(self.read()['timer']['left'],5*M)
        self.assertEqual(self.read()['computer'],20*M)
        self.cmd('timer',action='继续')
        with self.conn:
            work.restart(self.conn)
        state=self.read()
        self.assertEqual(state['resume'],self.task)
        self.assertFalse(state['timer']['running'])
        self.now+=3600000
        self.cmd('switch',task=state['resume'])
        self.cmd('timer',action='继续')
        self.assertEqual(self.read()['timer']['left'],5*M)

    def test_36_widget(self):
        for mode in ['原版','极简','综合','学习','透明文字']:
            self.cmd('widget',mode=mode)
            data=work.widget(dashboard.DB_PATH,dict(locked=True,health='running'))
            self.assertNotIn('name',data)
            self.assertEqual(data['mode'],mode)

    def test_transfer_package(self):
        import zipfile
        self.add(0,60)
        root=self.folder
        target=root/'迁移样例'
        result=transfer.export_package(root,target)
        self.assertEqual(result['count'],1)
        archive=Path(result['path'])
        with self.assertRaises(ValueError):
            transfer.export_package(root,target)
        folder=transfer.unpack_package(root,archive)
        self.assertEqual(snapshots.verify(folder)['counts'],[1,60000])
        self.assertEqual(transfer.unpack_package(root,archive),folder)
        self.assertEqual(transfer.merge(root,folder)['duplicates'],1)
        with zipfile.ZipFile(archive) as src:
            for mode in ('traversal','changed'):
                bad=root/(mode+'.zip')
                with zipfile.ZipFile(bad,'w') as out:
                    for name in src.namelist():
                        data=src.read(name)
                        if mode=='changed' and name=='activity.db':
                            data+=b'changed'
                        out.writestr(name,data)
                    if mode=='traversal':
                        out.writestr('../escape.txt','bad')
                with self.assertRaises(ValueError):
                    transfer.unpack_package(root,bad)
        self.assertFalse((root/'迁移导入'/'escape.txt').exists())

    def test_37_merge(self):
        self.add(0,600)
        self.add(600,600)
        with self.conn:
            ledger.put(self.conn,'device','remote')
        folder=snapshots.backup(self.folder,self.folder/'other')['path']
        with self.conn:
            ledger.put(self.conn,'device','local')
        self.apply('invalid',[[2,0]])
        def merge(token=None):
            return transfer.merge(self.folder,folder,token)
        x=merge()
        self.assertEqual((x['added'],x['conflicts']),(1,1))
        self.assertEqual(dashboard.query_summary(self.date)['total'],600)
        with patch.object(work,'save',side_effect=ValueError('故障')):
            with self.assertRaises(ValueError):
                merge(x['token'])
        self.assertEqual(dashboard.query_summary(self.date)['total'],600)
        result=merge(x['token'])
        self.assertEqual(dashboard.query_summary(self.date)['total'],1200)
        self.assertEqual(merge()['added'],0)
        transfer.undo(self.conn,dict(token=result['batch']))
        self.assertEqual(dashboard.query_summary(self.date)['total'],600)

    def test_30_midnight_and_stop(self):
        rows=[dict(id=1,start=-8*M,end=8*M,task='a',active_ms=16*M)]
        for a,b in [(-20*M,0),(0,20*M)]:
            session=work.focus(rows,[],[8*M],15*M,2*M,a,b,30*M)[0]
            self.assertEqual(session['active_ms'],8*M)
            self.assertFalse(session['interrupted'])
        no_return=work.focus(rows,[],[],15*M,2*M,0,20*M,30*M)[0]
        self.assertTrue(no_return['interrupted'])
        self.assertIsNone(no_return['returned'])

    def test_31_33_split_undo(self):
        self.cmd('target',project=self.project,hours=100,minimum=5,since='2023-12-31',
                 schedule='每天',marks=[1])
        p=dict(start=self.start-15*M,end=self.start+30*M,category='阅读',task=self.task,note='')
        x=self.cmd('offline',**p)
        y=self.cmd('offline',**p,token=x['token'])
        self.assertEqual(self.read()['personal']['阅读'],30*M)
        self.assertEqual(self.cmd('read',date='2023-12-31')['personal']['阅读'],15*M)
        self.assertEqual(self.read()['targets'][0]['total'],45*M)
        self.cmd('void',kind='offline',id=y['id'])
        self.assertEqual(self.read()['targets'][0]['total'],0)
        self.assertIsNone(self.read()['targets'][0]['remaining'])

    def test_32_quiet_and_milestone(self):
        self.cmd('goal',project=self.project,direction='至少',minutes=60,schedule='每天',
                 include=True,category='',quiet='19:00',until='21:00',remind='20:00')
        self.cmd('target',project=self.project,hours=100,minimum=5,since=self.date,
                 schedule='每天',marks=[1])
        i=self.add(0,3600)
        self.apply('task',[[i,0]],self.task)
        with self.conn:
            quiet=work.notifications(self.conn,self.now)
            self.assertFalse(any('完成' in q for q in quiet))
            after=work.notifications(self.conn,self.now+120*M)
            self.assertEqual(len(quiet+after),2)
            self.assertFalse(work.notifications(self.conn,self.now+121*M))

    def test_35_deadline(self):
        self.cmd('switch',task=self.task)
        self.cmd('timer',action='开始',minutes=25)
        with self.conn:
            self.assertTrue(work.heartbeat(self.conn,self.now+25*M,False))
            self.assertFalse(work.heartbeat(self.conn,self.now+26*M,False))
        self.assertEqual(self.read()['computer'],0)
        self.assertIsNone(self.read()['timer'])

    def test_36_bounds(self):
        import desktop_window,settings
        from types import SimpleNamespace
        area=SimpleNamespace(left=-1600,right=0,top=0,bottom=900)
        settings.set_value('widget_position','-5000,3000')
        with patch.object(desktop_window.DesktopWindow,'_monitor',return_value=('screen',area,1.25)):
            self.assertEqual(desktop_window.DesktopWindow._widget_position(),(-1600,578))
            settings.set_value('widget_positions',{'screen':[80,120]})
            self.assertEqual(desktop_window.DesktopWindow._widget_position(),(-1500,150))

    def test_37_migration(self):
        import settings
        settings.set_value('widget_position','500,300')
        self.add(0,600)
        device=ledger.config(self.conn)['device']
        source=transfer.unpack_package(self.folder,transfer.export_package(self.folder,self.folder/'migration.zip')['path'])
        settings.set_value('widget_position','-700,120')
        self.add(600,300)
        self.conn.close()
        preview=snapshots.preview(self.folder,source)
        safety=snapshots.restore(self.folder,source,preview['token'],migrate=True)
        self.assertEqual(snapshots.verify(safety['path'])['counts'],[2,900000])
        self.assertEqual(dashboard.query_summary(self.date)['total'],600)
        self.assertEqual(settings.load_settings()['widget_position'],'-700,120')
        with snapshots.readonly(Path(dashboard.DB_PATH)) as db:
            self.assertIn(self.task,ledger.config(db)['tasks'])
            self.assertNotEqual(device,ledger.config(db)['device'])

    def test_37_version_rejected(self):
        with self.conn:
            ledger.put(self.conn,'work_version',2)
        with self.assertRaisesRegex(ValueError,'版本'):
            ledger.initialize(self.conn)
        self.assertEqual(self.conn.execute("SELECT value FROM tt_config WHERE key='work_version'").fetchone()[0],'2')

    def test_31_prompt_only_once(self):
        self.cmd('prompt',value=True)
        period=[self.now-31*M,self.now]
        with self.conn:
            ledger.put(self.conn,'candidate',period)
        self.assertEqual(self.cmd('pulse')['candidate'],period)
        self.cmd('dismiss',range=period)
        self.assertIsNone(self.cmd('pulse')['candidate'])
        self.assertEqual(self.read()['offline'],[])

    def test_35_shared_notice(self):
        import app
        from unittest.mock import Mock
        icon=Mock()
        with patch.object(app,'_last_sit_alert',120),patch.object(app,'_last_round_alert',0),patch('time.monotonic',return_value=122):
            app.round_notice(icon,'专注结束')
            icon.notify.assert_not_called()

    def test_28_task_namespaces(self):
        other=self.cmd('project',name='数学')
        tid=self.cmd('task',project=other,name='课程',tags=['甲'],category='工作')
        self.assertNotEqual(tid,self.task)
        i=self.add(0,600)
        self.apply('task',[[i,0]],tid)
        self.assertEqual(self.search()[0]['project'],other)
        self.apply('undo')
        self.assertFalse(self.search()[0].get('task'))
