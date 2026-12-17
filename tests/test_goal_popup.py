"""Goal reminders use synthetic totals only."""
import unittest
from unittest.mock import Mock, patch
import app
import settings


class GoalPopupTests(unittest.TestCase):
    def test_once_per_category_and_defer_when_busy(self):
        icon, owner = Mock(), Mock()
        owner.goal_popup.show.side_effect = [False, True, True]
        with patch.object(app, 'desktop', owner), patch.object(app, '_alerted', set()), patch.object(
            app.goals, 'load_goals', return_value={'娱乐':60, '工作':30, '学习':20}
        ), patch.object(app, '_category_seconds', return_value={'娱乐':3600, '工作':1802, '学习':1199}):
            app.check_goals(icon)
            self.assertFalse(app._alerted)
            for _ in range(3):
                app.check_goals(icon)
            self.assertEqual([c.args[0] for c in owner.goal_popup.show.call_args_list], ['娱乐','娱乐','工作'])
            icon.notify.assert_not_called()

    def test_skin_values(self):
        self.assertEqual(settings.DEFAULTS['goal_skin'], 'ring')
        for skin in ('ring','pill','toast'):
            self.assertEqual(settings._coerce('goal_skin',skin),skin)
        self.assertIsNone(settings._coerce('goal_skin','timer'))
