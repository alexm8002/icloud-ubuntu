"""Explicit, read-only snapshots outside both the FUSE mount and rclone cache."""
import fcntl
import hashlib
import os
from pathlib import Path
import stat
import tempfile
import json
from .core import PROFILES, atomic_write


def root(home):
    return home/'.local/share/icloud-ubuntu-offline'


def locate(home, settings, path):
    path = Path(path)
    if not path.is_absolute() or '..' in path.parts:
        return
    for key in PROFILES:
        rel = path.relative_to(settings[key]['mount']) if path.is_relative_to(settings[key]['mount']) else None
        if rel and rel.parts:
            return key,rel,root(home)/key/rel


def digest(stream, output=None):
    h = hashlib.sha256()
    while True:
        block = stream.read(1024*1024)
        if not block:
            break
        h.update(block)
        if output:
            output.write(block)
    return h.hexdigest()


def action(manager, mode, path):
    src = Path(path)
    found = locate(manager.home,manager.settings(),src)
    if not found:
        raise RuntimeError('Sélectionnez un fichier iCloud.')
    key, rel, dst = found
    client = manager.client(key)
    if not os.path.ismount(client.mount) or src.resolve(strict=True)!=src or dst.resolve()!=dst:
        raise RuntimeError('Montage indisponible ou lien symbolique.')
    if not stat.S_ISREG(src.lstat().st_mode):
        raise RuntimeError('Sélectionnez un fichier ordinaire.')
    store = root(manager.home)
    store.mkdir(mode=0o700,parents=True,exist_ok=True)
    if store.resolve()!=store or any(store.is_relative_to(manager.client(k).mount) or manager.client(k).mount.is_relative_to(store) for k in PROFILES):
        raise RuntimeError('Emplacement hors ligne invalide.')
    store.chmod(0o700)
    meta = manager.directory/'offline'
    meta.mkdir(mode=0o700,exist_ok=True)
    marker = meta/hashlib.sha256(os.fsencode(dst)).hexdigest()
    with (meta/'lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        client.check_offline_idle()
        exists = dst.exists()
        if exists:
            if not dst.is_file() or not marker.exists():
                raise RuntimeError('Copie non reconnue. Aucun fichier modifié.')
            old = json.loads(marker.read_text())
            before = dst.stat()
            with dst.open('rb') as stream:
                if digest(stream)!=old['hash'] or old['account']!=manager.account():
                    raise RuntimeError('La copie locale a changé. Elle est conservée.')
            if (before.st_size,before.st_mtime_ns,before.st_ino) != signature(dst):
                raise RuntimeError('La copie est en cours de modification.')
        if mode=='release':
            if not exists:
                raise RuntimeError('Aucune copie hors ligne.')
            client.check_offline_idle()
            if signature(src)[:2] != tuple(old['source']):
                raise RuntimeError('La version distante a changé. Vérifiez la copie avant de la retirer.')
            if dst.resolve()!=dst or signature(dst)!=(before.st_size,before.st_mtime_ns,before.st_ino):
                raise RuntimeError('Copie modifiée.')
            dst.unlink()
            marker.unlink()
            return 'Copie hors ligne retirée. Le cache temporaire reste géré automatiquement.'
        if mode!='keep':
            raise ValueError('Action indisponible.')
        dst.parent.mkdir(parents=True,exist_ok=True)
        initial = signature(src)
        with tempfile.NamedTemporaryFile(dir=dst.parent,delete=False) as tmp:
            temp = Path(tmp.name)
        try:
            with src.open('rb') as stream, temp.open('wb') as output:
                checksum = digest(stream,output)
                output.flush()
                os.fsync(output.fileno())
            if signature(src)!=initial or temp.stat().st_size!=initial[0]:
                raise RuntimeError('Le fichier a changé pendant la copie.')
            client.check_offline_idle()
            temp.chmod(0o400)
            if exists:
                if dst.resolve()!=dst or signature(dst)!=(before.st_size,before.st_mtime_ns,before.st_ino):
                    raise RuntimeError('Copie modifiée.')
                os.replace(temp,dst)
            else:
                os.link(temp,dst)
            atomic_write(marker,json.dumps(dict(hash=checksum,source=initial[:2],account=manager.account())))
            return 'Copie disponible dans Fichiers hors ligne.'
        finally:
            temp.unlink(missing_ok=True)


def signature(path):
    s = path.stat()
    return s.st_size,s.st_mtime_ns,s.st_ino


def dialog(manager, mode, path):
    import gi
    gi.require_version('Gtk','3.0')
    from gi.repository import Gtk, GLib
    import threading
    if mode=='release':
        ask = Gtk.MessageDialog(message_type=Gtk.MessageType.QUESTION,buttons=Gtk.ButtonsType.OK_CANCEL,
            text='Retirer uniquement la copie hors ligne de « '+Path(path).name+' » ?')
        ask.format_secondary_text('Le fichier iCloud est conservé. Le cache temporaire est géré séparément.')
        yes = ask.run()==Gtk.ResponseType.OK
        ask.destroy()
        if not yes:
            return
    win = Gtk.Window(title='iCloud Ubuntu')
    win.set_border_width(22)
    win._guard = win.connect('delete-event',lambda *_: True)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=12)
    win.add(box)
    label = Gtk.Label(label='Vérification de la copie…' if mode=='release' else 'Téléchargement de '+Path(path).name+'…',wrap=True,max_width_chars=45)
    box.add(label)
    spin = Gtk.Spinner()
    box.add(spin)
    spin.start()
    win.show_all()
    def finish(message):
        spin.destroy()
        label.set_text(message)
        btn = Gtk.Button(label='Fermer')
        btn.connect('clicked',lambda *_:Gtk.main_quit())
        box.add(btn)
        btn.show()
        win.connect('destroy',lambda *_:Gtk.main_quit())
        win.disconnect(guard)
        return False
    def work():
        try:
            message = action(manager,mode,path)
        except Exception as exc:
            message = str(exc)
        GLib.idle_add(finish,message)
    guard = win._guard
    threading.Thread(target=work,daemon=True).start()
    Gtk.main()
