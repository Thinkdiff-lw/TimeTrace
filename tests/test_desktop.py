import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import desktop_window


class DesktopTests(unittest.TestCase):
    def window(self):
        owner = object.__new__(desktop_window.DesktopWindow)
        owner.window = Mock()
        owner.ready = threading.Event()
        owner.stop_event = threading.Event()
        owner.quitting = False
        owner.minimized = False
        owner.pending_view = None
        owner._startup_hidden = False
        return owner

    def test_close_hides_but_does_not_stop_recording(self):
        owner=self.window()
        self.assertFalse(owner._closing())
        owner.window.hide.assert_called_once()
        owner.window.run_js.assert_not_called()
        owner.window.evaluate_js.assert_not_called()
        self.assertFalse(owner.stop_event.is_set())
        owner.window.destroy.assert_not_called()

    def test_explicit_exit_destroys_window(self):
        owner=self.window(); owner.quit()
        self.assertTrue(owner.quitting)
        self.assertTrue(owner._closing())
        owner.window.destroy.assert_called_once()

    def test_show_restores_minimized_and_navigates(self):
        owner=self.window(); owner.ready.set(); owner.minimized=True
        owner.show("settings")
        owner.window.show.assert_called_once()
        owner.window.restore.assert_called_once()
        owner.window.evaluate_js.assert_called_once_with('showView("settings")')

    def test_activation_before_load_is_queued(self):
        owner=self.window(); owner.show("records")
        owner.window.show.assert_called_once()
        owner._loaded()
        owner.window.evaluate_js.assert_called_once_with('showView("records")')

    def test_background_load_reasserts_hidden_window(self):
        owner=self.window(); owner._startup_hidden=True
        owner._loaded()
        self.assertTrue(owner.ready.is_set())
        owner.window.hide.assert_called_once()
        owner.window.show.assert_not_called()

    def test_explicit_show_cancels_startup_hidden_state(self):
        owner=self.window(); owner._startup_hidden=True
        owner.show()
        self.assertFalse(owner._startup_hidden)
        owner.window.show.assert_called_once()

    def bridge(self,url="http://127.0.0.1:7601/#settings"):
        owner=SimpleNamespace(url="http://127.0.0.1:7601",window=Mock(),webview=SimpleNamespace(FileDialog=SimpleNamespace(SAVE=1,FOLDER=2)))
        owner.window.get_current_url.return_value=url
        api=desktop_window.DesktopAPI(owner,Mock(),Mock(return_value=False),Mock())
        return owner,api

    def test_bridge_rejects_other_origins_and_invalid_inputs(self):
        owner,api=self.bridge("https://example.test/")
        with self.assertRaises(PermissionError): api.set_paused(True)
        owner.window.get_current_url.return_value="http://127.0.0.1:7601/#today"
        with self.assertRaises(ValueError): api.set_paused("false")
        with self.assertRaises(ValueError): api.export_data("2026-09-20","all","exe")
        with self.assertRaises(ValueError): api.set_window_theme("midnight")

    def test_bridge_updates_native_titlebar_theme(self):
        owner,api=self.bridge()
        owner.set_titlebar_theme=Mock(return_value=True)
        self.assertEqual(api.set_window_theme("dark"), {"ok":True,"theme":"dark"})
        owner.set_titlebar_theme.assert_called_once_with(True)

    def test_cancel_export_does_not_write_or_query_data(self):
        owner,api=self.bridge(); owner.window.create_file_dialog.return_value=None
        with patch.object(desktop_window.dashboard,"export_csv") as export:
            self.assertTrue(api.export_data("2026-09-20","all","csv")["cancelled"])
            export.assert_not_called()

    def test_cancel_directory_does_not_change_settings(self):
        owner,api=self.bridge(); owner.window.create_file_dialog.return_value=None
        with patch.object(desktop_window.settings,"set_value") as save:
            self.assertTrue(api.choose_export_directory()["cancelled"])
            save.assert_not_called()

    def test_native_event_activation(self):
        with patch.object(desktop_window,"EVENT_NAME","Local\\TimeTrace-test-activation"):
            api=desktop_window._event_api()
            handle=api.CreateEventW(None,False,False,desktop_window.EVENT_NAME)
            try:
                self.assertTrue(desktop_window.activate_existing())
                self.assertEqual(api.WaitForSingleObject(handle,100),0)
            finally:
                api.CloseHandle(handle)

    def test_widget_bridge_and_visibility(self):
        owner=SimpleNamespace(url="http://127.0.0.1:7601",widget=Mock(),show=Mock(),
                              set_widget_visible=Mock(),is_widget_on_top=Mock(return_value=False),
                              set_widget_on_top=Mock(),is_widget_theme=Mock(return_value="follow"),
                              is_widget_click_through=Mock(return_value=False))
        owner.widget.get_current_url.return_value="http://127.0.0.1:7601/widget.html"
        api=desktop_window.WidgetAPI(owner)
        self.assertTrue(api.open_main()["ok"])
        owner.show.assert_called_once()
        self.assertTrue(api.hide_widget()["ok"])
        owner.set_widget_visible.assert_called_once_with(False)
        self.assertEqual(api.widget_settings(),{"on_top":False,"theme":"follow","click_through":False})
        self.assertEqual(api.set_on_top(True),{"ok":True,"on_top":False})
        owner.set_widget_on_top.assert_called_once_with(True)
        with self.assertRaises(ValueError): api.set_on_top("true")
        owner.widget.get_current_url.return_value="https://example.test/widget.html"
        with self.assertRaises(PermissionError): api.open_main()

    def test_widget_show_hide_is_persisted(self):
        owner=object.__new__(desktop_window.DesktopWindow)
        owner.widget=Mock(); owner._widget_visible=False
        owner._remove_widget_taskbar_button=Mock()
        with patch.object(desktop_window.settings,"set_value") as save:
            owner.set_widget_visible(True)
            self.assertTrue(owner.is_widget_visible())
            owner.widget.show.assert_called_once()
            save.assert_called_once_with("widget_visible",True)

    def test_drag_coalesces_moves_and_flushes_on_close(self):
        owner=self.window()
        owner._position_lock=threading.RLock()
        owner._position_timer=owner._pending_position=None
        owner._monitor=Mock(return_value=('screen',SimpleNamespace(left=0,top=10),2))
        with patch.object(desktop_window.threading,'Timer') as timer, \
             patch.object(desktop_window.settings,'get',return_value={}), \
             patch.object(desktop_window.settings,'set_value') as save:
            for i in range(100):
                owner._widget_moved(i,20)
            self.assertEqual(timer.call_count,1)
            save.assert_not_called()
            owner._save_position()
            self.assertEqual(timer.call_count,2)
            save.assert_not_called()
            owner.listener=owner.activation_handle=None
            owner.close()
            owner._save_position()
            save.assert_any_call('widget_position','99,20')
            save.assert_any_call('widget_positions',{'screen':[49.5,5]})
            self.assertEqual(save.call_count,2)

    def test_widget_on_top_is_applied_and_persisted(self):
        owner=object.__new__(desktop_window.DesktopWindow)
        owner.widget=Mock(); owner._widget_on_top=False
        owner._remove_widget_taskbar_button=Mock()
        owner._apply_widget_on_top=Mock()
        with patch.object(desktop_window.settings,"set_value") as save:
            owner.set_widget_on_top(True)
            self.assertTrue(owner.is_widget_on_top())
            owner._apply_widget_on_top.assert_called_once_with(True)
            save.assert_called_once_with("widget_on_top",True)

    def test_widget_theme_is_applied_and_persisted(self):
        owner=object.__new__(desktop_window.DesktopWindow)
        owner.widget=Mock(); owner._widget_theme="follow"
        owner._apply_widget_material=Mock()
        owner._round_current_widget=Mock()
        with patch.object(desktop_window.settings,"set_value") as save:
            owner.set_widget_theme("smoked-glass")
            self.assertEqual(owner.is_widget_theme(),"smoked-glass")
            owner._apply_widget_material.assert_called_once()
            owner._round_current_widget.assert_called_once()
            owner.widget.evaluate_js.assert_called_once_with('window.setWidgetTheme("smoked-glass")')
            save.assert_called_once_with("widget_theme","smoked-glass")
        with self.assertRaises(ValueError): owner.set_widget_theme("rainbow")

    def test_widget_taskbar_style_uses_tool_window_only(self):
        original=desktop_window.WS_EX_APPWINDOW | 0x100
        result=desktop_window.DesktopWindow._widget_exstyle(original)
        self.assertTrue(result & desktop_window.WS_EX_TOOLWINDOW)
        self.assertFalse(result & desktop_window.WS_EX_APPWINDOW)


if __name__=="__main__": unittest.main()
