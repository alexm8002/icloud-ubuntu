"""Rclone's noninteractive configuration API, presented by a GTK wizard.

Credentials travel in authenticated local HTTP bodies, never argv or a terminal.
The live configuration is replaced only after a complete successful challenge.
"""
import io
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import tempfile
import time
from .core import atomic_write, clean_env, read_config, rpc


class AuthSession:
    def __init__(self, manager):
        self.manager = manager
        self.work = tempfile.TemporaryDirectory(prefix='auth-', dir=manager.directory)
        self.path = Path(self.work.name) / 'rclone.conf'
        self.process = None
        self.secret = secrets.token_urlsafe(32)
        self.password = ''
        self.url = ''
        self.challenge = None
        self.complete = False

    def start_server(self):
        self.manager.check_engine()
        # Bind a random loopback port, then verify the server PID before sending
        # any Apple credentials (including protection against a port race).
        with socket.socket() as reservation:
            reservation.bind(('127.0.0.1', 0))
            port = reservation.getsockname()[1]
        self.url = f'http://127.0.0.1:{port}/'
        env = clean_env()
        env.update(RCLONE_RC_USER='icloud-ubuntu', RCLONE_RC_PASS=self.secret)
        self.process = subprocess.Popen([self.manager.binary(), 'rcd', '--config', str(self.path),
            '--rc-addr', f'127.0.0.1:{port}', '--log-level', 'ERROR'],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            env=env, umask=0o077)
        for _ in range(80):
            if self.process.poll() is not None:
                raise RuntimeError('Le moteur de connexion ne peut pas démarrer.')
            try:
                if rpc(self.url, self.secret, 'core/pid', timeout=0.3)['pid'] == self.process.pid:
                    return
            except Exception:
                pass
            time.sleep(0.1)
        raise RuntimeError('Le moteur de connexion ne répond pas.')

    def call(self, endpoint, body):
        try:
            result = rpc(self.url, self.secret, endpoint, body, timeout=100)
        except Exception as exc:
            message = str(exc)
            if self.password:
                message = message.replace(self.password, '[masqué]')
            if '401' in message or '-20283' in message:
                message = ('Apple refuse ces identifiants. Utilisez le mot de passe habituel du compte Apple, '
                           'pas un mot de passe d’application. Vérifiez aussi l’adresse du compte.')
            raise RuntimeError(message) from None
        self.challenge = result or {}
        # Empty result/State means config finished, not "the HTTP request worked".
        self.complete = not bool(self.challenge.get('State'))
        if self.challenge.get('Error') and not self.challenge.get('Option'):
            raise RuntimeError(self.challenge['Error'])
        if self.complete:
            parser = read_config(self.path)
            if not parser.get('icloud', 'trust_token', fallback=''):
                raise RuntimeError('La connexion n’a pas produit de jeton Apple. Recommencez la validation.')
        return self.challenge

    def begin(self, apple_id, password):
        self.manager.require_stopped()
        apple_id = apple_id.strip().lower()
        current = self.manager.account().strip().lower()
        if current and current != apple_id:
            raise RuntimeError('Cette installation contient le cache d’un autre compte. Le changement de compte est bloqué pour éviter de mélanger les fichiers.')
        if not apple_id or not password:
            raise RuntimeError('Renseignez le compte Apple et son mot de passe.')
        if re.fullmatch(r'[a-zA-Z]{4}(?:-[a-zA-Z]{4}){3}', password):
            raise RuntimeError('Ce format ressemble à un mot de passe d’application. iCloud Drive exige le mot de passe habituel du compte Apple.')
        self.password = password
        self.start_server()
        return self.call('config/create', {'name': 'icloud', 'type': 'iclouddrive',
            'parameters': {'apple_id': apple_id, 'password': password, 'service': 'drive'},
            'opt': {'obscure': True, 'nonInteractive': True}})

    def answer(self, value):
        if not self.challenge or not self.challenge.get('State'):
            raise RuntimeError('Aucune validation Apple en attente.')
        option = self.challenge.get('Option') or {}
        if option.get('Required') and not value:
            raise RuntimeError('Une réponse est nécessaire pour continuer.')
        return self.call('config/update', {'name': 'icloud', 'parameters': {},
            'opt': {'nonInteractive': True, 'continue': True,
                    'state': self.challenge['State'], 'result': value}})

    def commit(self):
        if not self.complete:
            raise RuntimeError('Terminez la validation Apple avant de sauvegarder.')
        self.manager.require_stopped()
        self.stop_server()
        parser = read_config(self.path)
        if not parser.get('icloud', 'trust_token', fallback=''):
            raise RuntimeError('Jeton de confiance absent.')
        # Backup the previously working account before promotion. No cache edits.
        for name in ('rclone.conf', 'photos.conf'):
            destination = self.manager.directory / name
            if destination.exists():
                atomic_write(destination.with_suffix('.conf.previous'), destination.read_bytes())
        stream = io.StringIO()
        parser.set('icloud', 'service', 'photos')
        parser.write(stream)
        atomic_write(self.manager.directory / 'photos.conf', stream.getvalue())
        # The staged remote is Drive; keep its exact spelling for old VFS cache.
        atomic_write(self.manager.directory / 'rclone.conf', self.path.read_bytes())
        self.close()
        return 'Connexion Apple enregistrée pour Drive et Photos.'

    def stop_server(self):
        if self.process is not None:
            if self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=4)
            self.process = None

    def close(self):
        self.stop_server()
        self.password = ''
        self.work.cleanup()
