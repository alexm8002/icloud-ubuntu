# Moteur embarqué

Rclone 1.76.0 (Linux amd64) est inclus dans le paquet Debian, sous licence MIT.
La notice originale figure dans `vendor/COPYING` du paquet et `COPYING.rclone`
des sources. Les dépendances GTK, Ayatana AppIndicator, FUSE et Python sont
installées par le gestionnaire de paquets Ubuntu sous leurs propres licences.

Archive officielle : https://downloads.rclone.org/v1.76.0/rclone-v1.76.0-linux-amd64.zip

SHA256 vérifié contre le fichier SHA256SUMS officiel :
`b00f00b3266c3764413afe599d3ec316f6f43b3e0ea8a0bc1d186d2133e46df7`

Documentation : https://rclone.org/iclouddrive/ et https://rclone.org/rc/

Apple et iCloud sont des marques de leurs titulaires. Ce logiciel n’est ni
fourni ni approuvé par Apple.

Le montage Photos utilise le fork rclone-photos, compilé depuis cmd/icloud-mount
du dépôt inclus dans les sources. Licence MIT dans le fichier COPYING du fork.
Les notices des dépendances sont dans vendor/THIRD_PARTY.
