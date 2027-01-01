/* Adapted from the elementary Photos iCloud page (upstream.vala).
 * LGPL-2.1-or-later. Standalone cloud view, no LibraryPhoto importer. */
public class ICloudPage : Gtk.ApplicationWindow {
    private Gtk.SearchEntry search = new Gtk.SearchEntry();
    private Gee.ArrayList<Json.Object> photos = new Gee.ArrayList<Json.Object>();
    private Gee.ArrayList<Json.Object> filtered = new Gee.ArrayList<Json.Object>();
    private Gee.HashMap<string,Gdk.Pixbuf> thumbs = new Gee.HashMap<string,Gdk.Pixbuf>();
    private Gee.HashSet<string> members = new Gee.HashSet<string>();
    private Gtk.ListBox side = new Gtk.ListBox();
    private Gtk.Label status = new Gtk.Label("");
    private Gtk.Label heading = new Gtk.Label("");
    private Gtk.Label count = new Gtk.Label("");
    private Gtk.DrawingArea grid = new Gtk.DrawingArea();
    private Gtk.Adjustment adj = new Gtk.Adjustment(0,0,1,1,1,1);
    private int marked=-1;
    private Cancellable pending=new Cancellable();
    private Gtk.Button back=new Gtk.Button.from_icon_name("go-previous-symbolic",Gtk.IconSize.BUTTON);
    private Gtk.Scale zoom=new Gtk.Scale.with_range(Gtk.Orientation.HORIZONTAL,95,310,5);
    private Gtk.Scrollbar scrollbar;
    private Gtk.Box video=new Gtk.Box(Gtk.Orientation.VERTICAL,0);
    private Gst.Element? player;
    private uint watch=0;
    private string root;
    private string mount;
    private string selected = "all";
    private string zone = "";
    private string stamp = "";
    private string membership = "";
    private Gdk.Pixbuf? preview;
    private int size = 158;
    private int columns = 1;
    private int cell = 150;
    private int focus_index = -1;
    private bool rebuilding = false;
    private bool loaded = false;
    private Gee.ArrayList<string> ids = new Gee.ArrayList<string>();
    private Gee.ArrayList<string> titles = new Gee.ArrayList<string>();

    public ICloudPage(Gtk.Application app) {
        Object(application:app,title:"Photos iCloud",default_width:1150,default_height:760);
        root=Environment.get_variable("ICLOUD_LIBRARY");
        mount=Environment.get_variable("ICLOUD_MOUNT");
        var css=new Gtk.CssProvider();
        try {css.load_from_data("""
        #rail {background:alpha(@theme_fg_color,0.045);border-right:1px solid alpha(@theme_fg_color,0.12);}
        #rail list {background:transparent;}
        #rail row {border-radius:8px;padding:9px 10px;margin:1px 9px;}
        #rail row:selected {background:#237ade;color:white;}
        #heading {font-size:22pt;font-weight:800;}
        #section {font-weight:bold;font-size:9pt;opacity:0.65;margin:14px 10px 3px;}
        #status {font-size:9pt;opacity:0.75;padding:7px;}
        headerbar {min-height:46px;}
        """);}catch(Error e){}
        Gtk.StyleContext.add_provider_for_screen(get_screen(),css,600);
        var bar=new Gtk.HeaderBar();bar.show_close_button=true;bar.title="Photos";set_titlebar(bar);
        var toggle=new Gtk.Button.from_icon_name("sidebar-show-symbolic",Gtk.IconSize.BUTTON);
        toggle.tooltip_text="Barre latérale";bar.pack_start(toggle);

        zoom.set_size_request(125,-1);zoom.draw_value=false;zoom.set_value(size);
        zoom.value_changed.connect(()=>{size=(int)zoom.get_value();grid.queue_draw();});
        bar.pack_start(zoom);
        search.placeholder_text="Rechercher";search.width_chars=18;bar.pack_end(search);
        back.no_show_all=true;back.tooltip_text="Retour à la grille";bar.pack_start(back);back.clicked.connect(()=>detail(-1));
        var outer=new Gtk.Box(Gtk.Orientation.HORIZONTAL,0);add(outer);
        var rail=new Gtk.ScrolledWindow(null,null);rail.name="rail";rail.set_size_request(215,-1);
        rail.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC);rail.add(side);
        toggle.clicked.connect(()=>{rail.visible=!rail.visible;});
        outer.pack_start(rail,false,false,0);
        var body=new Gtk.Box(Gtk.Orientation.VERTICAL,0);outer.pack_start(body,true,true,0);
        var top=new Gtk.Box(Gtk.Orientation.HORIZONTAL,10);top.margin=16;
        heading.name="heading";heading.xalign=0;heading.ellipsize=Pango.EllipsizeMode.END;
        top.pack_start(heading,true,true,0);top.pack_end(count,false,false,0);
        body.pack_start(top,false,false,0);
        var row=new Gtk.Box(Gtk.Orientation.HORIZONTAL,0);body.pack_start(row,true,true,0);
        grid.margin_start=8;grid.margin_end=5;row.pack_start(grid,true,true,0);
        scrollbar=new Gtk.Scrollbar(Gtk.Orientation.VERTICAL,adj);row.pack_end(scrollbar,false,false,0);
        video.no_show_all=true;row.pack_start(video,true,true,0);grid.can_focus=true;
        status.name="status";body.pack_end(status,false,false,0);
        adj.value_changed.connect(()=>grid.queue_draw());
        grid.add_events(Gdk.EventMask.SCROLL_MASK|Gdk.EventMask.SMOOTH_SCROLL_MASK|Gdk.EventMask.BUTTON_PRESS_MASK);
        grid.scroll_event.connect((ev)=>{
            if(focus_index>=0)return true;
            double dx,dy;if(!ev.get_scroll_deltas(out dx,out dy))dy=ev.direction==Gdk.ScrollDirection.UP?-1:1;
            adj.value+=dy*80;return true;
        });
        grid.button_press_event.connect((ev)=>{
            if(ev.button!=1)return false;
            grid.grab_focus();
            if(focus_index>=0){if(ev.type==Gdk.EventType.DOUBLE_BUTTON_PRESS)detail(-1);return true;}
            if(ev.x<0||ev.y<0||ev.x>=columns*cell)return false;
            int i=columns*(int)((adj.value+ev.y)/cell)+(int)(ev.x/cell);
            if(i<filtered.size){
                if(ev.type==Gdk.EventType.DOUBLE_BUTTON_PRESS&&marked==i)detail(i);
                else{marked=i;grid.queue_draw();}
            }
            return true;
        });
        key_press_event.connect((ev)=>{
            if(search.has_focus)return false;
            if(focus_index<0){
                if(marked>=0&&ev.keyval==Gdk.Key.Return){detail(marked);return true;}
                return false;
            }
            if(ev.keyval==Gdk.Key.Escape)detail(-1);
            else if(ev.keyval==Gdk.Key.Left&&focus_index>0)detail(focus_index-1);
            else if(ev.keyval==Gdk.Key.Right&&focus_index+1<filtered.size)detail(focus_index+1);
            else return false;
            return true;
        });
        grid.draw.connect(paint);
        side.set_header_func((r,before)=>{
            int i=r.get_index();
            if(i!=0&&i!=3){r.set_header(null);return;}
            var h=new Gtk.Label(i==0?"BIBLIOTHÈQUE":"ALBUMS");h.name="section";h.xalign=0;r.set_header(h);h.show();
        });
        side.row_selected.connect((r)=>{
            if(rebuilding||r==null)return;
            selected=ids[r.get_index()];members.clear();membership="";
            try{FileUtils.set_contents(root+"/selected",selected.has_prefix("a:")?selected.substring(2):"");}catch(Error e){}
            filter_photos();refresh();
        });
        search.search_changed.connect(filter_photos);
        sidebar(null);refresh();Timeout.add_seconds(2,()=>{refresh();return true;});
        destroy.connect(()=>{stop_media();try{FileUtils.set_contents(root+"/selected","");}catch(Error e){}});
        show_all();
    }
    private void entry(string id,string title,string icon,string? section=null){
        var box=new Gtk.Box(Gtk.Orientation.HORIZONTAL,10);
        box.pack_start(new Gtk.Image.from_icon_name(icon,Gtk.IconSize.MENU),false,false,0);
        var label=new Gtk.Label(title);label.xalign=0;label.ellipsize=Pango.EllipsizeMode.END;label.max_width_chars=20;
        box.pack_start(label,true,true,0);
        var r=new Gtk.ListBoxRow();r.add(box);side.add(r);

        ids.add(id);titles.add(title);
    }
    private void sidebar(Json.Array? albums){
        rebuilding=true;
        foreach(var child in side.get_children())child.destroy();ids.clear();titles.clear();
        entry("all","Photothèque","view-grid-symbolic","BIBLIOTHÈQUE");
        entry("fav","Favoris","starred-symbolic");
        entry("video","Vidéos","video-x-generic-symbolic");
        if(albums!=null)for(uint i=0;i<albums.get_length();i++){
            var a=albums.get_object_element(i);
            entry("a:"+a.get_string_member("recordID"),a.get_string_member("name"),"folder-pictures-symbolic",i==0?"ALBUMS":null);
        }
        if(!ids.contains(selected))selected="all";
        side.show_all();side.select_row(side.get_row_at_index(ids.index_of(selected)));rebuilding=false;
        filter_photos();
    }
    private string version(string path) throws Error{
        var info=File.new_for_path(path).query_info("time::modified,time::modified-usec,standard::size",FileQueryInfoFlags.NONE);
        return info.get_modification_date_time().format("%s.%f")+info.get_size().to_string();
    }
    private Json.Object read(string name) throws Error{
        var parser=new Json.Parser();parser.load_from_file(root+"/"+name);return parser.get_root().dup_object();
    }
    private void refresh(){
        if(focus_index>=0)return;
        try{
            string s=version(root+"/catalog.json");
            if(stamp!=s){
                var catalog=read("catalog.json");var array=catalog.get_array_member("Photos");
                photos.clear();
                for(uint i=0;i<array.get_length();i++)photos.add(array.get_object_element(i));
                stamp=s;loaded=true;sidebar(catalog.get_array_member("Albums"));
            }
            if(selected.has_prefix("a:")){
                var v=version(root+"/members.json");
                if(v!=membership){
                    var obj=read("members.json");
                    if("a:"+obj.get_string_member("Album")==selected){
                        membership=v;zone=obj.get_string_member("Zone");members.clear();
                        var arr=obj.get_array_member("IDs");for(uint i=0;i<arr.get_length();i++)members.add(arr.get_string_element(i));
                        filter_photos();
                    }
                }
            }
            var p=read("progress.json");
            int n=(int)p.get_int_member("Ready");int total=(int)p.get_int_member("Total");
            status.label=n<total?"Miniatures iCloud   %d / %d".printf(n,total):"iCloud  ·  %d miniatures".printf(n);
            if(selected.has_prefix("a:")&&membership=="")status.label="Chargement de l’album…";
        }catch(Error e){status.label=loaded?"Mise à jour de la photothèque…":"En attente du service Photos iCloud…";}
        grid.queue_draw();
    }
    private void filter_photos(){
        filtered.clear();string term=search.text.casefold();
        foreach(var p in photos){
            string name=p.get_string_member("Filename").casefold();
            if(!name.contains(term))continue;
            if(selected=="fav"&&!p.get_boolean_member("IsFavorite"))continue;
            if(selected=="video"&&!(name.has_suffix(".mov")||name.has_suffix(".mp4")||name.has_suffix(".m4v")))continue;
            if(selected.has_prefix("a:")&&(zone!=p.get_string_member("Zone")||!members.contains(p.get_string_member("ID"))))continue;
            filtered.add(p);
        }
        marked=-1;adj.value=0;detail(-1);
    }
    private void stop_media(){
        pending.cancel();
        if(watch!=0){Source.remove(watch);watch=0;}
        if(player!=null){player.set_state(Gst.State.NULL);player=null;}
        foreach(var child in video.get_children())child.destroy();
        video.hide();grid.show();
        preview=null;
    }
    private void detail(int i){
        stop_media();
        focus_index=i;pending=new Cancellable();
        zoom.visible=i<0;back.visible=i>=0;scrollbar.visible=i<0;
        heading.label=i>=0?filtered[i].get_string_member("Filename"):titles[ids.index_of(selected)];
        count.label=i>=0?"%d / %d".printf(i+1,filtered.size):"%d éléments".printf(filtered.size);
        grid.queue_draw();
        if(i<0){status.label="";return;}
        marked=i;
        var p=filtered[i];
        string z=p.get_string_member("Zone"),n=p.get_string_member("Filename");
        if(z.contains("/")||z==".."||z=="."||z==""||n.contains("/")||n==".."||n=="."||n=="")return;
        string path=Path.build_filename(mount,z,"All Photos",n);
        status.label="Chargement de l’original…";
        string name=n.down();
        if(name.has_suffix(".mov")||name.has_suffix(".mp4")||name.has_suffix(".m4v")){
            play_video(path);return;
        }
        load_picture(path,pending);
    }
    private void load_picture(string path,Cancellable token){
        new Thread<void*>("photo-original",()=>{
            Gdk.Pixbuf? result=null;string message="";
            try{
                var stream=File.new_for_path(path).read(token);
                var decoded=new Gdk.Pixbuf.from_stream(stream,token);
                stream.close();
                if(!token.is_cancelled()){
                    result=decoded.apply_embedded_orientation();
                    message="%d × %d".printf(result.width,result.height);
                }
            }catch(Error e){
                message=(e is Gdk.PixbufError) ? "Format d’image non pris en charge.":"Original indisponible. Vérifie la connexion à Photos iCloud.";
            }
            Idle.add(()=>{
                if(!token.is_cancelled()&&pending==token){
                    preview=result;status.label=message;grid.queue_draw();
                }
                return false;
            });
            return null;
        });
    }
    private void play_video(string path){
        if(!Gst.is_initialized()){unowned string[]? argv=null;Gst.init(ref argv);}
        var sink=Gst.ElementFactory.make("gtksink",null);
        player=Gst.ElementFactory.make("playbin",null);
        if(sink==null||player==null){status.label="Lecture vidéo indisponible.";return;}
        Gtk.Widget surface;
        sink.get("widget",out surface);
        surface.expand=true;video.pack_start(surface,true,true,0);
        var pause=new Gtk.Button.from_icon_name("media-playback-pause-symbolic",Gtk.IconSize.BUTTON);
        video.pack_end(pause,false,false,0);
        bool playing=true;
        pause.clicked.connect(()=>{
            if(player==null)return;
            playing=!playing;player.set_state(playing?Gst.State.PLAYING:Gst.State.PAUSED);
            pause.image=new Gtk.Image.from_icon_name(playing?"media-playback-pause-symbolic":"media-playback-start-symbolic",Gtk.IconSize.BUTTON);
        });
        player.set("video-sink",sink,"uri",File.new_for_path(path).get_uri());
        watch=player.get_bus().add_watch(Priority.DEFAULT,(bus,msg)=>{
            if(player==null)return false;
            if(msg.type==Gst.MessageType.ERROR){
                watch=0;stop_media();status.label="Lecture impossible pour cette vidéo.";return false;
            }
            if(msg.type==Gst.MessageType.ASYNC_DONE){grid.hide();video.show();surface.show();pause.show();status.label="";}
            if(msg.type==Gst.MessageType.EOS){
                player.seek_simple(Gst.Format.TIME,Gst.SeekFlags.FLUSH,0);
                if(playing)pause.clicked();
            }
            return true;
        });
        player.set_state(Gst.State.PLAYING);
    }
    private bool paint(Cairo.Context cr){
        int w=grid.get_allocated_width(),h=grid.get_allocated_height();
        columns=int.max(1,w/size);cell=int.max(1,w/columns);
        adj.configure(adj.value,0,double.max(h,((filtered.size+columns-1)/columns)*cell),cell/2,h,h);
        int first=focus_index>=0?focus_index:((int)adj.value/cell)*columns;
        int end=focus_index>=0?first+1:int.min(filtered.size,first+(h/cell+2)*columns);
        if(thumbs.size>int.max(240,(end-first)*3))thumbs.clear();
        for(int i=first;i<end;i++){
            var p=filtered[i];string key=p.get_string_member("Key");
            double x=focus_index>=0?0:i%columns*cell;
            double y=focus_index>=0?0:(i/columns)*cell-adj.value;
            double tw=focus_index>=0?w:cell-3,th=focus_index>=0?h:cell-3;
            cr.save();cr.rectangle(x,y,tw,th);cr.clip();
            cr.set_source_rgba(0.48,0.52,0.56,0.15);cr.paint();
            var pix=focus_index>=0&&preview!=null?preview:thumbs[key];
            if(pix==null){
                try{pix=new Gdk.Pixbuf.from_file_at_scale(root+"/thumbs/"+key,384,384,true);thumbs[key]=pix;}catch(Error e){}
            }
            if(pix!=null){
                double f=focus_index>=0?double.min(tw/pix.width,th/pix.height):double.max(tw/pix.width,th/pix.height);
                cr.translate(x+(tw-f*pix.width)/2,y+(th-f*pix.height)/2);cr.scale(f,f);
                Gdk.cairo_set_source_pixbuf(cr,pix,0,0);cr.paint();
            }
            cr.restore();
            if(focus_index<0&&marked==i){
                cr.save();cr.set_source_rgb(0.08,0.48,0.96);cr.set_line_width(4);
                cr.rectangle(x+2,y+2,tw-4,th-4);cr.stroke();cr.restore();
            }
            if(p.get_boolean_member("IsFavorite")){cr.save();cr.translate(x+16,y+th-17);cr.move_to(0,7);cr.curve_to(-16,-3,-6,-12,0,-5);cr.curve_to(6,-12,16,-3,0,7);cr.set_source_rgba(0,0,0,0.3);cr.set_line_width(2);cr.stroke_preserve();cr.set_source_rgb(1,1,1);cr.fill();cr.restore();}
        }
        if(filtered.size==0){
            var message=create_pango_layout(!loaded?"Chargement de la photothèque…":selected.has_prefix("a:")&&membership==""?"Chargement de l’album…":"Aucun élément");
            int sx,sy;message.get_pixel_size(out sx,out sy);cr.set_source_rgba(0.5,0.5,0.5,1);cr.move_to((w-sx)/2,(h-sy)/2);Pango.cairo_show_layout(cr,message);
        }
        if(first<filtered.size&&focus_index<0){
            var dt=new DateTime.from_unix_local(filtered[first].get_int_member("AssetDate")/1000);
            count.label=dt.format("%B %Y")+"    ·    %d éléments".printf(filtered.size);
        }
        return true;
    }
}
int main(string[] args){
 var app=new Gtk.Application("fr.icloudubuntu.Photos",ApplicationFlags.FLAGS_NONE);
 app.activate.connect(()=>{if(app.active_window==null)new ICloudPage(app);app.active_window.present();});
 return app.run(args);
}
