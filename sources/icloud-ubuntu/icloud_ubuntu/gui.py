"""GTK application with a single-instance AppIndicator and graphical Apple auth."""
import json
from pathlib import Path
import threading
import gi
gi.require_version('Gtk', '3.0')
from gi.repository import Gtk, Gio, GLib
try:
    gi.require_version('AyatanaAppIndicator3', '0.1')
    from gi.repository import AyatanaAppIndicator3 as Indicator
except (ValueError, ImportError):
    Indicator = None
from .core import Manager, PROFILES, ROOT
from .auth import AuthSession
from .dashboard import Dashboard
from .features import Features


def label(text, markup=False):
    widget = Gtk.Label(xalign=0)
    widget.set_line_wrap(True)
    widget.set_max_width_chars(80)
    widget.set_selectable(False)
    if markup:
        widget.set_markup(text)
    else:
        widget.set_text(text)
    return widget


def box(spacing=12):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)


class Application(Features, Dashboard, Gtk.Application):
    def __init__(self):
        super().__init__(application_id='fr.icloudubuntu.Client', flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.manager = Manager()
        self.window = None
        self.indicator = None
        self.buttons = []
        self.busy = False
        self.polling = False
        self.auth = None
        self.last_level = None

    def do_startup(self):
        Gtk.Application.do_startup(self)
        self.hold()
        self.build()
        self.build_features()
        self.build_tray()
        GLib.timeout_add_seconds(5, self.refresh)
        def installed(message):
            self.tray_check.set_active((self.manager.home / '.config/autostart/icloud-ubuntu.desktop').exists())
            self.message('')
        self.job(self.setup, installed)

    def setup(self):
        result = self.manager.install_services()
        marker = self.manager.directory / 'v2-ui-initialized'
        if not marker.exists():
            self.manager.tray_autostart(True)
            marker.touch(mode=0o600)
        return result

    def do_command_line(self, command):
        args = command.get_arguments()
        mode = args[1] if len(args) > 1 else 'gui'
        if mode != 'tray' or not self.tray_available():
            self.present()
        if mode in ('configure', 'reconnect'):
            self.tabs.set_current_page(1)
        return 0

    def present(self):
        self.window.show_all()
        self.spinner.set_visible(self.busy)
        self.window.present()

    def message(self, text):
        self.feedback.set_text(str(text or ''))
        self.feedback.set_tooltip_text(str(text or ''))

    def job(self, callback, done=None):
        if self.busy:
            return
        self.busy = True
        for switch in self.switches.values():
            switch.set_sensitive(False)
        for button in self.buttons:
            button.set_sensitive(False)
        self.spinner.show()
        self.spinner.start()
        self.message('Opération en cours…')
        def worker():
            try:
                result, error = callback(), None
            except Exception as exc:
                result, error = None, str(exc)
            GLib.idle_add(finish, result, error)
        def finish(result, error):
            self.busy = False
            for button in self.buttons:
                button.set_sensitive(True)
            self.spinner.stop()
            self.spinner.hide()
            if error:
                self.message('Erreur : ' + error)
                if self.auth is not None:
                    self.auth_error(error)
                self.present()
            elif done:
                done(result)
            else:
                self.message(result)
            self.refresh()
            return False
        threading.Thread(target=worker, daemon=True).start()

    def button(self, title, callback):
        item = Gtk.Button(label=title)
        item.connect('clicked', lambda _: callback())
        self.buttons.append(item)
        return item

    def on_auto(self, button, key):
        if getattr(self, 'updating_checks', False):
            return
        enabled = button.get_active()
        self.job(lambda: self.manager.client(key).ctl('enable' if enabled else 'disable').stdout)

    def choose_folder(self, key):
        dialog = Gtk.FileChooserDialog(title='Choisir un dossier vide', transient_for=self.window,
                                      action=Gtk.FileChooserAction.SELECT_FOLDER)
        dialog.add_buttons('Annuler', Gtk.ResponseType.CANCEL, 'Choisir', Gtk.ResponseType.OK)
        dialog.set_create_folders(True)
        if dialog.run() == Gtk.ResponseType.OK:
            self.mount_entries[key].set_text(dialog.get_filename())
        dialog.destroy()

    def save_preferences(self):
        values = {key: {'mount': self.mount_entries[key].get_text(), 'cache_gb': self.cache_spins[key].get_value_as_int()} for key in PROFILES}
        values['refresh_seconds'] = self.refresh_spin.get_value_as_int()
        tray = self.tray_check.get_active()
        def save():
            self.manager.save_settings(values)
            self.manager.tray_autostart(tray)
            return 'Préférences enregistrées.'
        self.job(save)

    def show_logs(self, text):
        self.log_view.get_buffer().set_text(text)
        self.tabs.set_current_page(3)
        self.message('Journal chargé. Les noms de fichiers peuvent y apparaître.')

    def confirm(self, text):
        dialog = Gtk.MessageDialog(transient_for=self.window, modal=True, message_type=Gtk.MessageType.QUESTION,
                                   buttons=Gtk.ButtonsType.OK_CANCEL, text=text)
        result = dialog.run() == Gtk.ResponseType.OK
        dialog.destroy()
        return result

    def recover(self):
        if self.confirm('Fermez les documents ouverts. Arrêter Drive et Photos même si les transferts sont bloqués ? Le cache sera conservé pour leur reprise.'):
            self.job(lambda: '\n'.join(self.manager.client(key).stop(recovery=True) for key in PROFILES))

    def reuse_session(self):
        self.manager.copy_photos_session()
        return 'Session Drive copiée vers Photos. Vous pouvez démarrer les deux services.'

    def begin_auth(self):
        if self.busy or self.auth is not None:
            return
        if not self.confirm('Pour renouveler la session, les deux services vont être arrêtés après vérification des transferts. Fermez les documents et les dossiers ouverts, puis continuez.'):
            return
        def stop():
            for key in PROFILES:
                self.manager.client(key).stop()
        self.job(stop, lambda _: self.show_auth())

    def show_auth(self):
        self.auth = AuthSession(self.manager)
        self.auth_dialog = Gtk.Dialog(title='Connexion Apple', transient_for=self.window, modal=True)
        self.theme(self.auth_dialog)
        self.auth_dialog.set_default_size(490, 330)
        self.auth_dialog.connect('delete-event', self.cancel_auth)
        self.auth_box = box(12)
        self.auth_box.set_border_width(24)
        self.auth_dialog.get_content_area().add(self.auth_box)
        from .dashboard import picture, caption
        self.auth_box.pack_start(picture('cloud', 60), False, False, 0)
        heading = caption('Compte Apple', 'section')
        heading.set_halign(Gtk.Align.CENTER)
        self.auth_box.pack_start(heading, False, False, 0)
        self.apple_entry = Gtk.Entry(text=self.manager.account())
        self.auth_box.pack_start(self.apple_entry, False, False, 0)
        self.auth_field_label = label('Mot de passe habituel du compte Apple')
        self.auth_box.pack_start(self.auth_field_label, False, False, 0)
        self.password_entry = Gtk.Entry(visibility=False)
        self.password_entry.set_input_purpose(Gtk.InputPurpose.PASSWORD)
        self.auth_box.pack_start(self.password_entry, False, False, 0)
        self.auth_help = label('N’utilisez pas un mot de passe d’application. Après connexion, Apple peut demander un code ou une approbation sur un appareil de confiance.')
        self.auth_box.pack_start(self.auth_help, False, False, 0)
        self.auth_action = Gtk.Button(label='Se connecter')
        self.auth_action.get_style_context().add_class('primary')
        self.auth_action.connect('clicked', lambda _: self.submit_auth())
        self.auth_box.pack_start(self.auth_action, False, False, 0)
        cancel = Gtk.Button(label='Annuler')
        cancel.connect('clicked', self.cancel_auth)
        self.auth_box.pack_start(cancel, False, False, 0)
        self.auth_dialog.show_all()
        self.auth_question = None

    def submit_auth(self):
        if self.busy:
            return
        if self.auth.complete:
            self.job(self.auth.commit, self.auth_done)
            return
        self.auth_action.set_sensitive(False)
        self.auth_help.set_text('Connexion en cours… Consultez aussi votre appareil Apple si une approbation apparaît.')
        if self.auth_question is None:
            account, password = self.apple_entry.get_text(), self.password_entry.get_text()
            self.password_entry.set_text('')
            # A failed first handshake must restart with a fresh staged process.
            if self.auth.process is not None:
                self.auth.close()
                self.auth = AuthSession(self.manager)
            callback = lambda: self.auth.begin(account, password)
        else:
            value = self.answer_widget.get_active_id() if isinstance(self.answer_widget, Gtk.ComboBoxText) else self.answer_widget.get_text()
            callback = lambda: self.auth.answer(value or '')
        self.job(callback, self.auth_result)

    def auth_result(self, question):
        if self.auth.complete:
            self.auth_action.set_label('Enregistrement…')
            self.job(self.auth.commit, self.auth_done)
            return
        option = question.get('Option') or {}
        self.auth_field_label.set_text('Code de validation Apple' if '2fa' in option.get('Name', '').lower() else 'Validation Apple')
        self.auth_question = question
        self.apple_entry.set_sensitive(False)
        self.password_entry.hide()
        if hasattr(self, 'answer_widget') and self.answer_widget.get_parent() is self.auth_box:
            self.auth_box.remove(self.answer_widget)
        examples = option.get('Examples') or []
        default = option.get('Default', '')
        default = str(default).lower() if isinstance(default, bool) else str(default or '')
        if option.get('Type') == 'bool' or (option.get('Exclusive') and examples):
            self.answer_widget = Gtk.ComboBoxText()
            choices = examples or [{'Value': 'true', 'Help': 'Oui'}, {'Value': 'false', 'Help': 'Non'}]
            for example in choices:
                self.answer_widget.append(str(example['Value']), str(example.get('Help') or example['Value']))
            self.answer_widget.set_active_id(default)
            if self.answer_widget.get_active_id() is None:
                self.answer_widget.set_active(0)
        else:
            self.answer_widget = Gtk.Entry(text=default, visibility=not option.get('IsPassword', False))
            if '2fa' in option.get('Name', '').lower():
                self.answer_widget.set_placeholder_text('Code Apple reçu — ou sms pour demander un SMS')
        self.auth_box.pack_start(self.answer_widget, False, False, 0)
        self.auth_box.reorder_child(self.answer_widget, 6)
        help_text = option.get('Help') or 'Validez la demande sur votre appareil Apple puis continuez.'
        if question.get('Error'):
            help_text = question['Error'] + '\n\n' + help_text
        self.auth_help.set_text(help_text)
        self.auth_action.set_label('Valider / continuer')
        self.auth_action.set_sensitive(True)
        self.answer_widget.show_all()
        self.answer_widget.grab_focus()

    def auth_error(self, message):
        self.auth_help.set_text(message)
        self.auth_action.set_sensitive(True)

    def auth_done(self, message):
        self.auth = None
        self.auth_dialog.destroy()
        self.update_account()
        self.reload_profile()
        self.tabs.set_current_page(0)
        self.message(message + ' Démarrez les services souhaités.')

    def cancel_auth(self, *args):
        if self.busy:
            self.auth_help.set_text('Patientez jusqu’à la fin de la requête en cours avant d’annuler.')
            return True
        if self.auth:
            self.auth.close()
            self.auth = None
            self.auth_dialog.destroy()
        self.message('Connexion annulée. La configuration précédente a été conservée.')
        return True

    def build_tray(self):
        self.tray_items = {}
        if Indicator is None:
            return
        self.indicator = Indicator.Indicator.new('icloud-ubuntu', str(ROOT / 'icons/icloud-idle.svg'), Indicator.IndicatorCategory.APPLICATION_STATUS)
        self.indicator.set_status(Indicator.IndicatorStatus.ACTIVE)
        self.indicator.set_title('iCloud Ubuntu')
        menu = Gtk.Menu()
        def item(title, callback=None):
            node = Gtk.MenuItem(label=title)
            if callback:
                node.connect('activate', lambda _: callback())
            else:
                node.set_sensitive(False)
            menu.append(node)
            return node
        panel_item = item('Afficher le panneau iCloud', self.show_panel)
        item('Ouvrir iCloud Ubuntu', self.present)
        menu.append(Gtk.SeparatorMenuItem())
        for key in PROFILES:
            self.tray_items[key] = item(PROFILES[key][0] + ' : vérification…')
            item('Ouvrir ' + PROFILES[key][0], lambda k=key: self.job(lambda: self.manager.client(k).open_folder()))
        menu.append(Gtk.SeparatorMenuItem())
        item('Démarrer Drive et Photos', lambda: self.job(lambda: '\n'.join(self.manager.client(k).start() for k in PROFILES)))
        item('Arrêter les services', lambda: self.job(lambda: '\n'.join(self.manager.client(k).stop() for k in PROFILES)))
        item('Compte et connexion…', self.open_account)
        item('Quitter l’indicateur (services conservés)', self.quit_ui)
        menu.show_all()
        self.indicator.set_menu(menu)
        if hasattr(self.indicator,"set_secondary_activate_target"):
            self.indicator.set_secondary_activate_target(panel_item)

    def open_account(self):
        self.present()
        self.tabs.set_current_page(1)

    def tray_available(self):
        if self.indicator is None:
            return False
        try:
            proxy = Gio.DBusProxy.new_for_bus_sync(Gio.BusType.SESSION, Gio.DBusProxyFlags.DO_NOT_AUTO_START,
                None, 'org.kde.StatusNotifierWatcher', '/StatusNotifierWatcher', 'org.kde.StatusNotifierWatcher', None)
            value = proxy.get_cached_property('IsStatusNotifierHostRegistered')
            return bool(value and value.unpack())
        except Exception:
            return False

    def on_close(self, *args):
        if self.busy or self.auth is not None:
            self.message('Terminez ou annulez l’opération en cours avant de fermer.')
        elif self.tray_available():
            self.window.hide()
        else:
            self.message('La zone de notification n’est pas disponible. Activez « Ubuntu AppIndicators » dans Extensions. La fenêtre reste ouverte pour garder accès aux contrôles.')
        return True

    def quit_ui(self):
        if self.busy or self.auth is not None:
            self.present()
            self.message('Terminez ou annulez la configuration avant de quitter.')
            return
        self.quit()

    def refresh(self):
        if self.polling:
            self.refresh_pending = True
            return True
        self.polling = True
        def worker():
            values = {}
            for key in PROFILES:
                try:
                    values[key] = self.manager.client(key).snapshot()
                except Exception as exc:
                    values[key] = dict(level='error', text=str(exc), detail='', cache_gb=0, enabled=False)
            GLib.idle_add(render, values)
        def render(values):
            self.updating_checks = True
            self.render_dashboard(values)
            self.render_activity(values)
            for key, result in values.items():
                if key in self.tray_items:
                    self.tray_items[key].set_label(PROFILES[key][0] + ' : ' + result['text'])
            self.updating_checks = False
            self.polling = False
            if getattr(self, 'refresh_pending', False):
                self.refresh_pending = False
                self.refresh()
            levels = [value['level'] for value in values.values()]
            level = next((name for name in ('error', 'busy', 'ok', 'idle') if name in levels), 'idle')
            if self.indicator:
                self.indicator.set_icon_full(str(ROOT / f'icons/icloud-{level}.svg'), 'iCloud Ubuntu : ' + level)
            if level == 'error' and self.last_level not in (None, 'error'):
                note = Gio.Notification.new('iCloud Ubuntu — intervention nécessaire')
                note.set_body('Un service signale une erreur. Ouvrez iCloud Ubuntu pour consulter le diagnostic.')
                self.send_notification('service-error', note)
            self.last_level = level
            return False
        threading.Thread(target=worker, daemon=True).start()
        return True


def launch(mode='gui'):
    return Application().run(['icloud-ubuntu', mode])
