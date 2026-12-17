"""Stage 3 uses only the isolated regression fixture."""
from datetime import datetime, date
from unittest.mock import patch
import unittest
import test_stage
import activity_data, review, dashboard, settings, ledger


class Review(unittest.TestCase):
    setUp=test_stage.Stage.setUp
    tearDown=test_stage.Stage.tearDown
    add=test_stage.Stage.add
    apply=test_stage.Stage.apply
    search=test_stage.Stage.search
    date='2024-01-01'
    start=activity_data.day_bounds_ms(date)[0]

    def query(self,mode,**kw):
        return review.query(dashboard.DB_PATH,dict(mode=mode,date=self.date)|kw)

    def test_boundary(self):
        self.add(13800,1200)
        self.assertEqual(self.query('起点',minutes=240)[-1][1:],[1200000,600000])
        try:
            settings.set_value('day_start',240)
            for minute,k in [(239,'2023-12-31'),(240,self.date)]:
                self.assertEqual(ledger.day(self.start+minute*60000),k)
                self.assertEqual(dashboard.query_summary(k)['total'],600)
                self.assertIn('0时10分',self.query('报告',date=k,kind='日'))
                self.assertIn('04:00',dashboard.export_json(k,False).decode())
        finally:
            settings.set_value('day_start',0)
        self.assertEqual(dashboard.query_summary(self.date)['total'],1200)

    def test_calendar_region(self):
        i=self.add(32400,3600)
        self.add(85500,1800)
        week=self.query('日历',kind='周')
        self.assertEqual([len(d['rows']) for d in week],[2,1,0,0,0,0,0])
        p=dict(action='region',keys=[[i,0]],value='学习',ranges=[[self.start+33300000,self.start+35100000]])
        ledger.revision(self.conn,p)
        self.assertEqual(len(self.search()),2)
        self.apply(**p)
        self.assertEqual([r['active_ms'] for r in self.search(category='学习')],[1800000])
        self.apply('undo')
        self.assertEqual(len(self.search()),2)
        with self.assertRaisesRegex(ValueError,'重叠'):
            self.apply('time',[[i,0]],[self.start+32400000,self.start+86400000])

    def test_cross_hour(self):
        self.add(35100,1800,active=1200000)
        row=self.query('日历',kind='日')[0]['rows'][0]
        self.assertEqual((row['end']-row['start'],row['active_ms']),(1800000,1200000))
        self.assertEqual(self.query('时段',span=30)[0]['hours'][9:11],[600000,600000])

    def test_heat_totals_match_ledger(self):
        import performance
        keys=['2023-12-31',self.date,'2024-01-02']
        self.add(-30,60,active=47321)
        i=self.add(3600,3600,active=2800001)
        self.add(85000,3000,active=1333333)
        self.add(97000,0,active=50)
        def compare(metric=''):
            stats=performance.daily(dashboard.DB_PATH,keys,cache=False)
            expected=[[k,[d.category_hours[metric,h] for h in range(24)] if metric else d.hours]
                      for k,d in stats.items() if d.total]
            self.assertEqual(performance.heat_hours(dashboard.DB_PATH,keys,metric),expected)
            self.assertEqual(performance.trend_totals(dashboard.DB_PATH,keys),
                             {k:d.cats for k,d in stats.items()})
        compare()
        try:
            settings.set_value('day_start',95)
            compare()
            self.apply('invalid',[[i,0]])
            compare()
            compare('学习')
            with self.conn:
                ledger.put(self.conn,'privacy',{'app:test.exe':4})
            compare()
            self.assertEqual(performance.heat_hours(dashboard.DB_PATH,keys),[])
        finally:
            settings.set_value('day_start',0)

    def test_maps(self):
        for week,minutes in [(0,30),(1,0),(2,60)]:
            i=self.add(week*604800+32400,(minutes or 5)*60)
            self.apply('category',[[i,0]],'学习' if minutes else '工作')
        self.add(59*86400,120)
        monday=self.query('时段',span=30,date='2024-01-29',metric='学习')[0]
        self.assertEqual((len(monday['days']),monday['hours'][9]//3),(3,1800000))
        heat=self.query('时段',span=30,date='2024-01-29',metric='学习',heatmap=True)
        self.assertEqual([h[9] for d,h in heat['rows']],[1800000,0,3600000])
        year=self.query('年度',metric='学习')
        self.assertEqual(len(year),366)
        self.assertEqual(year[59],['2024-02-29',0])
        self.assertEqual((year[7][1],year[21][1]),(0,None))
        self.assertEqual(sum(v or 0 for k,v in year),5400000)

    def test_compare(self):
        self.add(8*3600,5400)
        self.add(-86400+8*3600,3600)
        self.add(-86400+12*3600,14400)
        with patch.object(review,'datetime',wraps=datetime) as dt, patch.object(review,'date',wraps=date) as day, patch.object(activity_data,'day_label',side_effect=lambda ts=None:self.date if ts is None or ts>=self.start else '2023-12-31'):
            day.today.return_value=date(2024,1,1)
            dt.now.return_value=datetime(2024,1,1,10)
            result=self.query('对比',kind='昨天',same=True)
            self.assertIn('+50.0%',result['delta'])
            self.assertEqual([g['total'] for g in result['groups']],[5400000,3600000])
            self.assertEqual(self.query('对比',kind='昨天',same=False)['groups'][1]['total'],18000000)
        self.assertIn('新增',review.delta(1,0))
        self.assertEqual(review.delta(0,0),'持平')
        self.assertIn('无可比',review.delta(0,None))

    def test_rank(self):
        self.add(0,600,domain='a.example',app='chrome.exe')
        self.add(600,1800,domain='b.example',app='chrome.exe')
        self.add(2400,600,app='a.exe')
        self.add(3000,3000)
        s=dashboard.query_summary(self.date)
        self.assertEqual(next(x['pct'] for x in s['by_domain'] if x['name']=='a.example'),25)
        self.assertEqual(next(x['pct'] for x in s['by_app'] if x['name']=='a.exe'),10)

    def test_reports(self):
        self.add(28*86400,120)
        self.add(31*86400,180)
        body=self.query('报告',kind='周',date='2024-02-01')
        self.assertIn('0时05分',body)
        self.assertIn('2/7',body)
        weekly=self.query('报告',kind='周',date='2024-02-01',visual=True)
        self.assertEqual((weekly['count'],weekly['total'],weekly['days'][0]['date']),(2,300000,'2024-01-29'))
        month=self.query('报告',kind='月',date='2024-02-01',visual=True)
        self.assertEqual((len(month['days']),month['total']),(29,180000))
        self.assertIn('无记录',self.query('报告',kind='周'))
        self.assertNotEqual(self.query('报告',kind='周',body=body),self.query('报告',kind='周',body=body))
        review.scheduled(dashboard.DB_PATH)
        review.scheduled(dashboard.DB_PATH)
        self.assertEqual(len(list((self.folder/'reports').glob('*auto*.md'))),2)

    def test_report_privacy_and_length(self):
        name='课程笔记'*120
        self.add(0,300,name,'course.test','chrome.exe')
        self.add(600,600,'不可出现在报告中','hidden.test','chrome.exe')
        with self.conn:
            ledger.put(self.conn,'privacy',{'*':0,'domain:hidden.test':4})
        for kind in '日周月年':
            text=self.query('报告',kind=kind)
            self.assertIn(name,text)
            self.assertNotIn('hidden.test',text)
            self.assertNotIn('不可出现在报告中',text)
            self.assertIn('有效合计 0时05分',text)
        with self.conn:
            ledger.put(self.conn,'privacy',{'*':2})
        self.assertNotIn(name,self.query('报告',kind='日'))

    def test_month_and_custom(self):
        self.add(0,300)
        left,right=self.query('对比',date='2024-03-31',kind='上月',same=True)['groups']
        self.assertEqual((left['keys'][-1],right['keys'][-1]),('2024-03-29','2024-02-29'))
        a,b=self.query('对比',kind='自定义',end='2024-01-02',base='2023-12-25',until='2023-12-31',same=False)['groups']
        self.assertEqual((len(a['keys']),len(a['values']),b['total']),(2,1,None))

    def test_stale_selection(self):
        i=self.add(0,1800)
        self.apply('category',[[i,0]],'学习')
        with self.assertRaisesRegex(ValueError,'变化'):
            self.apply('region',[[i,0]],'工作',versions={str(i):0},ranges=[[self.start,self.start+60000]])
        self.assertEqual(self.search()[0]['category'],'学习')

    def test_shifted_trends_and_goal(self):
        import app
        self.add(13800,1200)
        self.add(86400+14340,120,active=101001)
        with patch.object(dashboard,'day_label',return_value='2024-01-02'):
            for minutes,expected in [(0,1301001),(240,1301001),(0,1301001)]:
                settings.set_value('day_start',minutes)
                days=dashboard.query_trends(3)['days']
                self.assertEqual(round(sum(x['total'] for x in days)*1000),expected)
                for day in days:
                    k=day['date']
                    self.assertEqual(day['total'],dashboard.query_summary(k)['total'])
                    self.assertEqual(day['total'],sum(app._category_seconds(k).values()))
                self.assertEqual(days[0]['total'],600 if minutes else 0)
                self.assertEqual(days[2]['total'],50.501 if minutes else 101.001)
