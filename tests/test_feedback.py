import tempfile
from pathlib import Path
import tkinter as tk
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fileorbit.feedback import DAY, Reminder, donation_url, STORE_PAGE, STORE_REVIEW
from fileorbit.feedback_panel import Feedback


class ReminderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'profile' / 'feedback.json'
        self.now = 2_000_000_000

    def create(self):
        return Reminder(self.path, lambda: self.now)

    def test_background_never_creates_record(self):
        self.assertFalse(self.create().due())
        self.assertFalse(self.path.exists())

    def test_exact_three_days_and_dismiss_across_restart(self):
        self.assertFalse(self.create().opened())
        self.now += 3 * DAY - 1
        self.assertFalse(self.create().opened())
        self.now += 1
        self.assertTrue(self.create().opened())
        self.assertTrue(self.create().choose('dismiss'))
        self.now += 365 * DAY
        self.assertFalse(self.create().opened())

    def test_snooze_and_review(self):
        self.create().opened()
        self.now += 3 * DAY
        self.assertTrue(self.create().choose('later'))
        self.now += 7 * DAY - 1
        self.assertFalse(self.create().opened())
        self.now += 1
        self.assertTrue(self.create().opened())
        self.assertTrue(self.create().choose('rated'))
        self.assertFalse(self.create().opened())

    def test_clock_rollback_and_invalid_state(self):
        self.path.parent.mkdir()
        self.path.write_text('damaged')
        self.assertFalse(self.create().opened())
        self.now -= 5 * DAY
        self.assertFalse(self.create().opened())
        self.now += 3 * DAY
        self.assertTrue(self.create().opened())

    def test_donation_link_validation(self):
        valid = 'https://filesorbit.vercel.app/donate/'
        self.assertEqual(valid, donation_url(valid))
        for invalid in [None, '', 'http://example.com', 'file:///C:/x', 'https://a.invalid\\@d.com',
                        'https://u@site.com', 'https://site.com:1', 'https://site.com/#x',
                        'https://127.0.0.1', 'https://site.com/\n', 'https:///']:
            with self.subTest(invalid=invalid):
                self.assertEqual('', donation_url(invalid))

    def test_review_fallback(self):
        from fileorbit import feedback_panel as fp
        with patch.object(fp.platform, 'WINDOWS', True), patch.object(fp, 'open_link', side_effect=[False, True]) as link:
            self.assertTrue(Feedback.open_review())
            self.assertEqual([STORE_REVIEW, STORE_PAGE], [call.args[0] for call in link.call_args_list])


class FeedbackUiTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError:
            self.skipTest('Display unavailable')
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.app = SimpleNamespace(panel=lambda *a, **k: tk.Toplevel(self.root),
                                   closing=False, context=None, active={}, queue=[], browsing=False)
        with patch('fileorbit.feedback_panel.platform.BASE', Path(tmp.name)):
            self.fb = Feedback(self.app, {'donation_url': 'https://filesorbit.vercel.app/donate/'})
        self.now = 2_000_000_000
        self.fb.reminder.clock = lambda: self.now

    def button(self, node, label):
        if node.winfo_class() == 'TButton' and node.cget('text') == label:
            return node
        for child in node.winfo_children():
            result = self.button(child, label)
            if result:
                return result

    def test_three_days_then_prompt_and_continuation(self):
        used = []
        self.assertFalse(self.fb.before_use(lambda: used.append('unexpected')))
        self.now += 3 * DAY
        self.assertTrue(self.fb.before_use(lambda: used.append('original')))
        self.assertTrue(self.fb.before_use(lambda: used.append('another')))
        self.button(self.fb.prompt, 'Later').invoke()
        self.assertEqual(['original'], used)
        self.assertFalse(self.fb.before_use(lambda: None))
        self.now += 7 * DAY
        self.fb.cooldown = 0
        self.assertTrue(self.fb.before_use(lambda: used.append('resumed')))
        self.button(self.fb.prompt, 'Don’t ask again').invoke()
        self.assertEqual(['original', 'resumed'], used)
        self.assertFalse(self.fb.before_use(lambda: None))
        self.assertTrue(self.fb.reminder.donation_due())

    def test_donation_is_separate_and_opens_only_on_click(self):
        # Installation predates first interactive use.
        self.fb.reminder.installed_at = self.now - 10 * DAY + 1
        self.assertFalse(self.fb.before_use(lambda: None))
        self.now += 1
        with patch('fileorbit.feedback_panel.open_link', return_value=True) as link:
            self.assertTrue(self.fb.before_use(lambda: None))
            self.assertFalse(self.fb.reminder.due())
            link.assert_not_called()
            self.button(self.fb.prompt,'Donate Now').invoke()
            link.assert_called_once_with('https://filesorbit.vercel.app/donate/')
            self.assertFalse(self.fb.reminder.donation_due())

    def test_overdue_prompts_do_not_stack_or_interrupt_a_job(self):
        calls = []
        self.fb.reminder.installed_at = self.now
        self.assertFalse(self.fb.before_use(lambda: None))
        self.now += 12 * DAY
        self.app.active['video'] = True
        self.assertFalse(self.fb.before_use(lambda: calls.append('busy')))
        self.assertIsNone(self.fb.prompt)
        self.app.active.clear()
        self.assertTrue(self.fb.before_use(lambda: calls.append('rate')))
        self.assertIsNone(self.button(self.fb.prompt, 'Donate Now'))
        self.button(self.fb.prompt, 'Don’t ask again').invoke()
        self.assertFalse(self.fb.before_use(lambda: calls.append('stacked')))
        self.fb.cooldown = 0
        self.assertTrue(self.fb.before_use(lambda: calls.append('donation')))
        self.button(self.fb.prompt, 'Not now').invoke()
        self.assertEqual(['rate', 'donation'], calls)

    def test_donation_can_be_closed_without_opening_browser(self):
        self.fb.reminder.installed_at = self.now - 10 * DAY
        with patch('fileorbit.feedback_panel.open_link') as link:
            self.assertTrue(self.fb.before_use(lambda: None))
            self.button(self.fb.prompt, 'Not now').invoke()
            self.assertFalse(self.fb.reminder.donation_due())
            link.assert_not_called()


if __name__ == '__main__':
    unittest.main()
