/* iCloud Ubuntu integration, 2026. LGPL-2.1-or-later.
 * Cloud records intentionally never enter LibraryPhoto or the local importer.
 */
public class Library.ICloudEntry : Sidebar.SimplePageEntry {
    public override string get_sidebar_name() { return "iCloud Photos"; }
    public override GLib.Icon? get_sidebar_icon() { return new ThemedIcon("folder-remote-symbolic"); }
    protected override Page create_page() { return new ICloudPage(); }
}

public class ICloudPage : Page {
    private Soup.Session session = new Soup.Session();
    private Subprocess? engine;
    private string endpoint = "";
    private string token = "";
    private Cancellable lifetime = new Cancellable();
    private Cancellable images = new Cancellable();
    private Gtk.ComboBoxText albums = new Gtk.ComboBoxText();
    private Gtk.FlowBox grid = new Gtk.FlowBox();
    private Gtk.Label status = new Gtk.Label("Connexion au catalogue iCloud…");
    private Gtk.Label counter = new Gtk.Label("");
    private Gtk.Button refresh = new Gtk.Button.with_label("Actualiser");
    private Gtk.Button previous = new Gtk.Button.with_label("Précédent");
    private Gtk.Button next = new Gtk.Button.with_label("Suivant");
    private Gtk.SearchEntry search = new Gtk.SearchEntry();
    private Gee.ArrayList<Json.Object> album_records = new Gee.ArrayList<Json.Object>();
    private Gee.ArrayList<Json.Object> photos = new Gee.ArrayList<Json.Object>();
    private Gee.ArrayList<Json.Object> filtered = new Gee.ArrayList<Json.Object>();
    private bool started = false;
    private bool changing = false;
    private bool busy = false;
    private string library = "";
    private string album = "";
    private int offset = 0;
    private uint generation = 0;
    private const int PAGE_SIZE = 48;

    public ICloudPage() {
        base("iCloud Photos");
        session.timeout = 600;
        session.proxy_resolver = new SimpleProxyResolver(null, null);
        var layout = new Gtk.Box(Gtk.Orientation.VERTICAL, 10);
        layout.margin = 14;
        var controls = new Gtk.Box(Gtk.Orientation.HORIZONTAL, 8);
        albums.hexpand = true;
        controls.pack_start(albums, true, true, 0);
        controls.pack_start(refresh, false, false, 0);
        var account = new Gtk.Button.with_label("Compte iCloud");
        account.clicked.connect(() => {
            try {
                var launcher = new SubprocessLauncher(SubprocessFlags.NONE);
                foreach (string key in new string[]{"XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "GSETTINGS_SCHEMA_DIR"}) {
                    string? saved = Environment.get_variable("ICLOUD_PHOTOS_ORIGINAL_" + key);
                    if (saved != null && saved != "") launcher.setenv(key, saved, true);
                    else launcher.unsetenv(key);
                }
                launcher.spawnv({"/usr/bin/icloud-ubuntu", "gui"});
            }
            catch (Error e) { status.label = "Installez iCloud Ubuntu pour configurer le compte."; }
        });
        controls.pack_start(account, false, false, 0);
        var settings = new Gtk.Button.with_label("Cache…");
        settings.clicked.connect(() => cache_dialog.begin());
        controls.pack_start(settings, false, false, 0);
        layout.pack_start(controls, false, false, 0);
        search.placeholder_text = "Rechercher un nom de fichier dans cet album";
        layout.pack_start(search, false, false, 0);
        status.xalign = 0;
        status.wrap = true;
        layout.pack_start(status, false, false, 0);
        grid.selection_mode = Gtk.SelectionMode.NONE;
        grid.homogeneous = true;
        grid.max_children_per_line = 8;
        grid.min_children_per_line = 1;
        grid.row_spacing = 12;
        grid.column_spacing = 12;
        var scroll = new Gtk.ScrolledWindow(null, null);
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC);
        scroll.add(grid);
        layout.pack_start(scroll, true, true, 0);
        var navigation = new Gtk.Box(Gtk.Orientation.HORIZONTAL, 10);
        navigation.pack_start(previous, false, false, 0);
        navigation.pack_start(counter, true, true, 0);
        navigation.pack_end(next, false, false, 0);
        layout.pack_start(navigation, false, false, 0);
        add(layout);
        albums.changed.connect(() => { if (!changing) load_album.begin(); });
        refresh.clicked.connect(() => { if (!busy) reload.begin(); });
        previous.clicked.connect(() => { offset = int.max(0, offset-PAGE_SIZE); render(); });
        next.clicked.connect(() => { offset += PAGE_SIZE; render(); });
        search.search_changed.connect(() => filter_photos());
        show_all();
    }

    public override void switched_to() {
        base.switched_to();
        LibraryWindow.get_app().toggle_welcome_page(false);
        if (!started) { started = true; start.begin(); }
    }
    public override void destroy() {
        lifetime.cancel(); images.cancel(); generation++;
        if (engine != null) { try { engine.get_stdin_pipe().close(); } catch (Error e) {} }
        session.abort();
        base.destroy();
    }
    private Json.Object body() { return new Json.Object(); }
    private string encode(Json.Object obj) {
        var node = new Json.Node(Json.NodeType.OBJECT); node.set_object(obj);
        var gen = new Json.Generator(); gen.set_root(node); return gen.to_data(null);
    }
    private async Bytes call(string path, Json.Object obj, Cancellable? cancel = null) throws Error {
        if (endpoint == "") throw new IOError.FAILED("Connectez votre compte, puis cliquez sur Actualiser.");
        var msg = new Soup.Message("POST", endpoint + path);
        msg.request_headers.append("Authorization", "Bearer " + token);
        msg.set_request_body_from_bytes("application/json", new Bytes(encode(obj).data));
        var bytes = yield session.send_and_read_async(msg, Priority.DEFAULT, cancel ?? lifetime);
        if (msg.status_code != 200) {
            string detail = "La requête iCloud a échoué.";
            var parser = new Json.Parser();
            try {
                parser.load_from_data((string)bytes.get_data(), (ssize_t)bytes.get_size());
                var root = parser.get_root();
                if (root.get_node_type() == Json.NodeType.OBJECT && root.get_object().has_member("error"))
                    detail = root.get_object().get_string_member("error");
            } catch (Error e) {}
            throw new IOError.FAILED(detail);
        }
        return bytes;
    }
    private async Json.Node json_call(string path, Json.Object obj) throws Error {
        var bytes = yield call(path, obj);
        var parser = new Json.Parser();
        parser.load_from_data((string)bytes.get_data(), (ssize_t)bytes.get_size());
        return parser.get_root().copy();
    }
    private async void start() {
        busy = true;
        try {
            engine = new Subprocess.newv({Environment.get_variable("ICLOUD_GALLERY_BRIDGE") ?? "/opt/elementary-photos-icloud/bin/icloud-gallery"},
                SubprocessFlags.STDIN_PIPE | SubprocessFlags.STDOUT_PIPE | SubprocessFlags.STDERR_SILENCE);
            var input = new DataInputStream(engine.get_stdout_pipe());
            string? line = yield input.read_line_async(Priority.DEFAULT, lifetime, null);
            if (line == null) throw new IOError.FAILED("Configurez le compte dans iCloud Ubuntu, puis cliquez sur Actualiser.");
            var parser = new Json.Parser(); parser.load_from_data(line);
            endpoint = parser.get_root().get_object().get_string_member("url");
            token = parser.get_root().get_object().get_string_member("token");
            busy = false;
            yield reload();
        } catch (Error e) { status.label = e.message; started = false; busy = false; }
    }
    private async void reload() {
        if (endpoint == "") { yield start(); return; }
        busy = true; refresh.sensitive = false; albums.sensitive = false;
        status.label = "Synchronisation des albums — métadonnées uniquement…";
        try {
            Json.Node root;
            bool offline = false;
            try { root = yield json_call("/albums", body()); }
            catch (Error network_error) {
                try { root = yield json_call("/cached-albums", body()); offline = true; }
                catch (Error cache_error) { throw network_error; }
            }
            var array = root.get_array();
            string saved_lib = library; string saved_album = album;
            changing = true; albums.remove_all(); album_records.clear();
            int selected = 0;
            for (uint i = 0; i < array.get_length(); i++) {
                var item = array.get_object_element(i);
                album_records.add(item);
                albums.append_text(item.get_string_member("library") + " — " + item.get_string_member("name"));
                if (item.get_string_member("library") == saved_lib && item.get_string_member("path") == saved_album) selected = (int)i;
                else if (saved_album == "" && (item.get_string_member("path") == "All Photos" || item.get_string_member("path") == "All%20Photos")) selected = (int)i;
            }
            albums.active = album_records.size > 0 ? selected : -1;
            changing = false;
            if (album_records.size == 0) status.label = "Aucun album accessible sur ce compte.";
            else yield load_album();
            if (offline) status.label = "Albums en cache — connexion iCloud indisponible.";
        } catch (Error e) { changing = false; status.label = e.message; }
        busy = false; refresh.sensitive = true; albums.sensitive = true;
    }
    private async void load_album() {
        int index = albums.active;
        if (index < 0 || index >= album_records.size) return;
        busy = true; refresh.sensitive = false; albums.sensitive = false;
        images.cancel(); generation++;
        library = album_records[index].get_string_member("library");
        album = album_records[index].get_string_member("path");
        photos.clear(); filter_photos();
        var req = body(); req.set_string_member("library", library); req.set_string_member("album", album);
        bool cached = false;
        try {
            var old = yield json_call("/cached", req);
            set_photos(old); cached = true;
        } catch (Error e) {}
        status.label = "Chargement du catalogue — aucun original téléchargé…";
        try {
            var root = yield json_call("/photos", req);
            set_photos(root);
            status.label = "Catalogue synchronisé. Les miniatures sont chargées à la demande ; les originaux restent dans iCloud.";
        } catch (Error e) { status.label = (cached ? "Catalogue en cache. " : "") + e.message; }
        busy = false; refresh.sensitive = true; albums.sensitive = true;
    }
    private void set_photos(Json.Node root) {
        photos.clear(); var array = root.get_array();
        for (uint i = 0; i < array.get_length(); i++) photos.add(array.get_object_element(i));
        filter_photos();
    }
    private void filter_photos() {
        filtered.clear(); string term = search.text.casefold();
        foreach (var p in photos) if (p.get_string_member("Filename").casefold().contains(term)) filtered.add(p);
        offset = 0; render();
    }
    private Json.Object media_body(Json.Object photo, string lib, string kind) {
        var req = body(); req.set_string_member("library", lib);
        req.set_string_member("id", photo.get_string_member("ID"));
        req.set_string_member("asset", photo.has_member("AssetID") ? photo.get_string_member("AssetID") : "");
        req.set_string_member("kind", kind); return req;
    }
    private void render() {
        images.cancel(); images = new Cancellable(); generation++;
        foreach (var w in grid.get_children()) w.destroy();
        int end = int.min(offset + PAGE_SIZE, filtered.size);
        previous.sensitive = offset > 0; next.sensitive = end < filtered.size;
        counter.label = filtered.size == 0 ? "Aucune photo" : "%d–%d / %d".printf(offset+1, end, filtered.size);
        var page_photos = new Gee.ArrayList<Json.Object>();
        var widgets = new Gee.ArrayList<Gtk.Image>();
        string lib = library;
        for (int i = offset; i < end; i++) {
            var photo = filtered[i];
            var image = new Gtk.Image.from_icon_name("image-x-generic-symbolic", Gtk.IconSize.DIALOG);
            image.set_size_request(156, 130);
            var card = new Gtk.Box(Gtk.Orientation.VERTICAL, 5);
            card.pack_start(image, true, true, 0);
            var label = new Gtk.Label(photo.get_string_member("Filename"));
            label.ellipsize = Pango.EllipsizeMode.MIDDLE; label.max_width_chars = 20;
            card.pack_start(label, false, false, 0);
            var button = new Gtk.Button(); button.add(card); button.tooltip_text = label.label;
            button.clicked.connect(() => preview.begin(photo, lib));
            grid.add(button); page_photos.add(photo); widgets.add(image);
        }
        grid.show_all();
        // A bounded page and three workers keep large libraries responsive.
        for (int worker = 0; worker < 3; worker++) thumbnails.begin(page_photos, widgets, worker, lib, generation, images);
    }
    private async void thumbnails(Gee.ArrayList<Json.Object> records, Gee.ArrayList<Gtk.Image> widgets,
                                  int worker, string lib, uint version, Cancellable cancel) {
        for (int i = worker; i < records.size; i += 3) {
            if (version != generation || cancel.is_cancelled()) return;
            try {
                var bytes = yield call("/media", media_body(records[i], lib, "thumb"), cancel);
                var stream = new MemoryInputStream.from_bytes(bytes);
                var pixbuf = yield new Gdk.Pixbuf.from_stream_at_scale_async(stream, 156, 130, true, cancel);
                if (version == generation && !cancel.is_cancelled()) widgets[i].set_from_pixbuf(pixbuf);
            } catch (Error e) {
                if (version == generation && !cancel.is_cancelled()) widgets[i].tooltip_text = "Miniature indisponible — original non téléchargé";
            }
        }
    }
    private async void preview(Json.Object photo, string lib) {
        var dialog = new Gtk.Dialog.with_buttons(photo.get_string_member("Filename"),
            AppWindow.get_instance(), Gtk.DialogFlags.DESTROY_WITH_PARENT, "Fermer", Gtk.ResponseType.CLOSE);
        dialog.set_default_size(960, 700);
        var box = dialog.get_content_area();
        var label = new Gtk.Label("Chargement de l’aperçu iCloud…"); label.wrap = true;
        box.pack_start(label, false, false, 10);
        var image = new Gtk.Image(); box.pack_start(image, true, true, 0);
        var save = new Gtk.Button.with_label("Télécharger l’original…");
        box.pack_start(save, false, false, 10);
        var cancel = new Cancellable();
        dialog.response.connect(() => dialog.destroy());
        dialog.destroy.connect(() => cancel.cancel());
        save.clicked.connect(() => export_photo.begin(photo, lib, dialog, label, save, cancel));
        dialog.show_all();
        try {
            var bytes = yield call("/media", media_body(photo, lib, "preview"), cancel);
            var stream = new MemoryInputStream.from_bytes(bytes);
            var pixbuf = yield new Gdk.Pixbuf.from_stream_at_scale_async(stream, 900, 560, true, cancel);
            if (!cancel.is_cancelled()) { image.set_from_pixbuf(pixbuf); label.label = "Aperçu iCloud — original non téléchargé"; }
        } catch (Error e) { if (!cancel.is_cancelled()) label.label = e.message; }
    }
    private async void export_photo(Json.Object photo, string lib, Gtk.Window parent, Gtk.Label label, Gtk.Button button, Cancellable cancel) {
        var chooser = new Gtk.FileChooserDialog("Télécharger l’original", parent, Gtk.FileChooserAction.SAVE,
            "Annuler", Gtk.ResponseType.CANCEL, "Télécharger", Gtk.ResponseType.ACCEPT);
        chooser.set_current_name(Path.get_basename(photo.get_string_member("Filename")));
        int response = chooser.run(); string? destination = chooser.get_filename(); chooser.destroy();
        if (response != Gtk.ResponseType.ACCEPT || destination == null) return;
        button.sensitive = false; label.label = "Téléchargement de l’original sélectionné…";
        try {
            var req = media_body(photo, lib, "original"); req.set_string_member("destination", destination);
            yield call("/export", req, cancel);
            if (!cancel.is_cancelled()) label.label = "Original enregistré : " + destination;
        } catch (Error e) { if (!cancel.is_cancelled()) label.label = e.message; }
        if (!cancel.is_cancelled()) button.sensitive = true;
    }
    private async void cache_dialog() {
        try {
            var node = yield json_call("/settings", body());
            var dialog = new Gtk.Dialog.with_buttons("Cache des aperçus iCloud", AppWindow.get_instance(),
                Gtk.DialogFlags.MODAL, "Annuler", Gtk.ResponseType.CANCEL, "Vider les aperçus", 1, "Enregistrer", Gtk.ResponseType.OK);
            var box = dialog.get_content_area(); box.margin = 16; box.spacing = 10;
            box.pack_start(new Gtk.Label("Limite des miniatures et aperçus (Mio)"), false, false, 0);
            var spin = new Gtk.SpinButton.with_range(64, 16384, 64);
            spin.value = node.get_object().get_int_member("limit_mb"); box.pack_start(spin, false, false, 0);
            var note = new Gtk.Label("Les originaux exportés et le catalogue sont conservés séparément."); note.wrap = true;
            box.pack_start(note, false, false, 0); dialog.show_all();
            int response = dialog.run(); int limit = spin.get_value_as_int(); dialog.destroy();
            if (response == Gtk.ResponseType.OK) {
                var req = body(); req.set_int_member("limit_mb", limit); yield json_call("/settings", req);
                status.label = "Limite du cache enregistrée.";
            } else if (response == 1) {
                images.cancel(); generation++; yield json_call("/clear", body());
                status.label = "Cache des aperçus vidé. Les photos iCloud sont conservées.";
            }
        } catch (Error e) { status.label = e.message; }
    }
}
