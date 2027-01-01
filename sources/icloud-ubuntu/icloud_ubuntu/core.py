"""Two independent FUSE services, compatible with the v0.1 Drive cache."""
import errno
import hashlib
import base64
import configparser
import io
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
PROFILES = {
    'drive': ('iCloud Drive', 'icloud-ubuntu.service', 55872),
    'photos': ('iCloud Photos', 'icloud-ubuntu-photos.service', 55873),
}


def atomic_write(path, content, mode=0o600):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.' + path.name, dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(content.encode() if isinstance(content, str) else content)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(name, mode)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def execute(args, timeout=30, check=True):
    result = subprocess.run([str(a) for a in args], stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, timeout=timeout)
    if check and result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip() or 'Commande échouée.')
    return result


def clean_env():
    return {key: value for key, value in os.environ.items() if not key.startswith('RCLONE_')}


def rpc(url, secret, endpoint, data=None, timeout=5):
    credential = base64.b64encode(('icloud-ubuntu:' + secret).encode()).decode()
    request = urllib.request.Request(url + endpoint, data=json.dumps(data or {}).encode(),
        headers={'Authorization': 'Basic ' + credential, 'Content-Type': 'application/json'})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        # The RC error response may echo input fields; NEVER display the full body.
        try:
            detail = json.loads(exc.read()).get('error', '')
        except (ValueError, OSError):
            detail = ''
        raise RuntimeError(detail or f'Le moteur a refusé la requête (HTTP {exc.code}).') from None


def read_config(path):
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        parser.read(path)
    except configparser.Error:
        raise RuntimeError('Configuration illisible ou chiffrée : le déverrouillage de ce format n’est pas pris en charge.') from None
    return parser


class Manager:
    def __init__(self, home=None):
        self.home = Path(home or Path.home())
        self.directory = self.home / '.config/icloud-ubuntu'
        self.settings_path = self.directory / 'settings.json'
        self.prepare()

    def prepare(self):
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.directory.chmod(0o700)
        for name in ('rc-secret', 'rc-secret-photos'):
            path = self.directory / name
            if not path.exists():
                try:
                    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                    with os.fdopen(fd, 'w') as stream:
                        stream.write(secrets.token_urlsafe(32))
                except FileExistsError:
                    pass
            path.chmod(0o600)

    def pictures(self):
        user_dirs = self.home / '.config/user-dirs.dirs'
        if user_dirs.exists():
            for line in user_dirs.read_text().splitlines():
                match = re.fullmatch(r'\s*XDG_PICTURES_DIR="([^"]+)"\s*', line)
                if match:
                    folder = Path(match[1].replace('$HOME', str(self.home), 1))
                    if folder.is_absolute() and folder != self.home and '..' not in folder.parts:
                        return folder
        return self.home / ('Pictures' if (self.home / 'Pictures').is_dir() else 'Images')

    def photo_environment(self):
        conf = self.directory / 'photos.conf'
        account = read_config(conf).get('icloud', 'apple_id', fallback='') if conf.exists() else ''
        identity = (account or self.account()).strip().casefold()
        root = self.home / '.local/share/icloud-ubuntu-library' / hashlib.sha256(identity.encode()).hexdigest()
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        return dict(ICLOUD_LIBRARY=str(root), ICLOUD_MOUNT=str(self.pictures() / 'iCloud Photos'))

    def open_library(self):
        env = clean_env()
        env.update(self.photo_environment())
        lib = ROOT / 'usr/lib'
        os.execve('/lib64/ld-linux-x86-64.so.2', ['ld-linux-x86-64.so.2', '--library-path',
                  str(lib), str(ROOT / 'vendor/photos')], env)

    def settings(self):
        values = {'drive': {'mount': str(self.home / 'iCloud Drive'), 'cache_gb': 10},
                  'photos': {'mount': str(self.home / 'iCloud Photos'), 'cache_gb': 10},
                  'refresh_seconds': 60}
        if self.settings_path.exists():
            try:
                saved = json.loads(self.settings_path.read_text())
                for key in PROFILES:
                    values[key].update(saved.get(key, {}))
                values['refresh_seconds'] = saved.get('refresh_seconds', 60)
            except (ValueError, TypeError, AttributeError):
                raise RuntimeError('Le fichier de préférences est illisible.') from None
        values['photos']['mount'] = str(self.pictures() / 'iCloud Photos')
        return values

    def save_settings(self, values):
        self.require_stopped()
        if values['photos']['mount'] != str(self.pictures() / 'iCloud Photos'):
            raise RuntimeError('Photos utilise le dossier Images du système.')
        paths = []
        for key in PROFILES:
            path = Path(values[key]['mount']).expanduser()
            if not path.is_absolute() or path.is_symlink() or not str(path).startswith(str(self.home) + '/'):
                raise RuntimeError('Choisissez un dossier absolu dans votre dossier personnel, sans lien symbolique.')
            path = path.resolve()
            if not path.is_relative_to(self.home.resolve()):
                raise RuntimeError('Le dossier choisi sort du dossier personnel via un lien symbolique.')
            if path == self.home or self.directory == path or self.directory.is_relative_to(path) or path.is_relative_to(self.directory):
                raise RuntimeError('Ce dossier est réservé à la configuration.')
            for cache in (self.home / '.local/share/icloud-ubuntu-cache', self.home / '.local/share/icloud-ubuntu-photos-cache', self.home / '.local/share/icloud-ubuntu-offline'):
                if path == cache or path.is_relative_to(cache) or cache.is_relative_to(path):
                    raise RuntimeError('Le point de montage ne doit pas contenir le cache, ni être dans le cache.')
            if path.exists() and (not path.is_dir() or any(path.iterdir())):
                raise RuntimeError('Les points de montage doivent être des dossiers vides.')
            if not 1 <= int(values[key]['cache_gb']) <= 1000:
                raise RuntimeError('Le cache doit être compris entre 1 et 1000 Gio.')
            paths.append(path)
            values[key]['mount'] = str(path)
        if paths[0] == paths[1] or paths[0].is_relative_to(paths[1]) or paths[1].is_relative_to(paths[0]):
            raise RuntimeError('Drive et Photos nécessitent deux dossiers distincts et non imbriqués.')
        if not 30 <= int(values['refresh_seconds']) <= 3600:
            raise RuntimeError('Le délai doit être compris entre 30 et 3600 secondes.')
        atomic_write(self.settings_path, json.dumps(values, indent=2))

    def client(self, service):
        return Client(self, service)

    def require_stopped(self):
        for key in PROFILES:
            client = self.client(key)
            if client.state() in ('active', 'activating', 'deactivating', 'reloading') or os.path.ismount(client.mount):
                raise RuntimeError('Arrêtez Drive et Photos avant de modifier la configuration.')

    def binary(self):
        bundled = ROOT / 'vendor/rclone'
        if bundled.is_file():
            return str(bundled)
        binary = shutil.which('rclone')
        if not binary:
            raise RuntimeError('Moteur absent. Installez le paquet iCloud Ubuntu complet.')
        return binary

    def check_engine(self):
        result = execute([self.binary(), 'help', 'backend', 'iclouddrive'])
        if '--iclouddrive-service' not in result.stdout:
            raise RuntimeError('Ce moteur ne prend pas en charge Photos. Installez le paquet complet.')

    def account(self):
        return read_config(self.directory / 'rclone.conf').get('icloud', 'apple_id', fallback='')

    def copy_photos_session(self):
        self.require_stopped()
        source = self.directory / 'rclone.conf'
        self.client('drive').validate_config()
        parser = read_config(source)
        parser.set('icloud', 'service', 'photos')
        stream = io.StringIO()
        parser.write(stream)
        atomic_write(self.directory / 'photos.conf', stream.getvalue())

    def install_services(self):
        """User files only; never kill an old mount or overwrite its cache."""
        entry = '/usr/bin/icloud-ubuntu' if ROOT == Path('/opt/icloud-ubuntu') else str(ROOT / 'icloud-ubuntu')
        unit_dir = self.home / '.config/systemd/user'
        unit_dir.mkdir(parents=True, exist_ok=True)
        def quoted(value):
            return '"' + value.replace('\\', '\\\\').replace('"', '\\"').replace('%', '%%').replace('$', '$$') + '"'
        for key, (_, unit, _) in PROFILES.items():
            content = ('[Unit]\nDescription=iCloud Ubuntu ' + key + '\nStartLimitIntervalSec=300\nStartLimitBurst=3\n'
                       '[Service]\nType=simple\nExecStart=' + quoted(entry) + ' run --service ' + key + '\n'
                       'Environment=PATH=/usr/local/bin:/usr/bin:/bin\nUMask=0077\nRestart=on-failure\n'
                       'RestartSec=30\nTimeoutStopSec=120\nKillSignal=SIGINT\n'
                       '[Install]\nWantedBy=default.target\n')
            if key == 'photos':
                content = content.replace('TimeoutStopSec=120', 'TimeoutStopSec=30').replace(
                    '[Install]', 'SuccessExitStatus=130 SIGINT\nExecStopPost=' + quoted(entry) + ' cleanup --service photos\n[Install]')
            atomic_write(unit_dir / unit, content, 0o644)
        execute(['systemctl', '--user', 'daemon-reload'])
        if (ROOT / 'usr/bin/python3.13').exists():
            desktop = (ROOT / 'app.desktop').read_text().replace('@ROOT@', str(ROOT).replace('%', '%%'))
            atomic_write(self.home / '.local/share/applications/icloud-ubuntu-v2.desktop', desktop, 0o644)
            atomic_write(self.home / '.local/share/applications/fr.icloudubuntu.Photos.desktop',
                         desktop.replace('Name=iCloud Ubuntu', 'Name=Photos iCloud').replace('icloud-ubuntu"','icloud-ubuntu" library').replace('/cloud.svg','/photos.svg').replace('Network;Utility;', 'Graphics;Photography;'), 0o644)
            if (self.home / '.config/autostart/icloud-ubuntu.desktop').is_file():
                self.tray_autostart(True)
        # Migrate the old per-user launchers so the menu/PATH opens this version.
        if entry == '/usr/bin/icloud-ubuntu':
            atomic_write(self.home / '.local/bin/icloud-ubuntu', '#!/bin/sh\nexec /usr/bin/icloud-ubuntu "$@"\n', 0o755)
            old_desktop = self.home / '.local/share/applications/icloud-ubuntu.desktop'
            if old_desktop.exists():
                atomic_write(old_desktop, '[Desktop Entry]\nType=Application\nName=iCloud Ubuntu (ancienne version)\nHidden=true\n', 0o644)
        return 'Services installés. Les montages déjà actifs restent en fonctionnement jusqu’au prochain redémarrage.'

    def tray_autostart(self, enabled):
        path = self.home / '.config/autostart/icloud-ubuntu.desktop'
        if enabled:
            entry = '/usr/bin/icloud-ubuntu' if ROOT == Path('/opt/icloud-ubuntu') else str(ROOT / 'icloud-ubuntu')
            escaped = entry.replace('\\', '\\\\\\\\').replace('"', '\\\\"').replace('$', '\\\\$').replace('`', '\\\\`').replace('%', '%%')
            atomic_write(path, '[Desktop Entry]\nType=Application\nName=iCloud Ubuntu\n'
                         f'Exec="{escaped}" tray\nTerminal=false\nX-GNOME-Autostart-enabled=true\n', 0o644)
        else:
            path.unlink(missing_ok=True)


class Client:
    def __init__(self, manager, service='drive'):
        self.manager = manager
        self.service = service
        self.label, self.unit, self.port = PROFILES[service]
        self.config = manager.directory / ('rclone.conf' if service == 'drive' else 'photos.conf')
        self.secret = manager.directory / ('rc-secret' if service == 'drive' else 'rc-secret-photos')
        self.cache = manager.home / '.local/share' / ('icloud-ubuntu-cache' if service == 'drive' else 'icloud-ubuntu-photos-cache')
        self.options = manager.settings()[service]
        self.mount = Path(self.options['mount'])

    def ctl(self, *args, check=True):
        return execute(['systemctl', '--user', *args, self.unit], check=check, timeout=135)

    def state(self):
        return self.ctl('is-active', check=False).stdout.strip() or 'inactive'

    def validate_config(self):
        parser = read_config(self.config)
        if parser.get('icloud', 'type', fallback='') != 'iclouddrive':
            raise RuntimeError('Configurez votre compte Apple dans la rubrique Compte Apple.')
        if not parser.get('icloud', 'trust_token', fallback=''):
            raise RuntimeError('Authentification Apple nécessaire : ouvrez la rubrique Compte Apple.')
        if parser.get('icloud', 'service', fallback='drive') != self.service:
            raise RuntimeError('La configuration ne correspond pas au service sélectionné.')
        self.config.chmod(0o600)

    def photo_mount_id(self):
        if self.service != 'photos':
            return None
        for line in reversed(Path('/proc/self/mountinfo').read_text(errors='surrogateescape').splitlines()):
            left, right = line.split(' - ', 1)
            fields = left.split()
            path = re.sub(r'\\([0-7]{3})', lambda m: chr(int(m[1], 8)), fields[4])
            if path != str(self.mount):
                continue
            kind, source, options = right.split()[:3]
            if (kind == 'fuse.rclone' and source in ('icloud:', 'icloud-ubuntu-photos')
                    and f'user_id={os.getuid()}' in options.split(',')):
                return fields[0]
            break
        return None

    def cleanup(self):
        mount_id = self.photo_mount_id()
        if not mount_id:
            return
        try:
            os.stat(self.mount)
            return  # never detach a live session
        except OSError as exc:
            if exc.errno != errno.ENOTCONN:
                raise
        for flag in ('-u', '-uz'):
            if self.photo_mount_id() != mount_id:
                return
            execute(['fusermount3', flag, '--', self.mount], check=False, timeout=8)
        if self.photo_mount_id() == mount_id:
            raise RuntimeError('Impossible de détacher l’ancien montage Photos.')

    def photo_writing(self, mount_id):
        # A file staged by Nautilus is not in rclone writeback until close.
        for proc in Path('/proc').glob('[0-9]*'):
            try:
                if proc.stat().st_uid != os.getuid():
                    continue
                for fd in (proc / 'fdinfo').iterdir():
                    try:
                        info = dict(line.split(':', 1) for line in fd.read_text().splitlines() if ':' in line)
                        if info.get('mnt_id', '').strip() == mount_id and int(info['flags'], 8) & os.O_ACCMODE:
                            return True
                    except (OSError, KeyError, ValueError):
                        continue
            except OSError:
                continue
        return False

    def mount_guard(self):
        self.cleanup()
        if self.service == 'photos':
            drive = Path(self.manager.settings()['drive']['mount'])
            if self.mount.is_relative_to(drive) or drive.is_relative_to(self.mount):
                raise RuntimeError('Le montage Drive chevauche le dossier Photos.')
        if self.mount.is_symlink() or os.path.ismount(self.mount):
            raise RuntimeError('Dossier déjà monté ou lien symbolique. Vérifiez les montages existants.')
        self.mount.mkdir(parents=True, mode=0o700, exist_ok=True)
        if any(self.mount.iterdir()):
            raise RuntimeError(f'Le dossier {self.mount} contient des fichiers locaux. Choisissez un dossier vide dans les préférences.')

    def command(self):
        command = [self.manager.binary(), 'mount', 'icloud:', str(self.mount),
                   '--config', str(self.config), '--cache-dir', str(self.cache),
                   '--vfs-cache-mode', 'full', '--vfs-cache-max-size', f"{int(self.options['cache_gb'])}G",
                   '--vfs-cache-max-age', '168h', '--vfs-write-back', '5s',
                   '--dir-cache-time', f"{int(self.manager.settings()['refresh_seconds'])}s", '--poll-interval', '0',
                   '--umask', '077', '--log-level', 'NOTICE', '--rc', '--rc-addr', f'127.0.0.1:{self.port}']
        if self.service == 'photos':
            command[0] = str(ROOT / 'vendor/rclone-photos')
            command += ['--attr-timeout', '1m', '--devname', 'icloud-ubuntu-photos']
        return command

    def run(self):
        os.umask(0o077)
        self.manager.check_engine()
        self.validate_config()
        if not Path('/dev/fuse').exists() or not shutil.which('fusermount3'):
            raise RuntimeError('FUSE3 indisponible. Vérifiez l’installation du paquet et le support FUSE du système.')
        self.mount_guard()
        self.cache.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.cache.chmod(0o700)
        env = clean_env()
        if self.service == 'photos':
            env.update(self.manager.photo_environment())
        env.update(RCLONE_RC_USER='icloud-ubuntu', RCLONE_RC_PASS=self.secret.read_text().strip())
        command = self.command()
        os.execve(command[0], command, env)

    def rc(self, endpoint, data=None):
        return rpc(f'http://127.0.0.1:{self.port}/', self.secret.read_text().strip(), endpoint, data)

    @staticmethod
    def drained(stats):
        cache = stats['diskCache']
        # inUse counts VFS instances, NOT open files (v0.1 incorrectly used it).
        return all(cache[key] == 0 for key in ('uploadsQueued', 'uploadsInProgress', 'erroredFiles'))

    def check_offline_idle(self):
        if not self.drained(self.rc('vfs/stats')) or self.rc('core/stats').get('transferring'):
            raise RuntimeError('Attendez la fin des transferts et la résolution des erreurs.')

    def check_idle(self):
        if not self.drained(self.rc('vfs/stats')):
            raise RuntimeError('Des envois ou des erreurs restent en attente. Attendez la fin des transferts.')
        if os.path.ismount(self.mount):
            use = execute(['fuser', '-m', str(self.mount)], check=False)
            if use.returncode not in (0, 1):
                raise RuntimeError('Impossible de vérifier les fichiers ouverts.')
            if use.returncode == 0 and use.stdout.strip():
                raise RuntimeError('Ce dossier est utilisé par une application. Fermez les documents et les fenêtres qui l’utilisent.')

    def stop(self, recovery=False):
        state = self.state()
        if self.service == 'photos' and not self.photo_mount_id():
            old = self.manager.home / 'iCloud Photos'
            if self.manager.settings_path.exists():
                old = Path(json.loads(self.manager.settings_path.read_text()).get('photos', {}).get('mount',str(old)))
            if old != self.mount:
                legacy = self.manager.client('photos')
                legacy.mount = old
                if legacy.photo_mount_id():
                    return legacy.stop(recovery)
        if self.service == 'photos' and not recovery:
            mount_id = self.photo_mount_id()
            if state in ('active', 'reloading') and mount_id:
                try:
                    cache = self.rc('vfs/stats')['diskCache']
                except (OSError, KeyError, RuntimeError, ValueError):
                    self.cleanup()
                    if self.photo_mount_id():
                        raise RuntimeError('État des envois inconnu. Utilisez l’arrêt de récupération dans Diagnostic.')
                else:
                    if cache['uploadsInProgress'] or cache['uploadsQueued'] or self.photo_writing(mount_id):
                        raise RuntimeError('Une copie vers Photos est en cours. Attendez sa fin.')
        elif state in ('active', 'activating', 'reloading') and not recovery:
            try:
                self.check_idle()
                time.sleep(6)
                self.check_idle()
            except (KeyError, OSError, urllib.error.URLError) as exc:
                raise RuntimeError('État des transferts inconnu. Consultez le diagnostic avant un arrêt de récupération.') from exc
        self.ctl('stop')
        self.cleanup()
        return self.label + ' arrêté. Cache conservé.'

    def restart(self):
        self.stop()
        return self.start()

    def start(self):
        self.manager.check_engine()
        if self.service == 'photos' and not self.config.exists():
            # A second config prevents concurrent rclone processes overwriting auth.
            # Drive need not be stopped for this initial snapshot: its atomic file
            # replacement guarantees either a complete old or complete new file.
            parser = read_config(self.manager.directory / 'rclone.conf')
            if not parser.has_section('icloud'):
                raise RuntimeError('Connectez d’abord votre compte Apple.')
            parser.set('icloud', 'service', 'photos')
            stream = io.StringIO()
            parser.write(stream)
            atomic_write(self.config, stream.getvalue())
        self.validate_config()
        if self.state() == 'active':
            return self.label + ' est déjà démarré.'
        self.mount_guard()
        self.ctl('reset-failed', check=False)
        self.ctl('start')
        if self.service == 'photos':
            for _ in range(60):
                if self.photo_mount_id() and self.state() == 'active':
                    return 'Photos démarré.'
                if self.state() in ('failed', 'inactive'):
                    break
                time.sleep(0.25)
            raise RuntimeError('Montage Photos non confirmé. Consultez le journal.')
        return 'Démarrage de ' + self.label + ' demandé.'

    def snapshot(self):
        state = self.state()
        result = dict(service=self.service, running=state in ('active','activating','reloading'), measured=False, level='idle', text='Arrêté', detail='', cache_gb=0,
                      enabled=self.ctl('is-enabled', check=False).returncode == 0)
        if state in ('failed',):
            result.update(level='error', text='Erreur — consulter le diagnostic')
        elif state in ('activating', 'deactivating', 'reloading'):
            result.update(level='busy', text='Connexion / redémarrage en cours')
        elif state == 'active':
            try:
                cache = self.rc('vfs/stats')['diskCache']
                transfers = self.rc('core/stats')
                queued, sending = cache['uploadsQueued'], cache['uploadsInProgress']
                active = transfers.get('transferring') or []
                downloading = len(active)
                result['queued'] = queued
                result['transfers'] = [dict(name=str(t.get('name') or 'Fichier'),size=max(0,int(t.get('size') or 0)),
                    bytes=max(0,int(t.get('bytes') or 0)),speed=max(0,int(t.get('speedAvg') or t.get('speed') or 0)))
                    for t in active if isinstance(t,dict)]
                result['measured'] = True
                result['cache_gb'] = cache['bytesUsed'] / 1024**3
                if cache.get('outOfSpace') or cache['erroredFiles']:
                    result.update(level='error', text='Erreur de transfert ou cache saturé')
                elif transfers.get('lastError'):
                    result.update(level='error', text='Erreur signalée — consulter le diagnostic')
                elif queued or sending or downloading:
                    result.update(level='busy', text='Transferts en cours')
                elif os.path.ismount(self.mount):
                    result.update(level='ok', text='Monté — lecture seule' if self.service == 'photos' else 'Monté — aucun envoi en attente')
                else:
                    result.update(level='busy', text='Montage en cours')
                result['detail'] = f'{queued} en attente · {sending} envoi(s) · {downloading} transfert(s) actif(s)'
            except Exception:
                result.update(level='error', text='Service actif, montage non confirmé')
        return result

    def logs(self):
        raw = execute(['journalctl', '--user', '-u', self.unit, '-n', '80', '--no-pager']).stdout
        # Redact known local config values; do not expose config dumps.
        parser = read_config(self.config)
        if parser.has_section('icloud'):
            for key in ('password', 'cookies', 'trust_token'):
                value = parser.get('icloud', key, fallback='')
                if value:
                    raw = raw.replace(value, '[masqué]')
        return raw

    def open_folder(self):
        if not os.path.ismount(self.mount):
            raise RuntimeError('Le dossier n’est pas encore monté.')
        subprocess.Popen(['xdg-open', str(self.mount)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return 'Dossier ouvert.'

    def refresh(self):
        # Drop directory metadata only, never file data or dirty VFS cache.
        self.rc('vfs/forget')
        return 'Listes invalidées ; les dossiers seront relus à leur prochaine ouverture.'
