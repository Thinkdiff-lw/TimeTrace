"""Click-through regressions with mocked windows and in-memory settings only."""

import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app
import desktop_window
import settings


class WidgetClickThroughTests(unittest.TestCase):
    def owner(self, enabled=False, visible=True):
        owner = object.__new__(desktop_window.DesktopWindow)
        owner.widget = Mock()
        owner._widget_click_through = enabled
        owner._widget_visible = visible
        owner._widget_style_lock = threading.RLock()
        owner._apply_widget_click_through = Mock()
        owner._remove_widget_taskbar_button = Mock()
        return owner

    def test_default_is_off_and_boolean_setting_is_supported(self):
        self.assertIs(settings.DEFAULTS["widget_click_through"], False)
        for value, expected in [(True, True), (False, False), ("true", True), ("false", False)]:
            with self.subTest(value=value):
                self.assertIs(settings._coerce("widget_click_through", value), expected)

    def test_setting_is_saved_without_replacing_other_preferences(self):
        original = {**settings.DEFAULTS, "widget_theme": "smoked-glass", "widget_on_top": True}
        with patch.object(settings, "load_settings", return_value=dict(original)), \
             patch.object(settings, "save_settings") as save, \
             patch.object(settings, "_cache", dict(original)):
            self.assertTrue(settings.set_value("widget_click_through", True))
            saved = save.call_args.args[0]
            self.assertIs(saved["widget_click_through"], True)
            self.assertEqual(saved["widget_theme"], "smoked-glass")
            self.assertIs(saved["widget_on_top"], True)
            self.assertIsNone(settings._cache)

    def test_new_window_loads_saved_click_through_preference(self):
        for enabled in (False, True):
            with self.subTest(enabled=enabled):
                preferences = {**settings.DEFAULTS, "widget_click_through": enabled}
                webview = MagicMock()
                native_api = Mock()
                native_api.CreateEventW.return_value = 123
                with patch.dict(sys.modules, {"webview": webview}), \
                     patch.object(desktop_window, "_event_api", return_value=native_api), \
                     patch.object(desktop_window.settings, "get", side_effect=preferences.get), \
                     patch.object(desktop_window.DesktopWindow, "_widget_position", return_value=(20, 20)):
                    owner = desktop_window.DesktopWindow(
                        "http://127.0.0.1:7601", threading.Event(), Mock(), Mock(), Mock())
                self.assertIs(owner.is_widget_click_through(), enabled)

    def test_success_applies_native_before_saving_and_updates_state(self):
        owner = self.owner()
        effects = []
        owner._apply_widget_click_through.side_effect = lambda enabled: effects.append(("native", enabled))

        def save(key, enabled):
            self.assertFalse(owner.is_widget_click_through())
            effects.append(("save", key, enabled))
            return True

        with patch.object(desktop_window.settings, "set_value", side_effect=save):
            owner.set_widget_click_through(True)
        self.assertEqual(effects, [("native", True), ("save", "widget_click_through", True)])
        self.assertTrue(owner.is_widget_click_through())

    def test_native_failure_does_not_save_or_change_state(self):
        for previous in (False, True):
            with self.subTest(previous=previous):
                owner = self.owner(enabled=previous)
                owner._apply_widget_click_through.side_effect = OSError("synthetic native failure")
                with patch.object(desktop_window.settings, "set_value") as save:
                    with self.assertRaises(OSError):
                        owner.set_widget_click_through(not previous)
                save.assert_not_called()
                self.assertIs(owner.is_widget_click_through(), previous)

    def test_invalid_state_cannot_accidentally_enable_click_through(self):
        owner = self.owner()
        with patch.object(desktop_window.settings, "set_value") as save:
            for invalid in ("false", "true", 1, 0, None):
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    owner.set_widget_click_through(invalid)
        owner._apply_widget_click_through.assert_not_called()
        save.assert_not_called()
        self.assertFalse(owner.is_widget_click_through())

    def test_settings_failure_rolls_back_native_state(self):
        for failure in (False, OSError("synthetic settings failure")):
            with self.subTest(failure=str(failure)):
                owner = self.owner()
                save = Mock(return_value=False) if failure is False else Mock(side_effect=failure)
                with patch.object(desktop_window.settings, "set_value", save):
                    with self.assertRaises(OSError):
                        owner.set_widget_click_through(True)
                self.assertEqual(owner._apply_widget_click_through.call_args_list, [call(True), call(False)])
                self.assertFalse(owner.is_widget_click_through())

    def test_page_notification_failure_keeps_successful_native_setting(self):
        owner = self.owner()
        owner.widget.evaluate_js.side_effect = RuntimeError("synthetic hidden page failure")
        with patch.object(desktop_window.settings, "set_value", return_value=True) as save, \
             patch.object(desktop_window.logging, "getLogger"):
            owner.set_widget_click_through(True)
        self.assertTrue(owner.is_widget_click_through())
        owner._apply_widget_click_through.assert_called_once_with(True)
        save.assert_called_once_with("widget_click_through", True)

    def test_tray_can_disable_click_through_while_card_is_hidden(self):
        owner = self.owner(enabled=True, visible=False)
        icon = Mock()
        with patch.object(app, "desktop", owner), \
             patch.object(desktop_window.settings, "set_value", return_value=True) as save:
            self.assertTrue(app._widget_click_through_checked(None))
            app.on_widget_click_through(icon, None)
            self.assertFalse(app._widget_click_through_checked(None))
        owner._apply_widget_click_through.assert_called_once_with(False)
        save.assert_called_once_with("widget_click_through", False)
        owner.widget.show.assert_not_called()
        self.assertFalse(owner.is_widget_visible())
        icon.update_menu.assert_called_once()

    def test_tray_checkbox_remains_available_when_card_is_hidden(self):
        owner = self.owner(enabled=True, visible=False)
        with patch.object(app, "desktop", owner):
            item = next(item for item in app.build_menu() if item.text == "卡片鼠标穿透")
            self.assertTrue(item.enabled)
            self.assertTrue(item.checked)
            owner._widget_click_through = False
            self.assertFalse(item.checked)

    def test_tray_failure_notifies_and_preserves_checked_state(self):
        owner = self.owner(enabled=True)
        owner._apply_widget_click_through.side_effect = OSError("synthetic native failure")
        icon = Mock()
        with patch.object(app, "desktop", owner), \
             patch.object(desktop_window.settings, "set_value") as save, \
             patch("logging.getLogger"):
            app.on_widget_click_through(icon, None)
            self.assertTrue(app._widget_click_through_checked(None))
        save.assert_not_called()
        icon.notify.assert_called_once()
        icon.update_menu.assert_called_once()


if __name__ == "__main__":
    unittest.main()
