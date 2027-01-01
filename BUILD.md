# iCloud Ubuntu 0.5.0 bêta 10
Le client est basé sur la 0.4.0. Seul le montage Photos utilise le fork.
Le paquet ne remplace pas l’extension Nautilus 0.4.1. Aucun module Nautilus
n’est nécessaire pour copier des médias. Voir sources/icloud-ubuntu/README.md.

## Compilation pour Linux amd64
La cible est Ubuntu 26.04 x86-64. Construction sous Debian 13 amd64
avec GTK3, Python 3.13, PyGObject, pycairo, GdkPixbuf, librsvg, les
typelibs GTK et libdbusmenu GTK3. Pour préparer le répertoire ai avant la compilation,
télécharger le runtime statique AppImage type2-runtime continuous runtime-x86_64
sous ai/runtime et le binaire officiel rclone 1.76.0 Linux amd64 sous ai/rclone.
Les empreintes sont dans SHA256-build. Extraire squashfs-tools 4.6.1-1
avec dpkg-deb -x dans ai/deps et les autres paquets Debian nommés
dans SHA256-build dans ai/extras. Le binaire est créé à la racine.
Les tests graphiques nécessitent un serveur X ou Wayland.

Go 1.26 minimum, Python 3 et dpkg. Les tests graphiques nécessitent GTK 3,
PyGObject et une session graphique. Les modules Go et le binaire officiel
de Drive sont téléchargés à la compilation.

```sh
set -e
(
 cd src/rclone-source
 export CGO_ENABLED=0
 go test -trimpath -buildvcs=false ./backend/iclouddrive/api ./backend/iclouddrive
 (cd cmd/mount && go test -trimpath -buildvcs=false dir.go file.go fs.go handle.go mount.go photo_linux.go photo_linux_test.go)
 go build -trimpath -buildvcs=false -ldflags="-s -w" -o ../../rclone-photos ./cmd/icloud-mount
)
# Debian 13 avec valac, libgtk-3-dev, libgee-0.8-dev, libjson-glib-dev et libgstreamer1.0-dev
valac --pkg gstreamer-1.0 --pkg gtk+-3.0 --pkg gee-0.8 --pkg json-glib-1.0 -X -lm view/ICloudPage.vala -o view/photos
mkdir -p view/deps
cp -L /usr/lib/x86_64-linux-gnu/libgee-0.8.so.2 view/deps/
# Debian 13 amd64, heif-gdk-pixbuf, webp-pixbuf-loader, gstreamer1.0-gtk3,
# libheif-plugin-libde265, libheif-plugin-dav1d, gstreamer1.0-plugins-base,
# gstreamer1.0-plugins-good, gstreamer1.0-plugins-bad, gstreamer1.0-pulseaudio
lib=/usr/lib/x86_64-linux-gnu
cp "$lib"/gdk-pixbuf-2.0/2.10.0/loaders/libpixbufloader-{webp,heif}.so "$lib"/gstreamer-1.0/libgstgtk.so view/deps/
./build-image
cd sources/icloud-ubuntu
export PYTHONPATH=.
python3 -m unittest discover -s tests
python3 tests/gui_smoke.py
```

Le test de copie appelle les méthodes du montage avec un cache VFS local
et un destinataire simulé. La validation sur le bureau avec FUSE et un compte
Apple actif reste à effectuer. La vue autonome est une adaptation de la page iCloud d’elementary Photos
fournie dans view/upstream.vala. Le fichier view/ICloudPage.vala remplace son
serveur HTTP et son importateur par la lecture du catalogue du montage.
La commande icloud-gallery historique reste exclue du bundle.
