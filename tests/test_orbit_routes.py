"""Verify immutable FileOrbit context routing without a window server."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from fileorbit.context_view import ContextView
from fileorbit.selection import capabilities

class RoutingTest(unittest.TestCase):
    def context(self,files):
        app=SimpleNamespace(root=SimpleNamespace(after_idle=Mock()),choose=Mock(),
                            engine=SimpleNamespace(is_file=lambda:False))
        q=ContextView.__new__(ContextView)
        q.app=app
        q.paths=tuple(files)
        q.point=(-150,26)
        q.base=capabilities(files)
        q.history=[]
        q.page='root'
        q.hover=q.keyboard=q.previous=q.picker=None
        q.schedule=Mock()
        q.close=Mock()
        q.motion=False
        return q

    def test_format_targets_reuse_context_and_delegate_to_native_save_flow(self):
        q=self.context([r'C:\Users\test\my-file.png'])
        q.act('Change Format')
        self.assertEqual(q.page,'format')
        self.assertIn('JPG',q.actions)
        self.assertNotIn('PNG',q.actions)
        self.assertEqual(len(q.actions),7)
        q.close.assert_not_called()
        q.act('JPG')
        q.close.assert_called_once()
        q.app.root.after_idle.assert_called_once_with(q.app.choose,'JPG',list(q.paths),q.point)

    def test_single_image_text_reader_and_existing_duplicate(self):
        q=self.context(['sample.png'])
        self.assertIn('Text Reader',q.actions)
        q.act('Text Reader')
        q.app.root.after_idle.assert_called_once_with(q.app.choose,'Text Reader',list(q.paths),q.point)
        q.act('More')
        self.assertIn('Duplicate',q.actions)

    def test_pdf_controls_keep_existing_handlers(self):
        q=self.context([r'C:\test\three-pages.pdf'])
        for key in ['To Images','To Word','Compress','Split','Merge','Organize','Protect']:
            self.assertIn(key,q.actions)
        q.act('To Word')
        q.app.root.after_idle.assert_called_once_with(q.app.choose,'To Word',list(q.paths),q.point)

    def test_all_selection_types_can_reach_startup_controls_from_more(self):
        for files in [['first.png','second.jpg'],['first.pdf','second.pdf'],['first.pdf','second.png']]:
            q=self.context(files)
            self.assertIn('More',q.actions)
            q.act('More')
            self.assertIn('Startup',q.actions)
            self.assertIn('Exit FileOrbit',q.actions)
            self.assertIn('Create ZIP',q.actions)
            q.act('Back')
            self.assertEqual(q.page,'root')
            q.close.assert_not_called()

if __name__=='__main__':
    unittest.main()
