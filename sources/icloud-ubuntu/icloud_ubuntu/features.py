"""Account, storage, transfer list and compact indicator window."""
import threading
import subprocess
import hashlib
from gi.repository import Gtk, GdkPixbuf, GLib
from .cloud import profile,amount
from .dashboard import add,caption,group,line,column,styled,picture,CacheBar
from .core import PROFILES
from .offline import root

COLORS = ['#178bff','#ff9e2c','#ac70f7','#21bd84','#ff6376','#8695aa']


def image_bytes(data):
    loader = GdkPixbuf.PixbufLoader()
    loader.set_size(72,72)
    loader.write(data)
    loader.close()
    return loader.get_pixbuf()


def meter(widget, parts, total, dark):
    w = max(1,widget.get_allocated_width())
    track = '#48484e' if dark else '#e3e5ed'
    rects = ''
    x = 0
    for (_,value),color in zip(parts,COLORS):
        width = value*w/max(1,total)
        rects += f'<rect x="{x}" width="{width}" height="11" fill="{color}"/>'
        x += width
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="11"><clipPath id="clip"><rect width="{w}" height="11" rx="5.5"/></clipPath><g clip-path="url(#clip)"><rect width="{w}" height="11" fill="{track}"/>{rects}</g></svg>'
    loader = GdkPixbuf.PixbufLoader.new_with_type('svg')
    loader.write(svg.encode())
    loader.close()
    widget.set_from_pixbuf(loader.get_pixbuf())


class Features:
    def build_features(self):
        home, account, prefs = self.pages[:3]
        self.profile_data = {}
        self.loading_profile = False
        self.avatar = add(account,picture('cloud',72))
        account.reorder_child(self.avatar,0)
        account.get_children()[1].destroy()
        self.plan = add(account,caption('', 'muted'))
        self.plan.set_halign(Gtk.Align.CENTER)
        account.reorder_child(self.plan,2)
        choose = add(account,styled(self.button('Choisir une photo locale…',self.choose_avatar),'plain','link'))
        account.reorder_child(choose,3)
        self.cloud_card = add(home,styled(column(0),'card'))
        home.reorder_child(self.cloud_card,3)
        row = line(self.cloud_card,7)
        self.cloud_title = add(row,caption('Stockage iCloud','section'),True)
        self.quota_label = add(row,caption('Vérification…','muted'))
        self.reload_btn = add(row,styled(self.button('↻',self.reload_profile),'plain','link'))
        self.reload_btn.set_tooltip_text('Actualiser le profil et le stockage')
        self.cloud_bar = add(self.cloud_card,CacheBar(height_request=11))
        self.cloud_bar.connect('size-allocate',lambda *_:self.paint_quota())
        self.cloud_legend = add(self.cloud_card,caption('','muted'))
        self.cloud_legend.set_margin_top(7)
        self.cloud_legend.set_margin_bottom(8)
        self.activity_page = column(10)
        self.activity_page.set_border_width(24)
        self.titles.append('Activité')
        sc = Gtk.ScrolledWindow()
        sc.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC)
        sc.add(self.activity_page)
        self.tabs.append_page(sc,None)
        self.activity_link = add(home.get_children()[-1],styled(self.button('Activité',lambda:self.tabs.set_current_page(6)),'plain','link'),True)
        self.activity = {}
        for key in PROFILES:
            self.activity[key] = group(self.activity_page,PROFILES[key][0])
        add(self.activity_page,caption('Les transferts sont actualisés toutes les cinq secondes. Les fichiers lus directement depuis le cache peuvent ne pas apparaître.', 'muted'))
        add(self.activity_page,caption('Fichiers hors ligne','section'))
        row = line(self.activity_page,2)
        for title,mode in [('Conserver téléchargé…','keep'),('Libérer de l’espace…','release')]:
            add(row,self.button(title,lambda m=mode:self.pick_source(m)),True)
        add(self.activity_page, self.button('Ouvrir les fichiers hors ligne',self.open_offline))
        add(self.activity_page,caption('Sélectionnez le fichier source dans Drive ou Photos. La copie est en lecture seule. Pour l’actualiser, sélectionnez de nouveau « Conserver téléchargé ».', 'muted'))
        self.compact = Gtk.ApplicationWindow(application=self,title='iCloud',resizable=False)
        self.theme(self.compact)
        self.compact.set_default_size(380,-1)
        self.compact.set_position(Gtk.WindowPosition.MOUSE)
        self.compact.connect('delete-event',lambda w,*_: (w.hide(),True)[1])
        panel = column(10)
        panel.set_border_width(18)
        self.compact.add(panel)
        row = line(panel,2)
        add(row,picture('cloud',50))
        self.small_account = add(row,caption('iCloud','section'),True)
        self.small_quota = add(panel,caption('','muted'))
        self.quick = {}
        for k in PROFILES:
            row = line(styled(add(panel,column(0)),'card'),8)
            add(row,picture(k,36))
            text = add(row,column(3),True)
            add(text,caption(PROFILES[k][0],'section'))
            self.quick[k] = add(text,caption('Vérification…','muted'))
            add(row,self.button('Ouvrir',lambda key=k:self.service(key,'open_folder')))
        self.short_activity = add(panel,caption('','muted'))
        row = line(panel,1)
        for index, title in [(6,'Activité'),(0,'Ouvrir iCloud')]:
            add(row,styled(self.button(title,lambda i=index:self.from_panel(i)),'primary' if index==0 else 'plain'),True)
        self.render_profile({})
        self.reload_profile()
        GLib.timeout_add_seconds(900,self.periodic_profile)

    def periodic_profile(self):
        self.reload_profile()
        return True

    def from_panel(self,index):
        self.compact.hide()
        self.present()
        self.tabs.set_current_page(index)

    def show_panel(self):
        self.compact.show_all()
        self.compact.present()
        self.refresh()

    def pick_source(self,mode):
        from .core import ROOT
        dlg = Gtk.FileChooserDialog(title='Choisir le fichier dans iCloud',transient_for=self.window,action=Gtk.FileChooserAction.OPEN)
        dlg.add_buttons('Annuler',Gtk.ResponseType.CANCEL,'Sélectionner',Gtk.ResponseType.OK)
        for key in PROFILES:
            if self.running[key]:
                dlg.add_shortcut_folder(str(self.manager.client(key).mount))
        result = dlg.run()
        path = dlg.get_filename()
        dlg.destroy()
        if result==Gtk.ResponseType.OK and path:
            subprocess.Popen([str(ROOT/'icloud-ubuntu'),mode,'--',path])

    def open_offline(self):
        def open_folder():
            path = root(self.manager.home)
            path.mkdir(parents=True,exist_ok=True,mode=0o700)
            subprocess.Popen(['xdg-open',str(path)])
            return 'Dossier des copies hors ligne ouvert.'
        self.job(open_folder)

    def avatar_path(self):
        return self.manager.directory/('avatar-'+hashlib.sha256(self.manager.account().encode()).hexdigest()+'.png')

    def choose_avatar(self):
        dlg = Gtk.FileChooserDialog(title='Photo de profil locale',transient_for=self.window,action=Gtk.FileChooserAction.OPEN)
        dlg.add_buttons('Annuler',Gtk.ResponseType.CANCEL,'Utiliser la photo Apple',1,'Choisir',Gtk.ResponseType.OK)
        filt = Gtk.FileFilter()
        filt.add_pixbuf_formats()
        dlg.add_filter(filt)
        response = dlg.run()
        path = dlg.get_filename()
        dlg.destroy()
        try:
            if response==1:
                self.avatar_path().unlink(missing_ok=True)
            elif response==Gtk.ResponseType.OK and path:
                pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(path,120,120,True)
                pix.savev(str(self.avatar_path()),'png',[],[])
            self.render_profile(self.profile_data)
        except Exception:
            self.message('Impossible de charger cette photo.')

    def reload_profile(self):
        if self.loading_profile:
            return
        account = self.manager.account()
        if not account:
            self.render_profile({})
            return
        self.loading_profile = True
        self.quota_label.set_text('Actualisation…')
        def run():
            try:
                data = profile(self.manager)
            except Exception:
                data = {}
            GLib.idle_add(done,data)
        def done(data):
            self.loading_profile = False
            if account==self.manager.account():
                self.render_profile(data)
            else:
                self.reload_profile()
            return False
        threading.Thread(target=run,daemon=True).start()

    def paint_quota(self):
        data = self.profile_data
        signature = (self.cloud_bar.get_allocated_width(),data.get('parts'),data.get('total'))
        if getattr(self,'last_signature',None)!=signature:
            self.last_signature = signature
            meter(self.cloud_bar,data.get('parts',[]),data.get('total',1),self.dark)

    def render_profile(self,data):
        self.profile_data = data
        email = self.manager.account()
        name = data.get('name') or email or 'Compte Apple'
        self.account_link.set_label((name if email else 'Connecter mon compte Apple')+'  ›')
        self.account_label.set_text(name)
        self.small_account.set_text(name)
        plan = data.get('plan','')
        if 'total' in data:
            plan += ' · '+amount(data['total'])
        self.plan.set_text('  ·  '.join(filter(None,[email if email!=name else '',plan])))
        self.avatar.set_from_pixbuf(picture('cloud',72).get_pixbuf())
        try:
            if self.avatar_path().exists():
                self.avatar.set_from_pixbuf(image_bytes(self.avatar_path().read_bytes()))
            elif data.get('photo'):
                self.avatar.set_from_pixbuf(image_bytes(data['photo']))
        except Exception:
            pass
        self.cloud_title.set_text('Stockage '+data.get('plan','iCloud'))
        usage = 'Indisponible' if email else 'Connexion requise'
        if 'total' in data:
            usage = amount(data['used'])+' sur '+amount(data['total'])
        self.quota_label.set_text(usage)
        self.small_quota.set_text('Stockage iCloud · '+usage)
        self.paint_quota()
        legend = '   '.join(f'<span foreground="{color}">●</span> {GLib.markup_escape_text(key)} {amount(value)}' for (key,value),color in zip(data.get('parts',[]),COLORS))
        self.cloud_legend.set_markup(legend or ('Aucun espace utilisé' if 'total' in data else 'Actualisez après connexion pour afficher la répartition.'))

    def render_activity(self,values):
        count = 0
        pending = 0
        for key,value in values.items():
            self.quick[key].set_text(self.states[key].get_text())
            container = self.activity[key]
            for widget in container.get_children():
                widget.destroy()
            transfers = value.get('transfers',[])
            count += len(transfers)
            pending += value.get('queued',0)
            add(line(container,8),caption(value.get('detail') or value['text'],'muted'),True)
            for t in transfers:
                add(container,Gtk.Separator())
                row = add(container,column(5))
                row.set_margin_top(8)
                row.set_margin_bottom(12)
                add(row,caption(t['name'],'section'))
                bar = add(row,Gtk.ProgressBar())
                total,done = t['size'],t['bytes']
                status = amount(done)
                if total>0:
                    bar.set_fraction(min(1,done/total))
                    status += ' sur '+amount(total)+f' · {min(100,done*100/total):.0f} %'
                else:
                    bar.pulse()
                add(row,caption(status+' · '+amount(t['speed'])+'/s','muted'))
            container.show_all()
        self.activity_link.set_label('Activité'+(f' ({count+pending})' if count+pending else ''))
        self.short_activity.set_text(f'{count} en cours · {pending} en attente' if count+pending else 'Aucun transfert signalé')
