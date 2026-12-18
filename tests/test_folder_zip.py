import tempfile
import unittest
import zipfile
from pathlib import Path

from fileorbit.core import UserError
from fileorbit.jobs import output_name, run
from fileorbit.selection import capabilities


class FolderZipTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.src=self.root/'Project.assets'
        self.src.mkdir()
        (self.src/'Sub folder').mkdir()
        (self.src/'Empty').mkdir()
        self.files={'notes.txt':b'hello world\n'*4096,'Sub folder/سلام.txt':b'xyz',
                    'Sub folder/.dotfile':b'keep'}
        for name,data in self.files.items():
            (self.src/name).write_bytes(data)
        self.out=self.root/'Project.assets.zip'

    def test_dispatch_and_archive_preserve_tree(self):
        self.assertEqual(capabilities([self.src]),['Compress to ZIP','More'])
        self.assertEqual(capabilities([self.src,self.root/'pic.jpg']),[])
        self.assertEqual(run('zip_folder',(str(self.src),str(self.out))),str(self.out))
        with zipfile.ZipFile(self.out) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(set(archive.namelist()),{'Project.assets/','Project.assets/Empty/',
                'Project.assets/Sub folder/',*('Project.assets/'+name for name in self.files)})
            self.assertLess(archive.getinfo('Project.assets/notes.txt').compress_size,500)
            for name,data in self.files.items():
                self.assertEqual(data,archive.read('Project.assets/'+name))
                self.assertEqual(data,(self.src/name).read_bytes())

    def test_existing_output_and_nested_target_never_overwritten(self):
        self.out.write_bytes(b'existing')
        with self.assertRaisesRegex(UserError,'already exists'):
            run('zip_folder',(self.src,self.out))
        self.assertEqual(self.out.read_bytes(),b'existing')
        alternate=output_name(self.src.parent,self.src.name,'zip')
        self.assertEqual(alternate.name,'Project.assets-2.zip')
        self.assertEqual(run('zip_folder',(self.src,alternate)),str(alternate))
        with self.assertRaisesRegex(UserError,'outside'):
            run('zip_folder',(self.src,self.src/'inside.zip'))

    def test_rejects_links_and_leaves_no_partial_archive(self):
        try:
            (self.src/'link.txt').symlink_to(self.root/'private.txt')
        except OSError as exc:
            self.skipTest(f'Cannot create symlink: {exc}')
        with self.assertRaisesRegex(UserError,'link or junction'):
            run('zip_folder',(self.src,self.out))
        self.assertFalse(self.out.exists())
        self.assertFalse(list(self.root.glob('.fileorbit-*')))


if __name__=='__main__':
    unittest.main()
