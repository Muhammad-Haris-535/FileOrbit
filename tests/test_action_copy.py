import unittest

from fileorbit.action_copy import HELP, LABELS
from fileorbit.orbit_render import ICONS, _text_font, wrapped_lines
from fileorbit.selection import TARGETS


class ActionCopyTest(unittest.TestCase):
    def test_every_user_action_has_help(self):
        expected=(set(ICONS)-{'folder'}) | set(TARGETS)
        self.assertEqual(expected,set(HELP))
        self.assertTrue(all(HELP[key].endswith('.') for key in expected))

    def test_all_labels_fit_whole_in_two_lines_at_supported_dpis(self):
        titles=set(LABELS.values()) | set(TARGETS) | {
            'Run at sign-in: On','Run at sign-in: Off','Animations: On','Animations: Off',
            'Language: English + Urdu','Language: Urdu','Language: English',
        }
        for scale in (.75,1,1.25,1.5,2):
            for title in titles:
                with self.subTest(title=title,scale=scale):
                    width=round(104*scale)
                    size,lines=wrapped_lines(title,round(15*scale),width,2,True)
                    self.assertGreaterEqual(size,round(12*scale))
                    self.assertLessEqual(len(lines),2)
                    self.assertEqual(' '.join(lines),title)
                    self.assertTrue(all(_text_font(size,True).getlength(line)<=width for line in lines))

    def test_help_keeps_every_word_in_four_lines(self):
        for key,description in HELP.items():
            with self.subTest(key=key):
                size,lines=wrapped_lines(description,15,153,4)
                self.assertGreaterEqual(size,13)
                self.assertLessEqual(len(lines),4)
                self.assertEqual(' '.join(lines),description)
