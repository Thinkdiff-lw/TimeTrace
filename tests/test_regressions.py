"""Isolated regression tests. Fixtures are retained under tests/artifacts (no deletion)."""
import io
import json
import sqlite3
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import activity_data
import browser_server
import categories
import dashboard
import exclude
import goals
import runtime
import settings
import tracker


def stamp(value):
    return int(datetime.fromisoformat(value).timestamp() * 1000)


class RegressionTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).parent / "artifacts"
        root.mkdir(exist_ok=True)
        self.folder = Path(tempfile.mkdtemp(prefix="case-", dir=root))
        self.patchers = []
        for module, values in [
            (tracker, {"DATA_DIR": str(self.folder), "DB_PATH": str(self.folder / "activity.db")}),
            (dashboard, {"DB_PATH": str(self.folder / "activity.db")}),
            (settings, {"DATA_DIR": str(self.folder), "SETTINGS_PATH": str(self.folder / "settings.json"), "_cache": None}),
            (exclude, {"DATA_DIR": str(self.folder), "EXCLUDE_PATH": str(self.folder / "exclude.json"), "_cache": None}),
            (goals, {"DATA_DIR": str(self.folder), "GOALS_PATH": str(self.folder / "goals.json")}),
            (categories, {"DATA_DIR": str(self.folder), "CONFIG_PATH": str(self.folder / "categories.json"),
                          "COLORS_PATH": str(self.folder / "colors.json")})]:
            for key, value in values.items():
                p = patch.object(module, key, value)
                p.start()
                self.patchers.append(p)
        p = patch.object(dashboard, "sedentary_stats", return_value=None)
        p.start()
        self.patchers.append(p)
        self.conn = tracker.init_db()

    def tearDown(self):
        self.conn.close()
        for p in reversed(self.patchers):
            p.stop()

    def add(self, start, end, amount, app="test.exe", domain="example.test", title="Test"):
        self.conn.execute("INSERT INTO activity(start_ts,end_ts,active_ms,app,title,url,domain,is_browser) VALUES(?,?,?,?,?,?,?,?)",
                          (stamp(start), stamp(end), amount, app, title, "https://"+domain, domain, 0))
        self.conn.commit()

    def test_widget_theme_validation_and_tray_selection(self):
        import app
        self.assertEqual(settings._coerce("widget_theme","SMOKED-GLASS"),"smoked-glass")
        self.assertIsNone(settings._coerce("widget_theme","rainbow"))
        owner=Mock(); owner.is_widget_theme.return_value="smoked-glass"
        icon=Mock()
        with patch.object(app,"desktop",owner):
            app._select_widget_theme("ice-glass")(icon,None)
            owner.set_widget_theme.assert_called_once_with("ice-glass")
            icon.update_menu.assert_called_once()
            self.assertEqual(len(list(app._widget_theme_menu())),8)

    def test_first_tick_does_not_credit_unelapsed_time(self):
        s = tracker.Segment(self.conn, "test.exe", "Title", start_ts=stamp("2026-09-20T12:00:00"))
        s.tick(True, s.start_ts, 0)
        self.assertEqual(s.active_ms, 0)

    def test_real_elapsed_time_and_clock_jump(self):
        s = tracker.Segment(self.conn, "test.exe", "Title", start_ts=stamp("2026-09-20T12:00:00"))
        s = s.tick(True, s.start_ts+1500, 1500)
        self.assertEqual(s.active_ms, 1500)
        self.assertIsNone(s.tick(True, s.start_ts+1000, 1000))
        self.assertEqual(s.active_ms, 1500)

    def test_sleep_not_credited(self):
        s = tracker.Segment(self.conn, "test.exe", "Title", start_ts=stamp("2026-09-20T12:00:00"))
        self.assertIsNone(s.tick(True, s.start_ts+3600000, 3600000))
        self.assertEqual(s.active_ms, 0)

    def test_tracker_splits_midnight_exactly(self):
        start = stamp("2026-09-19T23:59:59")
        s = tracker.Segment(self.conn, "test.exe", "Title", start_ts=start)
        s = s.tick(True, start+2500, 2500)
        values = self.conn.execute("SELECT start_ts,end_ts,active_ms FROM activity ORDER BY id").fetchall()
        self.assertEqual([r[2] for r in values], [1000, 1500])
        self.assertEqual(values[0][1], values[1][0])
        self.assertTrue(all(ms <= end-start for start,end,ms in values))

    def test_hour_slices_conserve_milliseconds(self):
        start, end = stamp("2026-09-19T23:50:00"), stamp("2026-09-20T00:10:00")
        self.assertEqual(sum(r[2] for r in activity_data.hour_slices(start,end,1001)), 1001)
        self.assertEqual(sum(r[2] for r in activity_data.hour_slices(start,end,1001,None,stamp("2026-09-20T00:00:00"))), 500)

    def test_legacy_midnight_summary_hours_and_exports_agree(self):
        self.add("2026-09-19T23:50:00", "2026-09-20T00:10:00", 1200000)
        for date, hour in [("2026-09-19",23),("2026-09-20",0)]:
            summary = dashboard.query_summary(date)
            self.assertEqual(summary["total"], 600)
            self.assertEqual(summary["hours"][hour], 600)
            result = json.loads(dashboard.export_json(date, False))
            self.assertEqual(sum(r["有效秒"] for r in result["按时间明细"]),600)
            self.assertEqual(sum(r["有效秒"] for r in result["按时长统计"]),600)
            self.assertEqual(dashboard.domain_pages(date,"example.test")[0]["seconds"],600)
        self.assertEqual(dashboard.list_days(),["2026-09-20","2026-09-19"])
        self.assertEqual(self.conn.execute("SELECT COUNT(*),SUM(active_ms) FROM activity").fetchone(),(1,1200000))

    def test_trends_use_same_day_allocation(self):
        today = datetime.now().replace(hour=0,minute=0,second=0,microsecond=0)
        self.add((today-timedelta(minutes=10)).isoformat(),(today+timedelta(minutes=10)).isoformat(),1200000)
        self.assertEqual([r["total"] for r in dashboard.query_trends(2)["days"]],[600,600])

    def test_legacy_instantaneous_row_is_not_lost(self):
        self.add("2026-09-20T12:00:00", "2026-09-20T12:00:00", 1000)
        self.assertEqual(dashboard.query_summary("2026-09-20")["total"],1)

    def test_domain_rules_include_subdomains_but_not_lookalikes(self):
        with patch.object(exclude, "_get_sets", return_value={"apps":set(), "domains":{"private.example.com","example.co.uk"}}):
            for domain in ["private.example.com", "a.private.example.com", "a.example.co.uk", "A.EXAMPLE.CO.UK."]:
                self.assertTrue(exclude.is_excluded("chrome.exe",domain),domain)
            for domain in ["notprivate.example.com", "example.co.uk.evil.test"]:
                self.assertFalse(exclude.is_excluded("chrome.exe",domain),domain)
        idx={"example.co.uk":"work","a.example.co.uk":"study"}
        self.assertEqual(categories.categorize("b.a.example.co.uk",idx),("study",True))

    def test_browser_state_expires_and_blur_clears_it(self):
        state={"url":"https://example.test", "received_mono":time.monotonic(), "focused":True}
        with patch.dict(browser_server._states,{"chrome.exe":state},clear=True):
            self.assertIsNotNone(browser_server.get_state_for_exe("chrome.exe"))
            state["received_mono"]-=76
            self.assertIsNone(browser_server.get_state_for_exe("chrome.exe"))
            state.update(received_mono=time.monotonic(),focused=False)
            self.assertIsNone(browser_server.get_state_for_exe("chrome.exe"))

    def test_export_all_csv_and_json_over_http(self):
        self.add("2026-09-20T12:00:00", "2026-09-20T12:01:00",60000)
        server=ThreadingHTTPServer(("127.0.0.1",0),dashboard._Handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
        try:
            for fmt in ["csv","json"]:
                client=HTTPConnection(*server.server_address,timeout=5)
                client.request("GET","/api/export?range=all&format="+fmt)
                response=client.getresponse(); body=response.read()
                self.assertEqual(response.status,200)
                self.assertIn("filename*=UTF-8''",response.getheader("Content-Disposition"))
                self.assertIn("timetrace_all",response.getheader("Content-Disposition"))
                self.assertTrue(body)
                if fmt=="json": self.assertEqual(json.loads(body)["按时长统计"][0]["有效秒"],60)
                client.close()
        finally:
            server.shutdown(); server.server_close(); thread.join(2)

    def test_single_instance_lock_released_after_exit(self):
        with runtime.InstanceLock("regression-test"):
            with self.assertRaises(runtime.AlreadyRunning):
                with runtime.InstanceLock("regression-test"): pass
        with runtime.InstanceLock("regression-test"): pass

    def test_single_instance_lock_also_blocks_another_process(self):
        script = ("import runtime,sys\ntry:\n with runtime.InstanceLock('regression-process'): pass\n"
                  "except runtime.AlreadyRunning: sys.exit(17)\n")
        with runtime.InstanceLock("regression-process"):
            result = subprocess.run([sys.executable,"-B","-c",script],capture_output=True,timeout=10)
        self.assertEqual(result.returncode,17,result.stderr.decode(errors="replace"))

    def test_port_conflicts_are_reported(self):
        with socket.socket() as occupied:
            occupied.bind(("127.0.0.1",0)); occupied.listen()
            for module in [browser_server,dashboard]:
                with patch.object(module,"PORT",occupied.getsockname()[1]), patch.object(module,"_server",None):
                    if module is browser_server:
                        with self.assertRaises(RuntimeError): module.start()
                    else:
                        server=module.start()
                        try:
                            self.assertNotEqual(server.server_port,occupied.getsockname()[1])
                            self.assertIn(str(server.server_port),module.url())
                        finally:
                            server.shutdown()
                            server.server_close()

    def test_app_stops_and_joins_workers_on_exit(self):
        import app
        stop = threading.Event()
        sequence = []
        closed = threading.Event()
        class Icon:
            title = ""
            def __init__(self,*args,**kwargs): pass
            def run(self):
                stop.wait(0.1)
                app.on_quit(self,None)
                sequence.append('tray returned')
            def notify(self,*args): pass
            def stop(self): stop.set()
        class Desktop:
            quitting = False
            def __init__(self,*args,**kwargs): pass
            def run(self): closed.wait(2)
            def quit(self):
                self.quitting = True
                sequence.append('close windows')
                closed.set()
            def close(self): pass
        def run_recorder(*args):
            app.status.update(health="running",heartbeat=time.monotonic())
            stop.wait(1)
        servers=[]
        def start_server():
            from unittest.mock import Mock
            server=Mock(); servers.append(server); return server
        with patch.object(app,"stop_event",stop), patch.object(app,"status",{}), \
             patch.object(app,"InstanceLock",side_effect=lambda name:runtime.InstanceLock("test-app-lifecycle")), \
             patch.object(app,"DesktopWindow",Desktop), patch.object(app,"desktop",None), patch.object(app,"tray_icon",None), \
             patch.object(app,"configure_logging"), patch.object(app.pystray,"Icon",Icon), \
             patch.object(app,"make_icon"), patch.object(app,"build_menu"), \
             patch.object(app.browser_server,"start",side_effect=start_server), \
             patch.object(app.dashboard,"start",side_effect=start_server), \
             patch.object(app.tracker,"run",side_effect=run_recorder), \
             patch.object(app,"_sedentary_loop",side_effect=lambda *a:stop.wait(1)), \
             patch.object(app,"_auto_export_loop",side_effect=lambda:stop.wait(1)), \
             patch.object(app,"_goal_checker",side_effect=lambda *a:stop.wait(1)):
            app.main()
        self.assertEqual(sequence,['tray returned','close windows'])
        self.assertEqual(len(servers),2)
        for server in servers:
            server.shutdown.assert_called_once()
            server.server_close.assert_called_once()

    def test_records_search_pagination_and_time_mode(self):
        for i in range(57):
            self.add("2026-09-20T12:00:00","2026-09-20T12:01:00",60000,title=f"Document {i:02d}")
        result = dashboard.query_records("2026-09-20",page=2)
        self.assertEqual((result["total"],result["pages"],len(result["rows"])),(57,2,7))
        result = dashboard.query_records("2026-09-20",query="document 56")
        self.assertEqual(result["total"],1)
        result = dashboard.query_records("2026-09-20",mode="time",query="document 56",page=10)
        self.assertEqual(result["page"],1)
        self.assertIn("start",result["rows"][0])

    def test_supervisor_recovers_and_exposes_failure(self):
        class Stop:
            stopped=False
            def is_set(self): return self.stopped
            def wait(self, seconds): return False
        stop=Stop(); status={}; calls=[]; alerts=[]
        def run():
            calls.append(1)
            if len(calls)==1: raise sqlite3.OperationalError("synthetic failure")
            stop.stopped=True
        with patch.object(runtime.logging.getLogger("timetrace"),"exception"):
            runtime.supervise(run,stop,status,alerts.append)
        self.assertEqual(len(calls),2)
        self.assertEqual(len(alerts),1)
        self.assertEqual(status["health"],"stopped")

    def test_heartbeat_stall_shows_error(self):
        state=runtime.health_snapshot({"health":"running","active":True,"heartbeat":time.monotonic()-30})
        self.assertEqual(state["health"],"error")
        self.assertFalse(state["active"])

    def test_recorder_switch_pause_sleep_and_exclusion(self):
        class Stop:
            n=0
            clock=stamp("2026-09-20T12:00:00")/1000
            def is_set(self): return self.n>=6
            def wait(self,seconds):
                self.n+=1
                self.clock += 3600 if self.n==4 else 1.5
                return self.is_set()
        stop=Stop()
        pause=type("Pause",(),{"is_set":lambda self:stop.n==2})()
        status={}
        with patch.object(tracker.time,"monotonic",side_effect=lambda:stop.clock), \
             patch.object(tracker,"now_ms",side_effect=lambda:int(stop.clock*1000)), \
             patch.object(tracker.browser_server,"start"), \
             patch.object(tracker.audio,"self_check",return_value=False), \
             patch.object(tracker.winapi,"is_session_locked",return_value=False), \
             patch.object(tracker.winapi,"get_idle_seconds",return_value=0), \
             patch.object(tracker.winapi,"get_foreground_process_name",return_value="test.exe"), \
             patch.object(tracker.winapi,"get_foreground_window_title",return_value="test"), \
             patch.object(tracker.exclude,"is_excluded",side_effect=lambda *a:stop.n==5):
            tracker._run(stop,pause,status,False)
        self.assertEqual(self.conn.execute("SELECT SUM(active_ms) FROM activity").fetchone()[0],1500)
        self.assertTrue(status["excluded"])


if __name__=="__main__":
    unittest.main()
