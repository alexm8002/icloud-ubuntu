import os
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from tempfile import TemporaryDirectory
from icloud_ubuntu.cloud import quota,profile
from icloud_ubuntu.core import Manager,Client
from icloud_ubuntu.offline import action,root


class FeaturesTest(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.m = Manager(tmp.name)
        self.src = self.m.client('drive').mount/'one.txt'
        self.src.parent.mkdir()
        self.src.write_bytes(b'original')
        self.dst = root(self.m.home)/'drive/one.txt'
        for ctx in [patch('os.path.ismount',return_value=True),patch.object(Client,'rc',return_value={'diskCache':dict(uploadsQueued=0,uploadsInProgress=0,erroredFiles=0)})]:
            ctx.start()
            self.addCleanup(ctx.stop)

    def test_keep_release_only_copy(self):
        action(self.m,'keep',self.src)
        self.assertEqual(self.dst.read_bytes(),b'original')
        self.assertEqual(self.dst.stat().st_mode & 0o777,0o400)
        action(self.m,'release',self.src)
        self.assertFalse(self.dst.exists())
        self.assertEqual(self.src.read_bytes(),b'original')

    def test_pending(self):
        action(self.m,'keep',self.src)
        with patch.object(Client,'rc',return_value={'diskCache':dict(uploadsQueued=1,uploadsInProgress=0,erroredFiles=0)}):
            with self.assertRaises(RuntimeError):
                action(self.m,'release',self.src)
        self.assertTrue(self.dst.exists())

    def test_preserves_changes(self):
        action(self.m,'keep',self.src)
        self.dst.chmod(0o600)
        self.dst.write_bytes(b'changed')
        for mode in ['keep','release']:
            with self.assertRaises(RuntimeError):
                action(self.m,mode,self.src)
        self.assertEqual(self.dst.read_bytes(),b'changed')

    def test_changed_source(self):
        action(self.m,'keep',self.src)
        self.src.write_bytes(b'new')
        with self.assertRaises(RuntimeError):
            action(self.m,'release',self.src)
        action(self.m,'keep',self.src)
        self.assertEqual(self.dst.read_bytes(),b'new')

    def test_symlink_traversal(self):
        link = self.src.parent/'link'
        link.symlink_to(self.src)
        for path in [link,self.src.parent/'..'/'unexpected']:
            with self.assertRaises(RuntimeError):
                action(self.m,'keep',path)

    def test_quota(self):
        result = quota(dict(storageUsageInfo=dict(totalStorageInBytes=100,usedStorageInBytes=87),
                storageUsageByMedia=[dict(displayLabel='Drive',usageInBytes=25)],quotaStatus=dict(paidQuota=True)))
        self.assertEqual(result['parts'],[('Drive',25),('Autres',62)])
        self.assertEqual(result['plan'],'iCloud+')

    def test_profile_partial(self):
        (self.m.directory/'rclone.conf').write_text('[icloud]\ncookies=abc\n')
        with patch('icloud_ubuntu.cloud.fetch',side_effect=[OSError(),{'dsInfo':{'fullName':'Camille'}}]):
            self.assertEqual(profile(self.m),{'name':'Camille'})
