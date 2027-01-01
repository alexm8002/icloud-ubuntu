# iCloud Ubuntu

Access iCloud Drive and iCloud Photos from Ubuntu Files (Nautilus). Browse your photo library in a native desktop app, open originals on demand, and copy new photos into iCloud without mirroring your entire collection.

**0.5.0 beta 10** · Ubuntu 26.04 Desktop · x86-64 · AppImage

iCloud Ubuntu is an independent, unofficial project. It uses Apple's web services and is not affiliated with or endorsed by Apple. The current interface is in French.

## What you can do

- **Drive** — Open, edit, rename, and organize files in `~/iCloud Drive`. Changes are written back to iCloud.
- **Photos** — Browse a chronological grid, search by filename, and switch between albums, favorites, and videos. Double-click a thumbnail to open the original in the same window.
- **Files** — Drag photos and videos into your personal library or an album. Create an album by creating a folder under `PrimarySync`.
- **Desktop controls** — Start Drive and Photos independently, enable either service at login, check transfers, and view logs from the graphical interface. The tray indicator shows service status.

> [!WARNING]
> These folders are connected to your live iCloud account. Deleting a file in Drive or a photo in **All Photos** affects other devices. Keep an independent backup and try the beta with a few test files first.

## Getting started

You need an x86-64 Ubuntu desktop with FUSE 3 (`fusermount3`) and a systemd user session. The AppImage includes both rclone engines, the desktop client, and the photo viewer. The optional Nautilus extension is not required for uploads.

1. Download `iCloud-Ubuntu-0.5.0-beta10-x86_64.AppImage` from the repository's **Releases** page.
2. In Files, right-click the AppImage, open **Properties**, and allow it to run as a program. Double-click it.
3. Open **Compte Apple**, sign in with your regular Apple Account password, and complete two-factor authentication. App-specific passwords do not work with this sign-in flow.
4. Turn on **Drive**, **Photos**, or both. To start a service automatically, enable **Démarrer à l’ouverture de ma session Ubuntu** on its settings page.
5. Open **Photos → Ouvrir la photothèque** or launch **Photos iCloud** from the Ubuntu application menu.

On first launch, the AppImage installs a versioned copy under `~/.local/opt/icloud-ubuntu/`. This lets the background services keep running after you quit the interface. To stop a mount, use its service switch.

**Upgrading?** Wait for pending transfers to finish, close the photo viewer, and choose **Quitter l’interface** from the tray. Launch the new AppImage, then use **Photos → Redémarrer**. Your account settings and caches are reused.

## Working with photos

The Photos mount lives in **Pictures → iCloud Photos**, using your desktop's configured Pictures folder. On a French desktop, this is usually **Images → iCloud Photos**.

| Action in Files | Effect in iCloud Photos |
| --- | --- |
| Copy a photo to `PrimarySync/All Photos` | Adds it to your personal library. |
| Copy a photo to a personal album | Imports it and requests that it be added to the album. |
| Delete a photo from a personal album | Removes it from that album. The photo stays in your library. |
| Delete a photo from `PrimarySync/All Photos` | Moves it to Recently Deleted across your devices. |
| Replace a photo | Uploads a new asset and verifies it before removing the old one from the current location. Edits, favorites, and other album memberships do not transfer. |

Use **Copy** for imports and keep the source until you see the result in iCloud. If an album upload reports an error, check **All Photos** before retrying. The import may have succeeded even if adding it to the album failed.

Shared libraries and smart collections other than **All Photos** are read-only. Renaming photos and automatically pairing Live Photo components are currently unsupported.

### Browsing and storage

When Photos starts, it fetches the catalog and available thumbnails in the background. The first pass can take time. Subsequent passes reuse cached thumbnails and check for changes periodically. Updates are not instantaneous.

A single click selects a thumbnail. **Double-click** or press **Enter** to load the original. **←** and **→** open adjacent originals. **Esc** returns to the grid.

The viewer never fetches an original to fill a missing thumbnail. Other applications, including file indexers, can trigger downloads by reading files on the mount. The per-account catalog and thumbnails persist under `~/.local/share/icloud-ubuntu-library/` and have no automatic size limit. The file cache limit applies separately.

## Troubleshooting

- **Sign-in expired** — Reconnect through **Compte Apple**. If Apple requests approval, use a trusted device.
- **An album looks out of date** — Choose **Actualiser** to refresh directory listings. If the Photos mount is unresponsive, use **Redémarrer** on the Photos page.
- **Reporting a problem** — Include your Ubuntu version, application version, steps to reproduce, and a redacted excerpt from **Diagnostic**.

> [!IMPORTANT]
> Never post the contents of `~/.config/icloud-ubuntu/`. The configuration contains session credentials. rclone obscures the stored password, and anyone who can read the configuration may be able to recover it. Remove account identifiers, cookies, tokens, signed URLs, and private filenames from logs before sharing them.

## Development

| Path | Purpose |
| --- | --- |
| [sources/icloud-ubuntu](sources/icloud-ubuntu/) | Python and GTK desktop client, authentication, service management, and tests |
| [src/rclone-source](src/rclone-source/) | rclone fork used for the Photos mount |
| [view/ICloudPage.vala](view/ICloudPage.vala) | Standalone Vala and GTK photo viewer adapted from the iCloud page of our elementary Photos fork |
| [build-image](build-image) | AppImage packaging script |

Drive uses upstream rclone 1.76.0. Photos uses the custom `cmd/icloud-mount` binary. The viewer reads the local catalog and opens originals through the mount. The full elementary Photos application is not included in this beta.

See [BUILD.md](BUILD.md) for build dependencies, tests, and packaging instructions. When contributing, include a regression test where practical. Use synthetic data for examples and screenshots.

## License

The iCloud Ubuntu client and original project code are distributed under the [MIT License](LICENSE), except where a component specifies another license.

- The [photo viewer](view/ICloudPage.vala) and its [source page](view/upstream.vala) are licensed under the [GNU Lesser General Public License, version 2.1 or later](view/LICENSE).
- [Upstream rclone](sources/icloud-ubuntu/COPYING.rclone) and the [Photos fork](src/rclone-source/COPYING) retain their MIT notices.
- Other dependencies retain their respective licenses. See [THIRD_PARTY](THIRD_PARTY/) and the notices included in the AppImage.

Apple and iCloud are trademarks of Apple Inc.
