"""Autostart path and source-runtime regression tests."""
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app


class AutostartTests(unittest.TestCase):
    def test_report_bind_denied_then_recovers(self):
        stop, server = Mock(), Mock()
        stop.is_set.return_value = False
        failure = RuntimeError()
        failure.__cause__ = PermissionError(10013, "denied")
        with patch.object(app.browser_server, "start", side_effect=[failure, server]):
            app._serve_browser_reports(stop, Mock())
        self.assertEqual([args.args for args in stop.wait.call_args_list], [(2,), ()])
        server.server_close.assert_called_once()

    def test_dashboard_uses_assigned_port_after_denial(self):
        dashboard = app.dashboard
        fallback = Mock(server_port=45678)
        with patch.object(dashboard, "_server", None), patch.object(
            dashboard, "ThreadingHTTPServer", side_effect=[PermissionError(13, "denied"), fallback]
        ) as bind:
            dashboard.start()
            self.assertEqual(bind.call_args.args[0], ("127.0.0.1", 0))
            self.assertEqual(dashboard.url(), "http://127.0.0.1:45678")

    def test_background_flag_and_pythonw_source_launches_are_hidden(self):
        with patch.object(app.sys, "argv", ["TimeTrace-Desktop.exe", "--background"]):
            self.assertTrue(app._is_background_start())
        with patch.object(app.sys, "argv", ["app.py"]), \
             patch.object(app.sys, "executable", r"D:\TimeTrace\.venv-desktop\Scripts\pythonw.exe"):
            self.assertTrue(app._is_background_start())
        with patch.object(app.sys, "argv", ["TimeTrace-Desktop.exe"]), \
             patch.object(app.sys, "frozen", True, create=True), \
             patch.object(app.sys, "executable", r"D:\TimeTrace\TimeTrace-Desktop.exe"):
            self.assertFalse(app._is_background_start())

    def test_packaged_release_prefers_stable_executable(self):
        with patch.object(app.sys, "frozen", True, create=True), \
             patch.object(app.sys, "executable", r"D:\TimeTrace\TimeTrace-Desktop-Widget-v11.exe"), \
             patch.object(app.Path, "is_file", return_value=True):
            self.assertEqual(app._autostart_cmd(),
                             '"D:\\TimeTrace\\TimeTrace-Desktop.exe" --background')

    def test_packaged_release_falls_back_to_current_executable(self):
        with patch.object(app.sys, "frozen", True, create=True), \
             patch.object(app.sys, "executable", r"D:\Portable\TimeTrace-v11.exe"), \
             patch.object(app.Path, "is_file", return_value=False):
            self.assertEqual(app._autostart_cmd(),
                             '"D:\\Portable\\TimeTrace-v11.exe" --background')

    def test_autostart_only_reports_checked_for_current_command(self):
        key = MagicMock()
        key.__enter__.return_value = key
        with patch.object(app, "_autostart_cmd", return_value='"D:\\TimeTrace\\TimeTrace-Desktop.exe" --background'), \
             patch.object(app.winreg, "OpenKey", return_value=key), \
             patch.object(app.winreg, "QueryValueEx", return_value=(
                 '  "d:\\timetrace\\TIMETRACE-DESKTOP.EXE" --BACKGROUND  ', app.winreg.REG_SZ)):
            self.assertTrue(app.is_autostart())
        with patch.object(app, "_autostart_cmd", return_value='"D:\\TimeTrace\\TimeTrace-Desktop.exe" --background'), \
             patch.object(app.winreg, "OpenKey", return_value=key), \
             patch.object(app.winreg, "QueryValueEx", return_value=(
                 '"D:\\TimeTrace\\app.py" --background', app.winreg.REG_SZ)):
            self.assertFalse(app.is_autostart())

    def test_set_autostart_creates_key_and_writes_stable_command(self):
        key = MagicMock()
        key.__enter__.return_value = key
        with patch.object(app, "_autostart_cmd", return_value='"D:\\TimeTrace\\TimeTrace-Desktop.exe" --background'), \
             patch.object(app.winreg, "CreateKeyEx", return_value=key) as create, \
             patch.object(app.winreg, "SetValueEx") as write:
            app.set_autostart(True)
        create.assert_called_once()
        write.assert_called_once_with(key, app.APP_NAME, 0, app.winreg.REG_SZ,
                                      '"D:\\TimeTrace\\TimeTrace-Desktop.exe" --background')

    def test_source_entry_relaunches_with_project_runtime(self):
        project = Path(app.__file__).resolve().parent
        runtime_dir = project / ".venv-desktop" / "Scripts"
        with patch.object(app.sys, "executable", r"D:\Example\Python\python.exe"), \
             patch.object(app.sys, "argv", [str(project / "app.py"), "--background"]), \
             patch.object(app.Path, "is_file", return_value=True), \
             patch.object(app.subprocess, "Popen") as launch:
            self.assertTrue(app._bootstrap_project_environment())
        launch.assert_called_once()
        args, kwargs = launch.call_args
        self.assertEqual(args[0], [str(runtime_dir / "pythonw.exe"), str(project / "app.py"), "--background"])
        self.assertEqual(kwargs["cwd"], str(project))

    def test_project_runtime_does_not_relaunch_itself(self):
        project = Path(app.__file__).resolve().parent
        with patch.object(app.sys, "executable", str(project / ".venv-desktop" / "Scripts" / "python.exe")), \
             patch.object(app.subprocess, "Popen") as launch:
            self.assertFalse(app._bootstrap_project_environment())
        launch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
