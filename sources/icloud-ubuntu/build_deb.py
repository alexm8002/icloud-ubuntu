#!/usr/bin/env python3
"""Developer packaging helper. End users install the resulting .deb graphically."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile

VERSION = '0.5.0~beta10'
RCLONE_VERSION = '1.76.0'
RCLONE_ZIP_SHA256 = 'b00f00b3266c3764413afe599d3ec316f6f43b3e0ea8a0bc1d186d2133e46df7'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--archive', type=Path, help='Optional already downloaded official rclone amd64 zip')
    parser.add_argument('--output', type=Path, default=Path('dist'))
    parser.add_argument('--engine', type=Path, help='Reuse the verified 1.76.0 executable from 0.2.0')
    args = parser.parse_args()
    source = Path(__file__).resolve().parent
    args.output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='icloud-package-') as temporary:
        work = Path(temporary)
        archive = args.archive
        if not args.engine and archive is None:
            archive = work / 'rclone.zip'
            urllib.request.urlretrieve(f'https://downloads.rclone.org/v{RCLONE_VERSION}/rclone-v{RCLONE_VERSION}-linux-amd64.zip', archive)
        if not args.engine and hashlib.sha256(archive.read_bytes()).hexdigest() != RCLONE_ZIP_SHA256:
            raise RuntimeError('Official rclone archive checksum mismatch')
        stage = work / 'package'
        app = stage / 'opt/icloud-ubuntu'
        app.mkdir(parents=True)
        for directory in ('icloud_ubuntu', 'icons'):
            shutil.copytree(source / directory, app / directory, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        for filename in ('icloud-ubuntu', 'README.md', 'LICENSE', 'THIRD_PARTY.md'):
            shutil.copy2(source / filename, app / filename)
        (app / 'icloud-ubuntu').chmod(0o755)
        (app / 'vendor').mkdir()
        if args.engine:
            data = args.engine.read_bytes()
            if hashlib.sha256(data).hexdigest() != '62e4d3e5432f2c685f1834b8bb342058ff0611c99d048aeb44bb8d8fd611527e':
                raise RuntimeError('Unexpected rclone executable')
            (app / 'vendor/rclone').write_bytes(data)
        else:
          with zipfile.ZipFile(archive) as zip_file:
            name = f'rclone-v{RCLONE_VERSION}-linux-amd64/rclone'
            (app / 'vendor/rclone').write_bytes(zip_file.read(name))
        (app / 'vendor/rclone').chmod(0o755)
        shutil.copy2(source / 'COPYING.rclone', app / 'vendor/COPYING')
        binaries = stage / 'usr/bin'
        binaries.mkdir(parents=True)
        (binaries / 'icloud-ubuntu').symlink_to('/opt/icloud-ubuntu/icloud-ubuntu')
        desktops = stage / 'usr/share/applications'
        desktops.mkdir(parents=True)
        (desktops / 'icloud-ubuntu-v2.desktop').write_text(
            '[Desktop Entry]\nType=Application\nName=iCloud Ubuntu — Drive & Photos\n'
            'Comment=Drive et Photos à la demande\nExec=/usr/bin/icloud-ubuntu gui\n'
            'Icon=/opt/icloud-ubuntu/icons/cloud.svg\nTerminal=false\nCategories=Network;FileTransfer;\n'
            'StartupNotify=true\n')
        base = source.parents[1]
        shutil.copy2(base/'rclone-photos',app/'vendor/rclone-photos')
        (app/'vendor/rclone-photos').chmod(0o755)
        shutil.copytree(base/'THIRD_PARTY',app/'vendor/THIRD_PARTY')
        control = stage / 'DEBIAN'
        control.mkdir()
        size = sum(p.stat().st_size for p in stage.rglob('*') if p.is_file() and not p.is_symlink()) // 1024
        (control / 'control').write_text(
            f'Package: icloud-ubuntu\nVersion: {VERSION}\nArchitecture: amd64\n'
            'Maintainer: iCloud Ubuntu contributors <maintainer@example.invalid>\n'
            'Section: net\nPriority: optional\n'
            'Depends: python3 (>= 3.10), python3-gi, librsvg2-common, gir1.2-gtk-3.0, gir1.2-ayatanaappindicator3-0.1, fuse3, psmisc, xdg-utils, ca-certificates\n'
            'Recommends: gnome-shell-extension-appindicator\n'
            f'Installed-Size: {size}\n'
            'Description: Unofficial iCloud Drive and Photos desktop client\n'
            ' GTK account wizard, two FUSE mounts and an AppIndicator.\n'
            ' Experimental iCloud Photos uploads directly from Files.\n')
        output = args.output / f'icloud-ubuntu_{VERSION}_amd64.deb'
        subprocess.run(['dpkg-deb', '--root-owner-group', '-Zxz', '-z2', '--threads-max=2', '--build', str(stage), str(output)], check=True)
        print(output)


if __name__ == '__main__':
    main()
