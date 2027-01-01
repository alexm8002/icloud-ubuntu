"""Native GTK settings pages for iCloud Ubuntu."""
import subprocess
from gi.repository import Gtk, Gdk, GdkPixbuf, Pango
from .core import PROFILES, ROOT


def styled(widget, *classes):
    for name in classes:
        widget.get_style_context().add_class(name)
    return widget


def caption(text, *classes):
    item = styled(Gtk.Label(label=text, xalign=0), *classes)
    item.set_line_wrap(True)
    item.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    item.set_max_width_chars(60)
    return item


def add(parent, child, grow=False):
    parent.pack_start(child, grow, grow, 0)
    return child


def column(space=8):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=space)


def picture(name, size):
    image = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(ROOT/'icons'/(name+'.svg')), size, size, True)
    return Gtk.Image.new_from_pixbuf(image)


def line(parent, margin=10):
    row = add(parent, Gtk.Box(spacing=12, margin_top=margin, margin_bottom=margin))
    return row


def group(page, title):
    add(page, caption(title, 'section'))
    return add(page, styled(column(0), 'card'))


class CacheBar(Gtk.Image):
    def do_get_preferred_width(self):
        return 1, 1


class Dashboard:
    def theme(self, window):
        styled(window, 'cloud')
        if self.dark:
            styled(window, 'dark')

    def build(self):
        self.window = Gtk.ApplicationWindow(application=self, title='iCloud Ubuntu')
        self.window.set_default_size(690, 758)
        self.window.connect('delete-event', self.on_close)
        color = self.window.get_style_context().get_color(Gtk.StateFlags.NORMAL)
        self.dark = color.red + color.green + color.blue > 1.6
        provider = Gtk.CssProvider()
        provider.load_from_path(str(ROOT/'icloud_ubuntu/style.css'))
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider, 600)
        self.theme(self.window)
        header = Gtk.HeaderBar(show_close_button=True, title='iCloud Ubuntu')
        self.window.set_titlebar(header)
        self.back = styled(Gtk.Button.new_from_icon_name('go-previous-symbolic', 1), 'plain')
        self.back.set_tooltip_text('Retour à iCloud')
        self.back.connect('clicked', lambda _: self.tabs.set_current_page(0))
        header.pack_start(self.back)
        self.spinner = Gtk.Spinner()
        header.pack_end(self.spinner)
        menu = Gtk.MenuButton()
        menu.add(Gtk.Image.new_from_icon_name('open-menu-symbolic', 1))
        header.pack_end(styled(menu, 'plain'))
        pop = Gtk.Popover.new(menu)
        actions = column(3)
        actions.set_border_width(6)
        pop.add(actions)
        for title, callback in [('Compte Apple', self.open_account), ('Réglages', lambda: self.tabs.set_current_page(2)),
                                ('Diagnostic', lambda: self.tabs.set_current_page(3)), ('Quitter l’interface', self.quit_ui)]:
            btn = add(actions, styled(Gtk.Button(label=title), 'plain'))
            btn.connect('clicked', lambda _, fn=callback: (pop.popdown(), fn()))
        actions.show_all()
        menu.set_popover(pop)
        menu.set_tooltip_text('Options iCloud')
        outer = column(0)
        self.window.add(outer)
        self.tabs = add(outer, Gtk.Notebook(show_tabs=False, show_border=False), True)
        self.pages = []
        self.titles = ['iCloud Ubuntu', 'Compte Apple', 'Réglages', 'Diagnostic', 'iCloud Drive', 'Photos iCloud']
        for title in self.titles:
            scroll = Gtk.ScrolledWindow()
            scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            page = column(10)
            page.set_margin_start(32)
            page.set_margin_end(32)
            page.set_margin_top(10)
            page.set_margin_bottom(14)
            scroll.add(page)
            self.tabs.append_page(scroll, None)
            self.pages.append(page)
        def change(_, page, index):
            header.set_title(self.titles[index])
            self.back.set_visible(index != 0)
        self.tabs.connect('switch-page', change)
        self.back.set_no_show_all(True)
        self.back.hide()
        home, account, prefs, diag, drive, photos = self.pages
        add(home, picture('cloud', 88))
        add(home, caption('iCloud', 'hero')).set_halign(Gtk.Align.CENTER)
        self.account_link = add(home, styled(self.button('', self.open_account), 'plain', 'link'))
        self.account_link.set_halign(Gtk.Align.CENTER)
        self.account_label = caption('', 'section')
        self.update_account()
        services = group(home, 'Synchronisation sur cet ordinateur')
        self.status_labels, self.switches, self.states, self.details, self.auto_checks = {}, {}, {}, {}, {}
        self.open_buttons = {}
        self.updating_checks = False
        for index, key in enumerate(PROFILES):
            name = self.titles[4+index]
            if index:
                add(services, Gtk.Separator())
            row = line(services, 9)
            add(row, picture(key, 46))
            text = column(3)
            add(text, caption(name, 'section'))
            self.states[key] = add(text, caption('Vérification…', 'muted'))
            nav = add(row, styled(Gtk.Button(), 'plain'), True)
            nav.add(text)
            nav.connect('clicked', lambda _, i=index: self.tabs.set_current_page(4+i))
            nav.set_tooltip_text('Détails de ' + name)
            switch = add(row, Gtk.Switch(valign=Gtk.Align.CENTER, sensitive=False))
            switch.get_accessible().set_name('Activer ' + name)
            switch.connect('notify::active', self.toggle_service, key)
            self.switches[key] = switch
            arrow = add(row, styled(Gtk.Button.new_from_icon_name('go-next-symbolic', 1), 'plain'))
            arrow.connect('clicked', lambda _, i=index: self.tabs.set_current_page(4+i))
            arrow.set_tooltip_text('Options de ' + name)
            detail = self.pages[4+index]
            add(detail, picture(key, 74))
            add(detail, caption(name, 'hero')).set_halign(Gtk.Align.CENTER)
            add(detail, caption('Les modifications et suppressions sont répercutées sur iCloud.' if key=='drive'
                                else 'Dans All Photos, supprimer une photo la retire de tous vos appareils. Dans un album personnel, elle reste dans la photothèque.', 'muted'))
            card = group(detail, 'État du service')
            self.status_labels[key] = add(line(card), caption('Vérification…'), True)
            add(card, Gtk.Separator())
            row = line(card)
            self.open_buttons[key] = add(row, styled(self.button('Ouvrir le dossier', lambda k=key: self.service(k,'open_folder')), 'primary'), True)
            add(row, self.button('Actualiser', lambda k=key: self.service(k,'refresh')), True)
            if key == 'photos':
                add(row, self.button('Redémarrer', lambda: self.service('photos','restart')), True)
            self.details[key] = add(row, self.button('Démarrer', lambda k=key: self.service(k,'stop' if self.running[k] else 'start')), True)
            if key == 'photos':
                add(line(card),self.button('Ouvrir la photothèque',lambda: subprocess.Popen([str(ROOT / 'icloud-ubuntu'),'library'])),True)
            auto = add(line(card), Gtk.CheckButton(label='Démarrer à l’ouverture de ma session Ubuntu'))
            self.auto_checks[key] = auto
            self.buttons.append(auto)
            auto.connect('toggled', self.on_auto, key)
            add(detail, styled(self.button('Dossier et cache local…', lambda: self.tabs.set_current_page(2)), 'plain','link'))
            add(detail, styled(self.button('Afficher le journal', lambda k=key: self.job(lambda: self.manager.client(k).logs(), self.show_logs)), 'plain','link'))
        self.running = dict.fromkeys(PROFILES, False)
        self.storage = group(home, 'Cache local')
        row = line(self.storage, 8)
        self.summary = add(row, caption('Mesure du cache…'), True)
        add(row, styled(self.button('Gérer…', lambda: self.tabs.set_current_page(2)), 'plain','link'))
        self.bar = add(self.storage, CacheBar(height_request=11))
        self.bar.set_size_request(1,11)
        self.parts = (0,0)
        self.bar.connect('size-allocate', lambda *_: self.draw_cache())
        row = line(self.storage, 12)
        self.legend = {}
        for key in PROFILES:
            add(row, caption('●', key))
            self.legend[key] = add(row, caption('', 'muted'), True)
        row = line(home, 2)
        for i,title in [(2,'Réglages'),(3,'Diagnostic')]:
            add(row, styled(self.button(title, lambda n=i: self.tabs.set_current_page(n)), 'plain','link'),True)
        self.feedback = add(outer, caption('', 'muted'))
        self.feedback.set_margin_start(32)
        self.feedback.set_margin_end(32)
        self.feedback.set_margin_bottom(12)
        self.feedback.set_lines(3)
        self.feedback.set_ellipsize(Pango.EllipsizeMode.END)
        add(account, picture('cloud', 86))
        add(account,self.account_label).set_halign(Gtk.Align.CENTER)
        card = group(account, 'Connexion')
        add(line(card), caption('Utilisez votre mot de passe Apple habituel et la validation à deux facteurs. Les mots de passe d’application ne sont pas acceptés.', 'muted'),True)
        add(line(card), styled(self.button('Se connecter ou renouveler la session', self.begin_auth),'primary'),True)
        add(line(card), self.button('Utiliser la session Drive pour Photos', lambda: self.job(self.reuse_session)),True)
        add(account,caption('Les deux services doivent être arrêtés pour remplacer la session. Une annulation conserve la configuration précédente.', 'muted'))
        add(account,caption('Le mot de passe est obscurci par rclone dans votre dossier privé. Il n’est pas protégé par un trousseau. Un cache existant empêche de changer de compte.', 'muted'))
        settings = self.manager.settings()
        self.mount_entries, self.cache_spins = {}, {}
        for key in PROFILES:
            card = group(prefs, PROFILES[key][0])
            row = line(card)
            self.mount_entries[key] = add(row, Gtk.Entry(text=settings[key]['mount']), True)
            if key == 'photos':
                self.mount_entries[key].set_editable(False)
            else:
                add(row, self.button('Choisir…',lambda k=key:self.choose_folder(k)))
            row = line(card)
            add(row,caption('Cache cible (Gio)'),True)
            spin = add(row,Gtk.SpinButton.new_with_range(1,1000,1))
            spin.set_value(settings[key]['cache_gb'])
            self.cache_spins[key] = spin
        card = group(prefs,'Général')
        row = line(card)
        add(row,caption('Durée du cache des listes de dossiers (s)'),True)
        self.refresh_spin = add(row,Gtk.SpinButton.new_with_range(30,3600,30))
        self.refresh_spin.set_value(settings['refresh_seconds'])
        self.tray_check = add(line(card),Gtk.CheckButton(label='Afficher l’indicateur à l’ouverture de session'))
        add(prefs,caption('Arrêtez les deux services avant d’enregistrer. Choisissez des dossiers vides. Les fichiers ouverts ou en attente d’envoi peuvent dépasser la taille cible.', 'muted'))
        add(prefs,styled(self.button('Enregistrer les réglages',self.save_preferences),'primary'))
        row = line(diag)
        for key in PROFILES:
            add(row,self.button('Journal '+PROFILES[key][0],lambda k=key:self.job(lambda:self.manager.client(k).logs(),self.show_logs)),True)
        self.log_view = Gtk.TextView(editable=False,monospace=True,wrap_mode=Gtk.WrapMode.WORD_CHAR)
        log = add(diag,Gtk.ScrolledWindow(min_content_height=300),True)
        log.add(self.log_view)
        add(diag,caption('Si la session a expiré et que l’arrêt normal échoue, la récupération conserve les fichiers en attente dans le cache.', 'muted'))
        add(diag,self.button('Arrêt de récupération…',self.recover))
        add(diag,caption('iCloud Ubuntu 0.5.0 bêta 10 · Client non officiel', 'muted'))

    def update_account(self):
        account = self.manager.account()
        self.account_link.set_label((account or 'Connecter mon compte Apple') + '  ›')
        self.account_label.set_text(account or 'Compte Apple')

    def service(self, key, action):
        if action in ('start','restart') and not self.manager.account():
            self.open_account()
            return
        self.job(lambda: getattr(self.manager.client(key),action)())

    def toggle_service(self, widget, prop, key):
        if self.updating_checks:
            return
        desired = widget.get_active()
        self.updating_checks = True
        widget.set_active(self.running[key])
        self.updating_checks = False
        if not self.busy and desired != self.running[key]:
            self.service(key,'start' if desired else 'stop')

    def draw_cache(self):
        width = max(1, self.bar.get_allocated_width())
        key = (width, self.parts, self.dark)
        if getattr(self, '_last_bar', None) == key:
            return
        self._last_bar = key
        track = '#48484e' if self.dark else '#e3e5ed'
        drive, photos = [n * width for n in self.parts]
        svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="11">
        <clipPath id="track"><rect width="{width}" height="11" rx="5.5"/></clipPath>
        <g clip-path="url(#track)"><rect width="{width}" height="11" fill="{track}"/>
        <rect width="{drive}" height="11" fill="#1887ff"/>
        <rect x="{drive}" width="{photos}" height="11" fill="#f99b30"/></g></svg>"""
        loader = GdkPixbuf.PixbufLoader.new_with_type('svg')
        loader.write(svg.encode())
        loader.close()
        self.bar.set_from_pixbuf(loader.get_pixbuf())

    def render_dashboard(self, values):
        sizes = []
        target = 0
        settings = self.manager.settings()
        for key, result in values.items():
            level = result['level']
            self.running[key] = result.get('running',level in ('ok','busy'))
            switch = self.switches[key]
            switch.set_active(self.running[key])
            switch.set_sensitive(not self.busy)
            self.details[key].set_label('Arrêter' if self.running[key] else 'Démarrer')
            state = self.states[key]
            for name in ('idle','error','busy','ok'):
                state.get_style_context().remove_class(name)
            styled(state,level)
            state.set_text({'ok':'Activé', 'idle':'Désactivé',
                            'busy':result['text'],'error':'Intervention nécessaire'}.get(level,''))
            state.set_tooltip_text(result['text'])
            size = result['cache_gb']
            known = result.get('measured',level in ('ok','busy'))
            sizes.append(size if known else 0)
            goal = settings[key]['cache_gb']
            target += goal
            value = f'{size:.2f} Gio'.replace('.',',') if known else 'non mesuré'
            self.legend[key].set_text(('Drive' if key=='drive' else 'Photos')+' · '+value)
            self.status_labels[key].set_text('\n'.join(filter(None,[result['text'],result['detail'],
                'Cache local · '+value,settings[key]['mount']])))
            self.auto_checks[key].set_active(result['enabled'])
        total = sum(sizes)
        self.parts = tuple(v/max(total,target,1) for v in sizes)
        self.draw_cache()
        if all(v.get('measured',v['level'] in ('ok','busy')) for v in values.values()):
            self.summary.set_text(f'{total:.2f} Gio utilisés · cible de {target} Gio'.replace('.',','))
        else:
            self.summary.set_text(f'Cible totale de {target} Gio · mesure partielle' if any(sizes) else f'Cible totale de {target} Gio')
