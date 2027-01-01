import configparser
import json
import os
from pathlib import Path
import subprocess
import socket
import time
import urllib.request
import tempfile
import unittest
from unittest.mock import patch
from icloud_ubuntu.core import Manager, Client, atomic_write, clean_env, rpc
from icloud_ubuntu.auth import AuthSession


def data(**changes):
    cache = dict(uploadsQueued=0, uploadsInProgress=0, erroredFiles=0, bytesUsed=0)
    cache.update(changes)
    return dict(inUse=1, diskCache=cache)


class Fixture(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.manager = Manager(self.directory.name)
        self.config = self.manager.directory / 'rclone.conf'
        self.old = '[icloud]\ntype = iclouddrive\napple_id = person@example.test\ntrust_token = old-token\npassword = obscured\n'
        atomic_write(self.config, self.old)
        self.client = self.manager.client('drive')


class CoreTests(Fixture):
    def test_private_files_and_stable_secrets(self):
        first = self.client.secret.read_bytes()
        self.manager.prepare()
        self.assertEqual(self.client.secret.read_bytes(), first)
        self.assertEqual(self.client.secret.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.manager.directory.stat().st_mode & 0o777, 0o700)

    def test_profiles_keep_old_drive_cache_and_separate_photo_cache(self):
        drive, photos = self.client, self.manager.client('photos')
        self.assertEqual(drive.cache, Path(self.directory.name) / '.local/share/icloud-ubuntu-cache')
        self.assertNotEqual(drive.cache, photos.cache)
        self.assertNotEqual(drive.config, photos.config)
        self.assertNotEqual(drive.port, photos.port)
        self.assertNotIn('--read-only', drive.command())
        self.assertNotIn('--read-only', photos.command())
        self.assertTrue(photos.command()[0].endswith('/vendor/rclone-photos'))
        self.assertNotEqual(photos.command()[0],drive.command()[0])
        self.assertIn('icloud:', drive.command())

    def test_mount_guard_preserves_local_files(self):
        self.client.mount.mkdir()
        sample = self.client.mount / 'file'
        sample.write_text('preserve')
        with self.assertRaises(RuntimeError):
            self.client.mount_guard()
        self.assertEqual(sample.read_text(), 'preserve')

    def test_mount_guard_refuses_symlinks(self):
        self.client.mount.symlink_to(self.manager.directory)
        with self.assertRaises(RuntimeError):
            self.client.mount_guard()

    def test_missing_token_requires_gui_auth(self):
        atomic_write(self.config, '[icloud]\ntype=iclouddrive\n')
        with self.assertRaisesRegex(RuntimeError, 'Compte'):
            self.client.validate_config()

    def test_copy_session_does_not_modify_drive(self):
        with patch.object(Manager, 'require_stopped'):
            self.manager.copy_photos_session()
        photos = self.manager.client('photos')
        photos.validate_config()
        self.assertEqual(self.config.read_text(), self.old)
        self.assertIn('service = photos', photos.config.read_text())

    def test_vfs_inuse_is_not_an_open_file_counter(self):
        self.assertTrue(Client.drained(data()))
        for field in ('uploadsQueued', 'uploadsInProgress', 'erroredFiles'):
            self.assertFalse(Client.drained(data(**{field: 1})))

    def test_unknown_cache_does_not_allow_stop(self):
        with patch.object(Client, 'state', return_value='active'), patch.object(Client, 'rc', return_value={}), patch.object(Client, 'ctl') as ctl:
            with self.assertRaises(RuntimeError):
                self.client.stop()
            ctl.assert_not_called()

    def test_stop_rechecks_pending_after_writeback(self):
        with patch.object(Client, 'state', return_value='active'), patch.object(Client, 'rc', side_effect=[data(), data(uploadsQueued=1)]), patch.object(Client, 'ctl') as ctl, patch('icloud_ubuntu.core.time.sleep') as sleep:
            with self.assertRaises(RuntimeError):
                self.client.stop()
            ctl.assert_not_called()
            sleep.assert_called_once_with(6)

    def test_stop_detects_open_mount_users(self):
        with patch.object(Client, 'rc', return_value=data()), patch('icloud_ubuntu.core.os.path.ismount', return_value=True), patch('icloud_ubuntu.core.execute', return_value=subprocess.CompletedProcess([], 0, '1234', '')):
            with self.assertRaisesRegex(RuntimeError, 'application'):
                self.client.check_idle()

    def test_recovery_keeps_dirty_cache(self):
        self.client.cache.mkdir(parents=True)
        file = self.client.cache / 'uncommitted'
        file.write_text('important')
        with patch.object(Client, 'state', return_value='active'), patch.object(Client, 'ctl') as ctl:
            self.client.stop(recovery=True)
            ctl.assert_called_once_with('stop')
        self.assertEqual(file.read_text(), 'important')

    def test_prefs_reject_nested_and_populated_mounts(self):
        values = self.manager.settings()
        values['photos']['mount'] = values['drive']['mount'] + '/Photos'
        with patch.object(Manager, 'require_stopped'), self.assertRaises(RuntimeError):
            self.manager.save_settings(values)
        self.assertFalse(self.manager.settings_path.exists())

    def test_prefs_reject_cache_parent_mount(self):
        values = self.manager.settings()
        values['drive']['mount'] = str(self.manager.home / '.local')
        with patch.object(Manager, 'require_stopped'), self.assertRaises(RuntimeError):
            self.manager.save_settings(values)

    def test_prefs_roundtrip(self):
        values = self.manager.settings()
        values['photos']['cache_gb'] = 25
        with patch.object(Manager, 'require_stopped'):
            self.manager.save_settings(values)
        self.assertEqual(self.manager.client('photos').options['cache_gb'], 25)

    def test_environment_does_not_override_isolated_configs(self):
        with patch.dict(os.environ, {'RCLONE_CONFIG': '/wrong', 'RCLONE_RC_NO_AUTH': 'true', 'LANG': 'fr_FR.UTF-8'}):
            env = clean_env()
        self.assertNotIn('RCLONE_CONFIG', env)
        self.assertNotIn('RCLONE_RC_NO_AUTH', env)
        self.assertEqual(env['LANG'], 'fr_FR.UTF-8')

    def test_service_install_preserves_cache_and_session(self):
        with patch('icloud_ubuntu.core.execute') as execute:
            self.manager.install_services()
        execute.assert_called_once_with(['systemctl', '--user', 'daemon-reload'])
        text = (self.manager.home / '.config/systemd/user/icloud-ubuntu-photos.service').read_text()
        self.assertIn('run --service photos', text)
        self.assertIn('UMask=0077', text)
        self.assertEqual(self.config.read_text(), self.old)

    def test_status_reports_cached_error_not_healthy_mount(self):
        with patch.object(Client, 'state', return_value='active'), patch.object(Client, 'ctl', return_value=subprocess.CompletedProcess([], 0)), patch.object(Client, 'rc', side_effect=[data(), {'lastError': 'authentication expired'}]):
            result = self.client.snapshot()
        self.assertEqual(result['level'], 'error')


class AuthTests(Fixture):
    def setUp(self):
        super().setUp()
        self.auth = AuthSession(self.manager)
        self.addCleanup(self.auth.close)

    def test_app_password_rejected_without_contacting_apple(self):
        with patch.object(Manager, 'require_stopped'), patch.object(AuthSession, 'start_server') as start:
            with self.assertRaisesRegex(RuntimeError, 'application'):
                self.auth.begin('person@example.test', 'abcd-efgh-ijkl-mnop')
        start.assert_not_called()

    def test_account_switch_rejected_to_protect_dirty_cache(self):
        with patch.object(Manager, 'require_stopped'), self.assertRaisesRegex(RuntimeError, 'autre compte'):
            self.auth.begin('other@example.test', 'password')

    def test_staged_question_does_not_replace_good_session(self):
        response = {'State': 'two-factor', 'Option': {'Name': 'config_2fa', 'Required': True}}
        with patch.object(Manager, 'require_stopped'), patch.object(AuthSession, 'start_server'), patch('icloud_ubuntu.auth.rpc', return_value=response) as call:
            self.auth.begin('person@example.test', 'normal-password')
            self.assertFalse(self.auth.complete)
            self.auth.answer('123456')
        body = call.call_args.args[3]
        self.assertEqual(body['opt']['result'], '123456')
        self.assertTrue(body['opt']['continue'])
        self.assertEqual(self.config.read_text(), self.old)

    def test_auth_failure_preserves_config_and_redacts_password(self):
        with patch.object(Manager, 'require_stopped'), patch.object(AuthSession, 'start_server'), patch('icloud_ubuntu.auth.rpc', side_effect=RuntimeError('failed normal-password')):
            with self.assertRaises(RuntimeError) as context:
                self.auth.begin('person@example.test', 'normal-password')
        self.assertNotIn('normal-password', str(context.exception))
        self.assertEqual(self.config.read_text(), self.old)

    def test_completion_without_token_fails(self):
        with patch('icloud_ubuntu.auth.rpc', return_value={}), self.assertRaisesRegex(RuntimeError, 'jeton'):
            self.auth.call('config/create', {})

    def test_commit_preserves_backup_and_promotes_both_profiles(self):
        atomic_write(self.auth.path, self.old.replace('old-token', 'new-token'))
        self.auth.complete = True
        with patch.object(Manager, 'require_stopped'):
            self.auth.commit()
        self.assertIn('new-token', self.config.read_text())
        self.assertEqual(self.config.with_suffix('.conf.previous').read_text(), self.old)
        self.manager.client('photos').validate_config()

    def test_cancel_removes_staged_secrets_only(self):
        atomic_write(self.auth.path, 'secret')
        self.auth.close()
        self.assertFalse(self.auth.path.exists())
        self.assertEqual(self.config.read_text(), self.old)


class RealRcloneTests(Fixture):
    @unittest.skipUnless(os.environ.get('ICLOUD_TEST_RCLONE'), 'Set ICLOUD_TEST_RCLONE for real-engine tests')
    def test_real_vfs_writeback_and_stats(self):
        binary = os.environ['ICLOUD_TEST_RCLONE']
        root = Path(self.directory.name) / 'remote'
        root.mkdir()
        cache = Path(self.directory.name) / 'cache'
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            web_port = sock.getsockname()[1]
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            rc_port = sock.getsockname()[1]
        env = clean_env()
        env.update(RCLONE_RC_USER='icloud-ubuntu', RCLONE_RC_PASS='local-test-secret')
        process = subprocess.Popen([binary, 'serve', 'webdav', str(root), '--addr', f'127.0.0.1:{web_port}',
            '--config', str(Path(self.directory.name) / 'test.conf'), '--cache-dir', str(cache),
            '--vfs-cache-mode', 'full', '--vfs-write-back', '1s', '--rc', '--rc-addr', f'127.0.0.1:{rc_port}'],
            env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            url = f'http://127.0.0.1:{rc_port}/'
            for _ in range(50):
                try:
                    initial = rpc(url, 'local-test-secret', 'vfs/stats', timeout=0.3)
                    break
                except Exception:
                    time.sleep(0.1)
            else:
                self.fail('Real VFS server did not start')
            self.assertGreater(initial['inUse'], 0)
            self.assertTrue(Client.drained(initial))
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            content = b'Local integration sample\n'
            request = urllib.request.Request(f'http://127.0.0.1:{web_port}/sample.txt', data=content, method='PUT')
            with opener.open(request, timeout=5) as response:
                self.assertIn(response.status, (200, 201, 204))
            queued = rpc(url, 'local-test-secret', 'vfs/stats')
            self.assertFalse(Client.drained(queued))
            for _ in range(60):
                final = rpc(url, 'local-test-secret', 'vfs/stats')
                if Client.drained(final):
                    break
                time.sleep(0.1)
            self.assertTrue(Client.drained(final))
            self.assertEqual((root / 'sample.txt').read_bytes(), content)
        finally:
            process.terminate()
            process.wait(timeout=10)

    @unittest.skipUnless(os.environ.get('ICLOUD_TEST_RCLONE'), 'Set ICLOUD_TEST_RCLONE for real-engine tests')
    def test_real_config_state_machine_and_authentication(self):
        binary = os.environ['ICLOUD_TEST_RCLONE']
        with patch.object(Manager, 'binary', return_value=binary):
            auth = AuthSession(self.manager)
            self.addCleanup(auth.close)
            auth.start_server()
            with self.assertRaises(RuntimeError):
                rpc(auth.url, 'wrong-password', 'config/listremotes')
            question = rpc(auth.url, auth.secret, 'config/create', {'name': 'test', 'type': 'local',
                           'parameters': {}, 'opt': {'nonInteractive': True, 'all': True}})
            asked = 0
            while question.get('State'):
                asked += 1
                self.assertLess(asked, 100)
                value = question['Option'].get('Default', '')
                value = str(value).lower() if isinstance(value, bool) else str(value or '')
                question = rpc(auth.url, auth.secret, 'config/update', {'name': 'test', 'parameters': {},
                    'opt': {'nonInteractive': True, 'continue': True, 'state': question['State'], 'result': value}})
            self.assertGreater(asked, 0)
            self.assertEqual(rpc(auth.url, auth.secret, 'config/get', {'name': 'test'})['type'], 'local')


if __name__ == '__main__':
    unittest.main()

class PhotoLifecycle(Fixture):
    def test_stale_only(self):
        c = self.manager.client('photos')
        path = str(c.mount).replace(' ', r'\040')
        row = f'23 22 0:1 / {path} rw - fuse.rclone icloud: rw,user_id={os.getuid()}'
        with patch.object(Path, 'read_text', return_value=row):
            self.assertEqual(c.photo_mount_id(), '23')
        with patch.object(Path, 'read_text', return_value=row.replace('icloud:', 'other:')):
            self.assertIsNone(c.photo_mount_id())
        with patch.object(c,'photo_mount_id',side_effect=['23','23',None]),patch('os.stat',side_effect=OSError(107,'stale')),patch('icloud_ubuntu.core.execute') as run:
            c.cleanup()
            self.assertEqual(run.call_args.args[0],['fusermount3','-u','--',c.mount])
        c.mount.mkdir(parents=True)
        with patch.object(c,'photo_mount_id',return_value='23'),patch('icloud_ubuntu.core.execute') as run:
            c.cleanup()
            run.assert_not_called()
    def test_photo_stop(self):
        c = self.manager.client('photos')
        with patch.object(c,'state',return_value='active'),patch.object(c,'photo_mount_id',return_value='23'),patch.object(c,'cleanup'),patch.object(c,'photo_writing',return_value=False),patch.object(c,'ctl') as ctl,patch.object(c,'rc') as rc:
            rc.return_value={'diskCache':{'uploadsQueued':0,'uploadsInProgress':1}}
            with self.assertRaises(RuntimeError):
                c.stop()
            ctl.assert_not_called()
            rc.return_value['diskCache']['uploadsInProgress']=0
            c.stop()
            ctl.assert_called_once_with('stop')

    def test_system_pictures(self):
        atomic_write(self.manager.home/'.config/user-dirs.dirs','XDG_PICTURES_DIR="$HOME/Mes Images"')
        atomic_write(self.manager.settings_path,json.dumps({'photos':{'mount':'/ancien','cache_gb':32}}))
        c=self.manager.client('photos')
        self.assertEqual(c.mount,self.manager.home/'Mes Images/iCloud Photos')
        self.assertEqual(c.options['cache_gb'],32)
        self.assertEqual(str(c.mount),self.manager.photo_environment()['ICLOUD_MOUNT'])
