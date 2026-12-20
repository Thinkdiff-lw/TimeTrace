"""Use synthetic activity and registry doubles only."""
import sqlite3
import threading
import unittest
from unittest.mock import Mock, patch

import test_regressions as fixtures
import app
import runtime
import tracker
import write_buffer
import card_options
import performance
import work
import snapshots
from pathlib import Path
from contextlib import closing


class Stability(unittest.TestCase):
    setUp = fixtures.RegressionTests.setUp
    tearDown = fixtures.RegressionTests.tearDown

    def test_widget_releases_reader_before_nested_query_and_icons(self):
        self.conn.execute("PRAGMA busy_timeout=100")
        start = 1800000100000
        seg = tracker.Segment(self.conn, "sample.exe", "fixture", start_ts=start)
        calls = []
        daily = performance.daily
        def record():
            calls.append(True)
            seg.tick(True, start+1000*len(calls), 1000, buffered=True)
            write_buffer.flush(self.conn, retry=False)
        def totals(*args):
            record()
            return daily(*args)
        def icons(apps):
            record()
            return {}
        with patch.object(performance, "daily", totals), patch.object(card_options, "icons", icons):
            work.widget(tracker.DB_PATH, {"health":"running"}, "大号")
        self.assertEqual(self.conn.execute("SELECT active_ms FROM activity").fetchall(), [(2000,)])

    def test_wal_pinned_report_and_portable_backup(self):
        self.assertTrue(tracker.enable_concurrent_reads(self.conn))
        self.conn.execute("PRAGMA busy_timeout=100")
        start = 1800000100000
        seg = tracker.Segment(self.conn, "sample.exe", "fixture", start_ts=start)
        with performance.snapshot(tracker.DB_PATH) as report:
            sql = "SELECT active_ms FROM activity"
            self.assertEqual(report.execute(sql).fetchone()[0], 0)
            for i in range(1, 16):
                seg.tick(True, start+1000*i, 1000, buffered=True)
            self.assertEqual(report.execute(sql).fetchone()[0], 0)
            self.assertEqual(self.conn.execute(sql).fetchone()[0], 15000)
            result = snapshots.backup(self.folder, self.folder/"snapshot")
        folder = Path(result["path"])
        self.assertEqual(snapshots.verify(folder)["counts"], [1, 15000])
        with closing(sqlite3.connect(folder/"activity.db")) as copy:
            self.assertEqual(copy.execute("PRAGMA journal_mode").fetchone()[0], "delete")
        self.assertFalse((folder/"activity.db-wal").exists())
        self.conn.close()
        try:
            snapshots.restore(self.folder, folder, snapshots.preview(self.folder,folder)["token"])
        finally:
            self.conn = sqlite3.connect(tracker.DB_PATH)
        self.assertEqual(self.conn.execute(sql).fetchone()[0], 15000)

    def test_startup_intent(self):
        intent = self.folder / "intent"
        with patch.object(app, "_startup_intent", return_value=intent), patch.object(
                app, "winreg") as reg, patch.object(app, "status", {}), patch.object(
                app, "is_autostart", return_value=False) as enabled:
            self.assertFalse(app.startup_warning())
            enabled.return_value = True
            reg.QueryValueEx.return_value = (bytes([2]), 3)
            self.assertFalse(app.startup_warning())
            reg.QueryValueEx.return_value = (bytes([3]), 3)
            self.assertTrue(app.startup_warning())
            enabled.return_value = False
            self.assertTrue(app.startup_warning())
            reg.SetValueEx.assert_not_called()
            app.set_autostart(False)
            self.assertFalse(app.startup_warning())
            enabled.return_value = True
            reg.QueryValueEx.return_value = (bytes([2]), 3)
            app.set_autostart(True)
            self.assertFalse(app.startup_warning())
            enabled.return_value = False
            self.assertTrue(app.startup_warning())

    def test_event_lock_and_reopen(self):
        with self.conn:
            row = self.conn.execute("INSERT INTO tt_events VALUES(10,10,'idle','')").lastrowid
        event = (("idle", ""), row, 10)
        db = sqlite3.connect(tracker.DB_PATH)
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            for end in (5000, 6000):
                self.assertFalse(write_buffer.save_event(db, event, end, defer=True))
            self.assertEqual(db.execute("PRAGMA busy_timeout").fetchone()[0], 5000)
        finally:
            db.close()
            self.conn.rollback()
        db = sqlite3.connect(tracker.DB_PATH)
        write_buffer.attach(db, {})
        write_buffer.save_event(db, event, 5000)
        write_buffer.detach(db)
        self.assertEqual(self.conn.execute("SELECT end FROM tt_events").fetchall(), [(6000,)])

    def test_periodic_lock_does_not_restart_sampler(self):
        start = 1800000100000
        state = {}
        db = self.conn
        class Clock:
            n = 0
            def wait(self, seconds):
                self.n += 1
                if self.n == 5:
                    db.execute("BEGIN IMMEDIATE")
                if self.n == 7:
                    db.rollback()
            def is_set(self):
                return self.n >= 9
        clock = Clock()
        with patch.object(tracker.time, "monotonic", side_effect=lambda:clock.n), \
             patch.object(tracker, "now_ms", side_effect=lambda:start+clock.n*1000), \
             patch.object(tracker.winapi, "is_session_locked", return_value=True), \
             patch.object(tracker.audio, "self_check", return_value=False):
            tracker._run(clock, status=state, verbose=False)
        self.assertEqual(state["health"], "running")
        self.assertEqual(db.execute("SELECT start,end FROM tt_events").fetchall(), [(start,start+8000)])
        self.assertEqual(db.execute("SELECT count(*) FROM activity").fetchone()[0], 0)

    def test_locked_activity_bounded_then_recovers_once(self):
        db = sqlite3.connect(tracker.DB_PATH, timeout=.02)
        state = {}
        write_buffer.attach(db, state)
        start = 1800000100000
        seg = tracker.Segment(db, "sample.exe", "", start_ts=start)
        seg.tick(True, start+1000, 1000, buffered=True)
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            with patch.object(write_buffer.time, "monotonic", side_effect=[0, 5]):
                with self.assertRaises(sqlite3.OperationalError):
                    write_buffer.flush(db)
            self.assertTrue(state["write_error"])
        finally:
            self.conn.rollback()
            db.close()
        db = sqlite3.connect(tracker.DB_PATH)
        write_buffer.attach(db, state)
        write_buffer.detach(db)
        self.assertFalse(state["write_error"])
        self.assertEqual(self.conn.execute("SELECT active_ms FROM activity").fetchall(), [(1000,)])

    def test_reader_blocks_commit_without_duplicate_insert(self):
        reader = sqlite3.connect(tracker.DB_PATH, check_same_thread=False)
        reader.execute("BEGIN")
        reader.execute("SELECT count(*) FROM activity").fetchone()
        self.conn.execute("PRAGMA busy_timeout=20")
        release = threading.Timer(.25, reader.rollback)
        release.start()
        try:
            tracker.Segment(self.conn, "sample.exe", "test", start_ts=1800000100000)
        finally:
            release.join()
            reader.close()
        self.assertEqual(self.conn.execute("PRAGMA busy_timeout").fetchone()[0],20)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM activity").fetchone()[0],1)

    def test_stall_and_recovery_only_once(self):
        stop = Mock()
        stop.wait.side_effect = [False]*5+[True]
        alerts = []
        state = dict(health="running", heartbeat=0)
        with patch.object(runtime.time, "monotonic", side_effect=[12,14,16,18,20]):
            def notify(msg):
                alerts.append(msg)
                if len(alerts)==2:
                    state["heartbeat"] = 16
            runtime.monitor(stop, state, notify, lambda:"startup")
        self.assertEqual(len(alerts),3)
        self.assertIn("恢复",alerts[-1])

    def test_dirty_shutdown_only_warns_after_interruption(self):
        marker = self.folder / "session"
        stop = threading.Event()
        with self.assertRaises(RuntimeError):
            runtime.recorder_session(marker, Mock(side_effect=RuntimeError), stop, {})
        state = {"health":"stopped"}
        with self.assertLogs("timetrace"):
            runtime.recorder_session(marker, stop.set, stop, state)
        self.assertTrue(state.pop("interrupted"))
        runtime.recorder_session(marker, stop.set, stop, state)
        self.assertNotIn("interrupted", state)

    def test_supervisor_restarts_after_each_failure(self):
        state, alerts = {}, []
        stop = threading.Event()
        def run():
            if len(alerts)==2:
                stop.set()
                return
            state.update(health="running", alerted=False)
            raise sqlite3.OperationalError("busy")
        with patch.object(stop, "wait", return_value=False), self.assertLogs("timetrace"):
            runtime.supervise(run, stop, state, alerts.append)
        self.assertEqual(len(alerts),2)
