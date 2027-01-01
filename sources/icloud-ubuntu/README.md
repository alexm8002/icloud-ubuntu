# iCloud Ubuntu 0.5.0 bêta 10 — Drive & Photos

Application Ubuntu avec deux dossiers à la demande, un assistant Apple graphique
et une icône de notification. Toutes les opérations utilisateur se font dans la
fenêtre ou dans le menu de l’icône : aucune configuration en terminal.

## Photothèque native

Au lancement du service, Photos utilise le dossier système Images, dans son
propre sous-dossier iCloud Photos. Le dossier précédent reste intact.
Depuis la page Photos, ouvrir la photothèque ou lancer Photos iCloud dans
les applications Ubuntu. Utiliser la molette et le curseur de taille pour parcourir
la grille. Un clic sélectionne une miniature. Un double-clic ou Entrée ouvre
l’original dans Photos. Les flèches ouvrent les originaux voisins.
Échap ou la flèche de retour ramène à la grille.
Le chargement passe par le montage FUSE et son cache, sans export séparé.
Les vidéos compatibles sont lues dans la fenêtre avec GStreamer.
Les opérations d’écriture restent accessibles dans Nautilus.

Le catalogue non masqué est relu environ une minute après la fin de chaque
cycle. Les vignettes absentes sont demandées par groupes de 40, avec six
transferts simultanés au maximum. Les vidéos utilisent leur image de couverture
si disponible. Une vignette manquante ne déclenche pas le transfert de l’original.
Le service crée aussi des vignettes PNG pour le cache du bureau. Les autres
logiciels qui ouvrent les fichiers du montage peuvent lire les originaux.
Les miniatures et le catalogue persistent par compte dans
~/.local/share/icloud-ubuntu-library, indépendamment de la limite du cache VFS.
Les vignettes devenues inutiles peuvent rester sur disque. Les albums
personnels sont interrogés à la sélection. Les éléments masqués ou supprimés
sont exclus de la vue générale.

## Installation sur Ubuntu 26.04 x86-64

1. Attendre la fin des copies. Choisir **Quitter l’interface** dans le menu de l’ancienne icône. Autoriser l’exécution de l’AppImage dans ses propriétés et l’ouvrir.
2. Dans Photos, cliquer sur **Redémarrer**. L’application conserve les paramètres, le compte et les caches. Elle installe ses fichiers dans ~/.local/opt/icloud-ubuntu/0.5.0-beta10 pour que les services fonctionnent même une fois l’AppImage fermée. Les services utilisent systemd utilisateur et FUSE 3 du système. La navigation reste à la demande.
3. Cliquer sur l’adresse affichée sous le nuage pour accéder au compte. Utiliser les interrupteurs pour démarrer ou arrêter les services. Leur état est confirmé par le système. L’arrêt peut prendre plusieurs secondes pendant la vérification des transferts.
4. Ouvrir la ligne Drive ou Photos pour accéder au dossier, à l’actualisation, au journal ou au démarrage automatique. Celui-ci reste indépendant de l’interrupteur.
5. Le graphique représente les caches locaux mesurés pour les services actifs. Les mesures manquantes sont signalées. La carte Stockage iCloud présente séparément les données renvoyées par Apple. Les dossiers et limites sont dans **Réglages**.
6. Le thème clair ou sombre est détecté au lancement. Les options de récupération sont dans **Diagnostic**.

Le paquet inclut rclone **1.76.0** ; il ne remplace pas votre rclone système.
Le cache de la version 0.1 reste au même emplacement. Il n’y a pas de migration
des fichiers distants ni de suppression de données. Le menu des applications utilise la nouvelle version après le premier lancement.

## Nouveautés de la version 0.4.0

Le paquet principal laisse Nautilus et les extensions déjà présentes en place. Le paquet icloud-ubuntu-nautilus est facultatif. Ne l’installez pas si une autre extension fournit déjà les actions souhaitées. Après installation facultative, fermer et rouvrir la session Ubuntu pour charger le module.

- **Stockage iCloud** interroge les services web non officiels d’Apple au lancement, après connexion, toutes les 15 minutes et à la demande via ↻. La session Drive existante est utilisée sans recopier de mot de passe. En cas de session expirée ou de champs absents, les informations peuvent rester indisponibles. Le forfait iCloud+ est affiché lorsque le statut payant est confirmé. Les couleurs sont locales et les catégories secondaires regroupées.
- **Compte Apple** affiche le nom et l’adresse disponibles. La photo Apple dépend de la présence d’une URL utilisable. La photo locale facultative ne modifie pas le compte Apple.
- **Activité** affiche les opérations en cours, le volume, le débit et le pourcentage si la taille est connue. Le menu de l’indicateur ouvre un panneau compact. Les transferts très courts peuvent se terminer entre deux relevés.
- **Conserver téléchargé** depuis Activité ou le menu facultatif de Fichiers crée une copie indépendante en lecture seule dans `~/.local/share/icloud-ubuntu-offline`. Sélectionner le fichier source dans le montage actif. Il faut demander explicitement chaque copie, y compris pour une photo. Aucun dossier complet n’est copié. Ouvrir les copies depuis Activité → Ouvrir les fichiers hors ligne. Leur taille s’ajoute au cache. Pour actualiser une copie, répéter l’opération sur le fichier source.
- **Libérer de l’espace** retire uniquement la copie ainsi créée. Le fichier iCloud et le cache rclone restent intacts. Le montage et le fichier source doivent être accessibles. Les transferts en cours, les changements locaux ou une modification détectée de la source empêchent le retrait. Les copies ne sont ni chiffrées ni synchronisées automatiquement. Le nuage signale l’absence de copie explicite, la coche sa présence, indépendamment du cache temporaire.

## Connexion Apple entièrement graphique

Dans **Compte Apple → Se connecter ou renouveler la session** :

* Fermer les documents ouverts ; l’application vérifie et arrête les montages.
* Saisir l’adresse du compte et son **mot de passe habituel**. Les mots de passe
  d’application ne sont pas acceptés par iCloud Drive/rclone.
* Saisir le code Apple demandé. Si le moteur le propose, saisir `sms` pour
  demander un SMS. Les autres choix de validation sont présentés dans la fenêtre.
* Si Apple demande une approbation sur un appareil de confiance, l’accepter.
* Après validation, démarrer les services souhaités depuis l’accueil.

La connexion est préparée dans un fichier temporaire privé. Une erreur ou une
annulation laisse la session précédente intacte. Les deux configurations sont
remplacées après obtention du jeton ; une copie `.previous` est conservée en
permissions 0600. Une erreur réseau grave peut nécessiter de relancer l’assistant.
La durée de confiance dépend d’Apple ; la documentation rclone indique 30 jours.

Pour la protection avancée des données, rclone récent prend en charge le flux
d’approbation. L’accès aux données iCloud sur le Web doit être autorisé dans les
réglages Apple. Cette approbation s’effectue sur votre appareil Apple.

## Fonctionnalités et limites

| | Drive | Photos |
|---|---|---|
| Dossier par défaut | `~/iCloud Drive` | `~/iCloud Photos` |
| Lecture à la demande / cache | Oui | Oui |
| Création et modification | Oui | Ajout et remplacement de médias, création d’albums |
| Suppression et renommage | Oui, affectent iCloud | Suppression selon le dossier, renommage indisponible |
| Organisation | Dossiers iCloud Drive | Bibliothèques, albums, photos/vidéos |
| Live Photos | Fichiers ordinaires si présents | Image et vidéo compagnon exposées par rclone |

Dans Fichiers, copier ou faire glisser une photo ou vidéo locale dans iCloud Photos. Elle rejoint PrimarySync/All Photos. Un dépôt dans un album personnel demande aussi son ajout à cet album. Pour créer un album, créer un dossier dans PrimarySync. Les collections automatiques autres que All Photos et les bibliothèques partagées ne sont pas des destinations d’écriture. Dans All Photos, Supprimer déplace le média vers les suppressions récentes iCloud sur tous les appareils. Dans un album personnel, seule son appartenance à cet album est retirée. Remplacer charge un nouveau média et vérifie son identifiant et sa taille avant de retirer l’ancien selon la même règle. Les favoris, retouches et autres albums ne sont pas transférés. En cas d’échec, les deux médias peuvent rester présents. Le renommage simple reste indisponible.

Cette bêta utilise des interfaces Apple non officielles. Les essais d’envoi sont simulés. Commencer avec une copie et conserver le fichier local jusqu’à vérification sur iCloud. Une copie temporaire privée est utilisée durant l’envoi. Prévoir la place libre correspondante. L’envoi a lieu à la fermeture du fichier. Apple peut encore traiter le média après réception. Si le classement dans l’album échoue ou si une erreur est signalée, vérifier All Photos avant de recommencer. Un doublon peut être signalé comme un fichier existant. Il n’y a pas de synchronisation des modifications locales ni d’association automatique des Live Photos.

Les fichiers sont téléchargés à l’ouverture. Les aperçus/indexeurs peuvent
déclencher des lectures. La première ouverture d’un album volumineux peut prendre
plusieurs minutes. Les dossiers sont relus après expiration de leur cache
(60 secondes par défaut) ; le bouton **Actualiser** invalide les listes, pas
les fichiers locaux. Ce n’est pas une mise à jour par notification push Apple.

Le cache cible est de 10 Gio par service (réglable), avec éviction des données
admissibles après 7 jours. Ce n’est pas une limite dure : les fichiers ouverts
et non envoyés peuvent dépasser cette cible. L’accès hors ligne reste limité au
cache et n’est pas garanti après redémarrage ; aucun épinglage permanent n’est
implémenté. Ne jamais supprimer les dossiers de cache pour résoudre un incident.

Drive renvoie les écritures après fermeture des fichiers et un délai de 5 s.
Un enregistrement local n’est pas la confirmation d’un envoi terminé. Les
modifications concurrentes depuis plusieurs appareils ne sont pas fusionnées.
Les badges Nautilus sont proposés dans un module facultatif. Il n’y a pas de gestion des versions.

## Icône et état des services

* **Gris** : services arrêtés.
* **Vert** : au moins un service monté, sans transfert ni erreur signalés.
* **Orange** : démarrage ou transfert en cours.
* **Rouge** : erreur signalée ou état du montage impossible à confirmer.

Le menu donne séparément l’état de Drive et Photos. Un statut vert ne prouve
pas que le réseau est disponible à cet instant : il décrit le montage et les
compteurs du moteur. Les erreurs historiques du moteur peuvent conserver un
état rouge jusqu’au redémarrage du service après résolution de la cause.

Fermer la fenêtre la masque dans l’icône ; les services continuent. Relancer
l’application ouvre la fenêtre existante (instance unique via D-Bus).
**Quitter l’interface** ferme seulement l’application graphique.

Ubuntu GNOME nécessite le support AppIndicator. Le paquet recommande
`gnome-shell-extension-appindicator`. Si l’icône est absente, activer **Ubuntu
AppIndicators** dans l’application Extensions puis, si nécessaire, fermer et
rouvrir la session Ubuntu. Si aucun hôte de notification n’est détecté, la
fenêtre refuse de se masquer pour que les commandes restent accessibles.

## Préférences et récupération

La page **Réglages** règle les deux dossiers, les tailles de cache, le délai
des listes et le démarrage de l’indicateur. Arrêter les services avant de modifier
ces réglages. Les points de montage doivent être vides, distincts et situés dans
le dossier personnel ; les caches restent fixes pour préserver les envois.

L’arrêt normal vérifie les envois et les processus utilisant le montage, deux
fois à 6 secondes d’intervalle. Fermer documents, fenêtres de dossiers et terminaux
dont le répertoire courant est dans le montage. Ces vérifications ne constituent
pas un verrou atomique contre de nouvelles écritures : cesser d’utiliser les
fichiers avant l’arrêt. L’extinction du système ne passe pas par cette vérification.

Si une authentification expirée bloque des envois, utiliser **Diagnostic → Arrêt
de récupération**, puis renouveler la session dans **Compte**. Le cache est
conservé et sera repris par le même profil. Les journaux sont consultables dans
l’interface et peuvent contenir des noms de fichiers.

## Sécurité et données conservées

Les mots de passe et codes ne sont pas passés sur la ligne de commande. La
configuration graphique dialogue avec un processus rclone temporaire sur la
boucle locale, avec un secret aléatoire et vérification du PID. Les deux montages
utilisent les ports locaux authentifiés 55872 et 55873. Aucun service d’écoute
n’est ouvert sur les interfaces réseau externes.

Les configurations sont dans `~/.config/icloud-ubuntu` (dossier 0700, fichiers
0600). Le mot de passe rclone y est **obscurci, pas chiffré par un trousseau**.
Les données en cache ne sont pas chiffrées par l’application. Les emplacements :

* Drive : `~/.local/share/icloud-ubuntu-cache` (identique à la version 0.1).
* Photos : `~/.local/share/icloud-ubuntu-photos-cache`.

Le changement vers un autre compte Apple est volontairement bloqué dans cette
version : il nécessiterait d’abord une migration séparée des caches pour éviter
d’envoyer les fichiers du premier compte vers le second.

## Validation et sources

33 tests automatisés réussis : configuration, conservation du cache, protection
des points de montage, de migration, d’échec/annulation 2FA et de pilotage
authentifié du moteur. Un test d’intégration déroule de vraies questions de
configuration rclone avec un backend local, sans contacter Apple. Un autre test
réel exerce l’écriture différée du cache VFS via WebDAV local et vérifie les
compteurs d’envoi. Les écrans GTK, la création de l’indicateur, les champs 2FA,
les choix de validation, l’annulation et les préférences ont été testés sur un
affichage virtuel. L’affichage de l’icône dans la barre GNOME réelle reste à
valider sur Ubuntu avec l’extension AppIndicator active.

La connexion au compte Apple réel, l’affichage de la photothèque et les montages
FUSE doivent être validés sur votre Ubuntu ; aucun compte Apple n’a été utilisé
pendant la préparation de cette version. Le flux générique 2FA est testé avec
des réponses simulées, pas avec un appareil Apple réel.

Pour les développeurs : `python3 -m unittest discover -s tests -v`. Définir
`ICLOUD_TEST_RCLONE` vers le binaire récent pour activer les tests moteur.
`build_deb.py` reconstruit le paquet amd64 avec vérification SHA256 de l’archive
rclone officielle. Les sources Python sont portables, mais le paquet fourni
est **amd64 uniquement**, pas ARM64.

Références : https://rclone.org/iclouddrive/ ; https://rclone.org/rc/ ;
https://rclone.org/commands/rclone_mount/

## Retrait depuis un album

La bêta 5 relit les identifiants manquants dans les anciens caches en utilisant les références iCloud. L’identification ne repose jamais sur le nom du fichier. L’opération est annulée si la correspondance est ambiguë. En cas d’erreur, consulter Photos → Afficher le journal et relever les lignes Photos P50 à P55.

La bêta 10 accepte également les adresses de service iCloud qui indiquent explicitement le port HTTPS 443.
