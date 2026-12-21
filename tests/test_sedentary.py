"""Exercise the real reminder loop using a clock; no locking the user's session."""
import json
from datetime import datetime
import time
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app
import dashboard
import activity_data
import paths
import settings


def sample(at, active=True, locked=False, resumed=False):
    return at, {"active": active, "locked": locked, "resumed": resumed}


def sitting():
    return [sample(at) for at in range(0, 65, 5)]


class SedentaryTests(unittest.TestCase):
    def run_samples(self, samples, start=None, folder=None, on_exit=None, **overrides):
        root = Path(__file__).parent / "artifacts"
        root.mkdir(exist_ok=True)
        folder = folder or Path(tempfile.mkdtemp(prefix="sedentary-", dir=root))
        config = {"sedentary_break_minutes": 5, "sedentary_enabled": False,
                  "sedentary_minutes": 45, "sedentary_nag_minutes": 5}
        config.update(overrides)
        self.folder = folder
        base = (start or datetime(2026, 12, 13, 12)).timestamp()
        snapshots = []
        index = 0

        def wait(_timeout):
            nonlocal index
            # This also exposes any swallowed exception in the application loop.
            with (folder / "sedentary_stats.json").open(encoding="utf-8") as stream:
                snapshots.append(json.load(stream))
            if on_exit and index == len(samples)-1:
                on_exit()
                return True
            index += 1

        stop = Mock()
        stop.is_set.side_effect = lambda: index >= len(samples)
        stop.wait.side_effect = wait
        icon = Mock()
        with patch.object(paths, "data_dir", return_value=str(folder)), \
             patch.object(settings, "get", side_effect=lambda key, default=None: config.get(key, default)), \
             patch.object(app, "stop_event", stop), \
             patch.object(app, "health_snapshot", side_effect=lambda _: samples[index][1]), \
             patch("time.time", side_effect=lambda: base + samples[index][0]), \
             patch("time.monotonic", side_effect=lambda: samples[index][0]):
            app._sedentary_loop(icon)
        return snapshots, icon

    def test_restart_preserves_sitting_without_crediting_downtime(self):
        self.run_samples(sitting())
        states,_ = self.run_samples([sample(90),sample(95)],folder=self.folder)
        self.assertEqual([s["sit_s"] for s in states],[60,65])
        states,_ = self.run_samples([sample(395)],folder=self.folder)
        self.assertEqual(states[0]["sit_s"],0)
        self.assertEqual(states[0]["longest_s"],65)

    def test_restart_legacy_snapshot_and_invalid_values(self):
        self.run_samples(sitting())
        path = self.folder / "sedentary_stats.json"
        old = json.loads(path.read_text())
        for k in ("away_at","next_alert_s","remind_at"):
            old.pop(k)
        for change,expected in [({},60),({"date":"2026-12-12"},0),
                                ({"updated":old["updated"]+60},0),({"sit_s":"bad"},0)]:
            path.write_text(json.dumps(dict(old,**change)))
            states,_ = self.run_samples([sample(75)],folder=self.folder)
            self.assertEqual(states[0]["sit_s"],expected)

    def test_restart_mid_lock_preserves_away_start(self):
        self.run_samples(sitting()+[sample(t,False,True) for t in range(65,301,5)])
        states,_ = self.run_samples([sample(365)],folder=self.folder)
        self.assertEqual((states[0]["sit_s"],states[0]["breaks"]),(0,1))

    def test_restart_does_not_repeat_alert(self):
        opts=dict(sedentary_enabled=True,sedentary_minutes=1,sedentary_nag_minutes=1)
        self.run_samples(sitting(),**opts)
        states,icon=self.run_samples([sample(t) for t in range(80,141,5)],folder=self.folder,**opts)
        self.assertEqual((states[0]["alerts"],states[-1]["alerts"]),(1,2))
        self.assertEqual(icon.notify.call_count,1)

    def test_exit_saves_latest_snooze_even_between_ticks(self):
        from break_reminder import Reminder
        owner=Mock(quitting=False)
        owner.reminder=Reminder(owner)
        with patch.object(app,"desktop",owner):
            self.run_samples(sitting(),sedentary_enabled=True,
                             on_exit=lambda:setattr(owner.reminder,"until",360))
            owner.reminder=Reminder(owner)
            owner.reminder.show=Mock(return_value=True)
            self.run_samples([sample(t) for t in range(90,361,5)],folder=self.folder,
                             sedentary_enabled=True)
            owner.reminder.show.assert_called_once()

    def test_idle_publication_and_immediate_resume(self):
        writes=[]
        replace=Path.replace
        def watch(path,target):
            writes.append(Path(target).name)
            return replace(path,target)
        with patch.object(Path,'replace',watch):
            states,_=self.run_samples([sample(t,False) for t in range(0,61,5)]+[sample(65)])
        self.assertEqual(writes.count('sedentary_history.json'),2)
        self.assertEqual(writes.count('sedentary_stats.json'),4)
        self.assertEqual(states[-1]['sit_s'],5)
        self.assertEqual(states[-1]['updated']-states[0]['updated'],65)

    def test_report_day_midnight_and_rollover(self):
        start=datetime(2026,12,13,23,59,55)
        states,_=self.run_samples([sample(0),sample(5),sample(10)],start=start,day_start=240)
        self.assertEqual((states[-1]['date'],states[-1]['sit_s']),('2026-12-13',10))
        with patch.object(paths,'data_dir',return_value=str(self.folder)), \
             patch.object(dashboard,'day_label',return_value='2026-12-13'), \
             patch.object(time,'time',return_value=start.timestamp()+10):
            live=dashboard.sedentary_stats('2026-12-13')
            self.assertTrue(live['is_today'])
            self.assertFalse(live['stale'])
            self.assertEqual(live['sit_s'],10)
            self.assertIsNone(dashboard.sedentary_stats('2026-12-14'))
        states,_=self.run_samples([sample(i) for i in (0,5,10,15)],
                                  start=datetime(2026,12,14,3,59,50),day_start=240)
        self.assertEqual([(r['date'],r['sit_s']) for r in states],
                         [('2026-12-13',0),('2026-12-13',5),('2026-12-14',0),('2026-12-14',5)])
        hist=json.loads((self.folder/'sedentary_history.json').read_text())
        self.assertEqual(hist['2026-12-13']['longest_s'],5)

    def test_export_uses_relative_clock(self):
        with patch.object(activity_data,'offset',return_value=240):
            def due(hour,minute,scheduled='02:00'):
                return app._export_due_day(datetime(2026,12,14,hour,minute),scheduled)
            self.assertIsNone(due(4,0))
            self.assertIsNone(due(23,59))
            self.assertIsNone(due(1,59))
            self.assertEqual(due(2,0),'2026-12-13')
            self.assertEqual(due(3,59),'2026-12-13')
            self.assertEqual(due(0,0,'23:55'),'2026-12-13')
            self.assertEqual(due(4,0,'04:00'),'2026-12-14')
        with patch.object(activity_data,'offset',return_value=0):
            self.assertIsNone(due(0,0,'23:55'))
            self.assertEqual(due(23,55,'23:55'),'2026-12-14')

    def test_suppressed_alert_is_not_counted(self):
        with patch.object(app,'_last_round_alert',58):
            states,icon=self.run_samples(sitting(),sedentary_enabled=True,sedentary_minutes=1)
        self.assertEqual(states[-1]['alerts'],0)
        icon.notify.assert_not_called()

    def test_clock_rollback_marks_future_snapshot_stale(self):
        states,_=self.run_samples(sitting())
        with patch.object(paths,'data_dir',return_value=str(self.folder)), \
             patch.object(dashboard,'day_label',return_value=states[-1]['date']), \
             patch.object(time,'time',return_value=states[-1]['updated']-120):
            self.assertTrue(dashboard.sedentary_stats(states[-1]['date'])['stale'])

    def test_brief_lock_keeps_sitting_and_does_not_count_a_break(self):
        states, _ = self.run_samples(sitting() + [sample(65, False, True),
                                                   sample(70, False, True), sample(75)])
        self.assertEqual(states[-2]["sit_s"], 60)
        self.assertEqual(states[-1]["sit_s"], 65)
        self.assertEqual(states[-1]["breaks"], 0)

    def test_full_lock_counts_only_after_five_minutes_and_only_once(self):
        states, _ = self.run_samples(sitting() +
                                    [sample(at, False, True) for at in range(65, 606, 5)] +
                                    [sample(610)])
        before = states[13 + (360 - 65) // 5]
        at_limit = states[13 + (365 - 65) // 5]
        self.assertEqual((before["sit_s"], before["breaks"]), (60, 0))
        self.assertEqual((at_limit["sit_s"], at_limit["breaks"]), (0, 1))
        self.assertEqual((states[-1]["sit_s"], states[-1]["breaks"]), (5, 1))

    def test_unlock_at_break_threshold_counts_completed_rest(self):
        states, _ = self.run_samples(sitting() +
                                    [sample(at, False, True) for at in range(65, 365, 5)] +
                                    [sample(365)])
        self.assertEqual((states[-1]["sit_s"], states[-1]["breaks"]), (5, 1))

    def test_separate_short_locks_do_not_add_up_to_a_full_break(self):
        samples = sitting()
        for start in (65, 250):
            samples.extend(sample(at, False, True) for at in range(start, start + 180, 5))
            samples.append(sample(start + 180))
        states, _ = self.run_samples(samples)
        self.assertEqual((states[-1]["sit_s"], states[-1]["breaks"]), (70, 0))

    def test_uses_configured_break_length(self):
        states, _ = self.run_samples(sitting() +
                                    [sample(at, False, True) for at in range(65, 126, 5)],
                                    sedentary_break_minutes=1)
        self.assertEqual((states[-2]["sit_s"], states[-2]["breaks"]), (60, 0))
        self.assertEqual((states[-1]["sit_s"], states[-1]["breaks"]), (0, 1))

    def test_locked_state_overrides_stale_active_flag(self):
        states, _ = self.run_samples(sitting() + [sample(65, True, True), sample(70)])
        self.assertEqual(states[-2]["sit_s"], 60)
        self.assertEqual(states[-1]["breaks"], 0)

    def test_short_resume_does_not_reset_sitting(self):
        states, _ = self.run_samples(sitting() + [sample(90, resumed=True)])
        self.assertEqual((states[-1]["sit_s"], states[-1]["breaks"]), (65, 0))

    def test_long_sleep_counts_without_needing_resume_flag(self):
        states, _ = self.run_samples(sitting() + [sample(660)])
        self.assertEqual((states[-1]["sit_s"], states[-1]["breaks"]), (5, 1))
        self.assertEqual(states[-1]["longest_s"], 60)

    def test_regular_idle_rest_is_still_counted_with_reminders_disabled(self):
        states, icon = self.run_samples(sitting() +
                                       [sample(at, False) for at in range(65, 366, 5)])
        self.assertEqual((states[-1]["sit_s"], states[-1]["breaks"]), (0, 1))
        icon.notify.assert_not_called()

    def test_reminders_wait_until_active_again(self):
        states, icon = self.run_samples(sitting() +
                                       [sample(at, False, True) for at in range(65, 246, 5)] +
                                       [sample(250)],
                                       sedentary_enabled=True, sedentary_minutes=1,
                                       sedentary_nag_minutes=1)
        self.assertEqual(states[-1]["breaks"], 0)
        self.assertEqual(icon.notify.call_count, 1)


if __name__ == "__main__":
    unittest.main()
