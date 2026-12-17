"""Stage 2 acceptance. All writes go to an isolated fixture."""
import json
import random
import sqlite3
import subprocess
import sys
import time
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

import test_stage as fixtures
import categories
import dashboard
import ledger
import performance
import tracker
import write_buffer
from activity_data import day_bounds_ms,read_activity


class StageTwo(unittest.TestCase):
    setUp=fixtures.Stage.setUp
    tearDown=fixtures.Stage.tearDown
    add=fixtures.Stage.add
    apply=fixtures.Stage.apply
    simulate=fixtures.Stage.simulate
    date=datetime.now().strftime('%Y-%m-%d')
    start=day_bounds_ms(date)[0]+3600000

    def test_refresh_revision_subset(self):
        a=self.add(0,40)
        b=self.add(50,30)
        self.apply('category',[[a,0]],'学习')
        self.apply('category',[[a,0]],'娱乐')
        self.apply('category',[[b,0]],'工作')
        expected=[r for r in ledger.sources(self.conn) if r['id']==a]
        self.assertTrue(expected)
        self.assertEqual(list(ledger.sources(self.conn,ids=iter([a,a]))),expected)
        self.assertEqual(list(ledger.sources(self.conn,ids=[])),[])
        self.assertEqual(ledger.latest(self.conn,[a]),{a:ledger.latest(self.conn)[a]})

    def test_refresh_cache_evicts_older_days(self):
        from collections import OrderedDict
        days=OrderedDict((i,performance.Day()) for i in range(4))
        for d in days.values():
            d.pages.update(['a','b'])
        with patch.object(performance,'_cache',days),patch.object(performance,'PAGE_LIMIT',4):
            performance.trim_days()
            self.assertEqual(list(days),[2,3])

    def test_14_cross_day_and_exact_end(self):
        self.start=day_bounds_ms('2026-02-01')[0]-600000
        self.add(0,1200)
        self.assertEqual(dashboard.list_days(),['2026-02-01','2026-01-31'])
        for date in dashboard.list_days():
            self.assertEqual(dashboard.query_summary(date)['total'],600)
        self.add(-86400,600)
        self.assertEqual(dashboard.list_days()[-1],'2026-01-30')
        self.start=day_bounds_ms('2026-04-01')[0]-600000
        self.add(0,600)
        self.assertNotIn('2026-04-01',dashboard.list_days())
        self.add(86400,0,active=500)
        self.assertIn('2026-04-01',dashboard.list_days())

    def test_14_range_matches_full_scan(self):
        rng=random.Random(13)
        base=day_bounds_ms('2025-12-31')[0]
        for i in range(110):
            self.start=base+rng.randrange(60*86400000)
            self.add(0,rng.choice([0,1,3600,3601,86401,345600]),active=rng.choice([1,2111,37892]))
        self.apply('invalid',[[1,0]])
        full=read_activity(dashboard.DB_PATH)
        self.assertEqual(dashboard.list_days(),sorted({ledger.day(x['start']) for x in full},reverse=True))
        for day in ['2026-01-01','2026-01-31','2026-02-03','2026-02-21','2026-03-08']:
            self.assertEqual([r for r in full if ledger.day(r['start'])==day],dashboard._rows_for_date(day))

    def test_14_mask_and_fractional_midnight(self):
        self.start=day_bounds_ms('2026-03-01')[0]-100
        self.add(0,1,active=1)
        self.assertEqual(dashboard.list_days(),['2026-03-01'])
        with self.conn:ledger.put(self.conn,'privacy',{'app:test.exe':4})
        self.assertEqual(dashboard.list_days(),[])

    def test_15_week_revision_and_rollback(self):
        labels=[(datetime.now()-timedelta(days=i)).strftime('%Y-%m-%d') for i in reversed(range(7))]
        self.start=day_bounds_ms(labels[-2])[0]-600000
        i=self.add(0,1200,active=1000001)
        self.add(90000,30)
        def compare():
            actual=performance.daily(dashboard.DB_PATH,labels)
            raw=performance.daily(dashboard.DB_PATH,labels,cache=False)
            for day in labels:
                self.assertEqual(vars(actual[day]),vars(raw[day]))
            week=dashboard.query_trends(7)
            self.assertEqual([round(x['total']*1000) for x in week['days']],[raw[d].total for d in labels])
            return actual
        compare()
        hits=performance.hits
        compare()
        self.assertGreater(performance.hits,hits)
        self.apply('category',[[i,0]],'学习')
        data=compare()
        self.assertEqual([data[d].cats['学习'] for d in labels[-3:-1]],[500000,500001])
        self.apply('undo')
        compare()
        categories.assign('test.exe','工作')
        self.assertEqual(compare()[labels[-3]].cats['工作'],500000)
        with self.conn:ledger.put(self.conn,'privacy',{'*':4})
        self.assertFalse(compare()[labels[-3]].total)

    def test_15_new_rows_updates_and_rebuild_failure(self):
        self.add(0,5)
        self.assertEqual(dashboard.query_summary(self.date)['total'],5)
        self.add(6,6)
        self.assertEqual(dashboard.query_summary(self.date)['total'],11)
        with self.conn:self.conn.execute('UPDATE activity SET active_ms=3001 WHERE id=1')
        self.assertEqual(dashboard.query_summary(self.date)['total'],9.001)
        build=performance.build
        with patch.object(performance,'token',side_effect=RuntimeError('cache unavailable')):
            self.assertEqual(dashboard.query_summary(self.date)['total'],9.001)
        calls=[]
        def fail_once(*args,**kw):
            calls.append(1)
            if len(calls)==1:raise sqlite3.OperationalError('cache rebuild failed')
            return build(*args,**kw)
        with patch.object(performance,'build',side_effect=fail_once):
            self.assertEqual(dashboard.query_summary(self.date)['total'],9.001)
        self.assertEqual(len(calls),2)

    def test_16_widget_whitelist(self):
        self.add(0,100,'private','example.test','chrome.exe')
        self.add(110,5,'private')
        with patch.object(dashboard,'TRACKER_STATUS',dict(health='running',heartbeat=time.monotonic(),title='private')):
            data=dashboard.widget_summary(self.date)
        self.assertEqual(data['by_app'][0]['name'],'test.exe')
        self.assertEqual(data['by_domain'][0]['name'],'example.test')
        for key in ('private','SECRET','title','url','timeline','settings','by_page'):
            self.assertNotIn(key,json.dumps(data))
        self.assertNotIn('by_page',dashboard.query_summary(self.date,compact=True))
        stamp=dashboard.trend_version()
        self.add(150,2)
        self.assertNotEqual(stamp,dashboard.trend_version())

    def test_17_flush_and_pending(self):
        seg=tracker.Segment(self.conn,'test.exe','sample',start_ts=self.start)
        sql=[]
        self.conn.set_trace_callback(sql.append)
        for n in range(1,24):
            seg=seg.tick(True,self.start+n*1000,1000,buffered=True)
            self.assertEqual(dashboard.query_summary(self.date)['total'],n)
            heat=performance.heat_hours(dashboard.DB_PATH,[self.date])
            self.assertEqual(sum(heat[0][1]),n*1000)
            self.assertEqual(self.conn.execute('SELECT active_ms FROM activity').fetchone()[0],n//5*5000)
        self.assertEqual(sql.count('COMMIT'),4)
        write_buffer.suspend_flush()
        self.assertIsNone(write_buffer.position(self.conn))
        self.assertEqual(dashboard.query_summary(self.date)['total'],23)
        self.assertEqual(self.conn.execute('SELECT active_ms FROM activity').fetchone()[0],23000)

    def test_17_crash_and_restart(self):
        code="""import sys,sqlite3,tracker,os
db=sqlite3.connect(sys.argv[1])
s=int(sys.argv[2])
seg=tracker.Segment(db,'test.exe','synthetic',start_ts=s)
for i in range(1,15):seg.tick(True,s+i*1000,1000,buffered=True)
os._exit(17)"""
        proc=subprocess.run([sys.executable,'-c',code,dashboard.DB_PATH,str(self.start)],timeout=20)
        self.assertEqual(proc.returncode,17)
        self.assertEqual(dashboard.query_summary(self.date)['total'],10)
        self.start+=15000
        self.simulate(4,exe='test.exe')
        self.assertEqual(dashboard.query_summary(self.date)['total'],13)

    def test_17_locked_db_retry(self):
        seg=tracker.Segment(self.conn,'sample.exe','sample',start_ts=self.start)
        state={}
        write_buffer.attach(self.conn,state)
        seg.tick(True,self.start+2000,2000,buffered=True)
        self.conn.execute('PRAGMA busy_timeout=20')
        other=sqlite3.connect(dashboard.DB_PATH)
        other.execute('BEGIN IMMEDIATE')
        try:
            with self.assertRaises(sqlite3.OperationalError):
                write_buffer.flush(self.conn,retry=False)
            self.assertTrue(state['write_error'])
            self.assertEqual(write_buffer.position(self.conn)[3],2000)
        finally:
            other.rollback()
            other.close()
        write_buffer.flush(self.conn)
        write_buffer.flush(self.conn)
        self.assertEqual(dashboard.query_summary(self.date)['total'],2)
        self.assertFalse(state['write_error'])
        write_buffer.detach(self.conn)

    def test_17_switches_and_exit(self):
        with patch.object(tracker.winapi,'get_foreground_window_title',side_effect=[str(i) for i in range(11)]), \
             patch.object(tracker.winapi,'is_session_locked',return_value=False), \
             patch.object(tracker.winapi,'get_foreground_process_name',return_value='sample.exe'), \
             patch.object(tracker.winapi,'get_idle_seconds',return_value=0), \
             patch.object(tracker.audio,'self_check',return_value=False), \
             patch.object(tracker,'now_ms',side_effect=[self.start+i*1000 for i in range(11)]):
            class Stop:
                n=0
                def is_set(self):return self.n>=11
                def wait(self,t):self.n+=1
            stop=Stop()
            with patch.object(tracker.time,'monotonic',side_effect=lambda:stop.n):
                tracker._run(stop,verbose=False)
        self.assertEqual(dashboard.query_summary(self.date)['total'],10)
        self.assertEqual(len(dashboard._rows_for_date(self.date)),10)
        self.start+=60000
        self.simulate(5,exe='sample.exe')
        self.assertEqual(dashboard.query_summary(self.date)['total'],14)

    def test_18_dense_bins_and_last(self):
        start=day_bounds_ms(self.date)[0]
        with self.conn:
            self.conn.executemany("INSERT INTO activity(start_ts,end_ts,active_ms,app,title) VALUES(?,?,?,?,?)",
                ((start+i*8000,start+i*8000+5000,4001,'test.exe',str(i)) for i in range(10000)))
        query=lambda **kw:performance.window(dashboard.DB_PATH,self.date,**kw)
        for width in (1,7,99,1200,1600):
            w=query(pixels=width)
            self.assertEqual(sum(b['ms'] for b in w['bins']),40010000)
            self.assertLessEqual(len(w['bins']),width)
        last=query(offset=9999,limit=1)['rows'][0]
        self.assertEqual(last['id'],10000)
        self.assertEqual(last['title'],'9999')
        self.assertEqual(query(start=start+5000,end=start+8000)['ms'],0)
        cut=start+2345
        self.assertEqual(query(end=cut)['ms']+query(start=cut)['ms'],40010000)
        with self.conn:ledger.put(self.conn,'privacy',{'*':4})
        self.assertEqual(query(offset=0)['count'],0)


    def test_14_legacy_upgrade_is_atomic(self):
        db=sqlite3.connect(':memory:')
        db.execute("CREATE TABLE activity(id INTEGER PRIMARY KEY,start_ts,end_ts,active_ms,app,title,url,domain,is_browser)")
        db.execute("INSERT INTO activity VALUES (1,1,20,19,'a','','','',0)")
        db.execute("CREATE TABLE tt_config(key TEXT PRIMARY KEY,value TEXT)")
        db.executemany("INSERT INTO tt_config VALUES (?,?)",[('schema','1'),('projection_version','2')])
        db.commit()
        with self.assertRaises(ValueError):
            ledger.initialize(db)
        self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='tt_epoch'").fetchone())
        with db:db.execute("UPDATE tt_config SET value='1' WHERE key='projection_version'")
        ledger.initialize(db)
        self.assertEqual(db.execute('SELECT sum(active_ms) FROM activity').fetchone()[0],19)
        db.close()

    def test_17_pause_and_lock_flush(self):
        self.simulate(14,paused=[3,4],locked=[8,9],exe='sample.exe')
        rows=self.conn.execute('SELECT active_ms FROM activity ORDER BY id').fetchall()
        self.assertEqual(rows,[(2000,),(2000,),(3000,)])
        self.assertEqual(dashboard.query_summary(self.date)['total'],7)

    def test_15_cache_append_then_change(self):
        self.add(0,10)
        self.add(20,10)
        dashboard.query_summary(self.date)
        self.add(40,9)
        self.assertEqual(dashboard.query_summary(self.date)['total'],29)
        self.assertEqual(dashboard.list_days(),[self.date])
        self.apply('category',[[1,0]],'学习')
        for d in performance.daily(dashboard.DB_PATH,[self.date]).values():
            self.assertEqual(d.cats['学习'],10000)
        self.apply('invalid',[[2,0]])
        self.assertEqual(dashboard.query_summary(self.date)['total'],19)
