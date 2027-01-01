"""GTK integration smoke test. Requires a display; never contacts Apple.

ICLOUD_QA_OUTPUT optionally stores internal visual-QA screenshots.
"""
import os
from pathlib import Path
import tempfile
from unittest.mock import patch
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
from gi.repository import Gdk, GLib, Gtk
from icloud_ubuntu.core import Manager, atomic_write
from icloud_ubuntu.gui import Application


def main():
    with tempfile.TemporaryDirectory() as home:
        manager = Manager(home)
        atomic_write(manager.directory / 'rclone.conf', '[icloud]\ntype=iclouddrive\napple_id=camille@example.test\ntrust_token=fake\n')
        manager.install_services = lambda: 'Interface de test : aucun service système modifié.'
        failures = []
        def snapshot(client):
            return dict(service=client.service, level='ok' if client.service=='drive' else 'busy',
                        text='Monté — aucun envoi en attente' if client.service=='drive' else 'Transferts en cours',
                        detail='0 en attente · 0 envoi(s) · ' + ('0' if client.service=='drive' else '1') + ' transfert(s) actif(s)', cache_gb=1.25, enabled=True,
                        transfers=[] if client.service=='drive' else [dict(name='Voyage_024.mov',bytes=32000000,size=80000000,speed=2350000)])
        example = dict(name='Camille Martin',total=200000000000,used=117500000000,plan='iCloud+',
                       parts=[('Photos',72000000000),('Drive',32000000000),('Sauvegardes',13500000000)])
        with patch('icloud_ubuntu.features.profile',return_value=example), patch('icloud_ubuntu.gui.Manager', return_value=manager), patch('icloud_ubuntu.core.Client.snapshot', snapshot):
            app = Application()
            def capture(name, window):
                output = os.environ.get('ICLOUD_QA_OUTPUT')
                if output:
                    Path(output).mkdir(parents=True, exist_ok=True)
                    width, height = window.get_size()
                    pixbuf = Gdk.pixbuf_get_from_window(window.get_window(), 0, 0, width, height)
                    pixbuf.savev(str(Path(output) / name), 'png', [], [])
            def overview():
                try:
                    assert len(app.status_labels)==2
                    assert app.dark == ('dark' in os.getenv('GTK_THEME',''))
                    assert '1,25' in app.status_labels['drive'].get_text()
                    if app.indicator is not None:
                        assert app.tray_items['photos'].get_label().startswith('iCloud Photos')
                    assert app.quota_label.get_text()=='117,5 Go sur 200 Go'
                    assert app.activity_link.get_label()=='Activité (1)'
                    capture('services.png', app.window)
                    app.tabs.set_current_page(6)
                    GLib.timeout_add(300,panel)
                except Exception:
                    import traceback; failures.append(traceback.format_exc())
                    app.quit()
                return False
            def panel():
                try:
                    capture('activity.png',app.window)
                    app.show_panel()
                    GLib.timeout_add(350,actions)
                except Exception:
                    import traceback; failures.append(traceback.format_exc())
                    app.quit()
                return False
            def actions():
                try:
                    capture('panel.png',app.compact)
                    app.from_panel(0)
                    assert app.switches['drive'].get_active()
                    with patch.object(app, 'service') as invoke:
                        app.switches['drive'].set_active(False)
                        invoke.assert_called_once_with('drive', 'stop')
                        assert app.switches['drive'].get_active()
                        app.updating_checks = True
                        app.render_dashboard({k:dict(snapshot(manager.client(k)),level='error',running=True) for k in ('drive','photos')})
                        app.updating_checks = False
                        assert app.details['drive'].get_label() == 'Arrêter'
                    app.tabs.set_current_page(4)
                    GLib.timeout_add(350, details)
                except Exception:
                    import traceback; failures.append(traceback.format_exc())
                    app.quit()
                return False
            def details():
                try:
                    capture('drive.png', app.window)
                    app.show_auth()
                    app.auth_result({'State': '2fa', 'Option': {'Name': 'config_2fa',
                        'Help': 'Saisissez le code à six chiffres reçu sur votre appareil Apple, ou sms pour demander un SMS.',
                        'Required': True, 'Type': 'string'}})
                    assert isinstance(app.answer_widget, Gtk.Entry)
                    app.answer_widget.set_text('123456')
                    assert app.answer_widget.get_text() == '123456'
                    GLib.timeout_add(500, question)
                except Exception as exc:
                    import traceback; failures.append(traceback.format_exc())
                    app.quit()
                return False
            def question():
                try:
                    capture('auth.png', app.auth_dialog)
                    app.auth_result({'State': 'approval', 'Option': {'Name': 'approve', 'Type': 'bool',
                        'Help': 'Avez-vous approuvé la connexion sur votre appareil Apple ?', 'Default': True}})
                    assert app.answer_widget.get_active_id() == 'true'
                    app.cancel_auth()
                    assert app.auth is None
                    app.tabs.set_current_page(2)
                    GLib.timeout_add(500, preferences)
                except Exception as exc:
                    import traceback; failures.append(traceback.format_exc())
                    app.quit()
                return False
            def preferences():
                try:
                    capture('preferences.png', app.window)
                    # No host in this test: close must keep the controls visible.
                    with patch.object(Application, 'tray_available', return_value=False):
                        assert app.on_close() is True
                        assert app.window.get_visible()
                except Exception as exc:
                    import traceback; failures.append(traceback.format_exc())
                app.quit()
                return False
            GLib.timeout_add(1600, overview)
            GLib.timeout_add_seconds(15, lambda: (failures.append('GUI timed out'), app.quit(), False)[-1])
            app.run(['icloud-ubuntu', 'gui'])
        if failures:
            raise RuntimeError('\n'.join(failures))
        print('GTK smoke: overview, switches, 2FA, approval, cancel, preferences and close guard passed.')


if __name__ == '__main__':
    main()
