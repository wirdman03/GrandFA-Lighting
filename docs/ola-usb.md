# Vérifier la sortie USB Pro avec OLA

Le banc contrôle les 512 niveaux à l’arrivée sur une interface **USB Pro simulée**. Le moteur Linux ARM64, les plugins OLA et l’enregistreur sont les programmes réels. Les pseudo-terminaux (PTY) remplacent les ports série. Le banc fonctionne dans une machine Linux jetable sans carte réseau, disque partagé ou périphérique USB.

Pour préparer une conduite, voir [USB DMX depuis le pupitre](usb-pupitre.md) et [Passerelle OLA](passerelle-ola.md). Lanterne peut commander directement une interface série compatible USB Pro. Dans deux des essais ci-dessous, OLA sert uniquement de récepteur indépendant de cette sortie directe.

## Ce que mesurent les cinq essais

| Profil | Parcours et vérification |
|---|---|
| `out` | Lanterne U1 → ArtDmx à destination de la boucle locale de l’invité → entrée Art-Net OLA 0:0:0 → univers OLA 16 → sortie Serial USB → PTY 0. |
| `in` | Lanterne lancé avec `--dmx-pro-tx` sur le PTY 2 déjà brut → câble simulé → entrée Serial USB sur le PTY 0 → univers OLA 16 → deuxième interface Serial USB sur le PTY 1. Art-Net désactivé. |
| `hot` | Même trajet que `in`. Le protocole local `USBLINK` du pupitre ouvre le PTY initialement en mode texte, configure le mode binaire, maintient le verrou à la coupure et restitue les réglages à la fermeture. |
| `deny` | Les deux options de démarrage en entrée et sortie doivent refuser un port en mode texte et accepter un port déjà brut. Aucun armement ou changement de réglage. |
| `gate` | En entrée et en sortie, avec les options de démarrage puis avec `USBLINK`, le banc vérifie le refus d’un second processus sur le même port, le refus d’un armement après dérèglement et la coupure si le port a changé de mode lors d’une nouvelle tentative. |

Dans les trois premiers essais, `ola_recorder` enregistre en parallèle l’univers 16. Son contenu doit correspondre exactement aux messages lus sur le PTY de sortie. Les identités 87654321 et 87654322 et la version 2.3 sont des réponses synthétiques à la détection du [plugin série OLA](https://github.com/OpenLightingProject/ola/blob/0.10.9/plugins/usbpro/UsbProWidgetDetector.cpp#L117-L159). Le pilote [ouvre ses ports et traite les messages](https://github.com/OpenLightingProject/ola/blob/0.10.9/plugins/usbpro/BaseUsbProWidget.cpp#L119-L210) dans l’invité.

Le câble virtuel de `in` et `hot` reçoit un message de sortie de type 6. Il conserve son code de départ et ses 512 niveaux et les remet sur une interface distincte dans un message de type 5, état nul. Un état d’erreur et un code de départ alternatif sont injectés séparément avant le premier palier. Aucun des deux ne doit produire de sortie. Voir [l’API USB Pro](https://cdn.enttec.com/pdf/assets/70304/70304_DMX_USB_PRO_API.pdf#page=4) et [la réception OLA](https://github.com/OpenLightingProject/ola/blob/0.10.9/plugins/usbpro/EnttecUsbProWidget.cpp#L518-L544).

## Rejouer hors ligne

L’assemblage et la relecture utilisent Python 3.10 ou supérieur et sa bibliothèque standard. L’assembleur ne télécharge ni n’installe rien. Préparer les éléments suivants à partir de sources de confiance.

- Un moteur Lanterne **Linux ARM64 GNU** et son SHA-256 relevé à la construction.
- Les 37 archives Debian ARM64 de packages.tsv, issues de l’index signé Debian 13.8 pour `trixie/main/binary-arm64`. Les colonnes donnent le nom, la taille, le SHA-256 et le chemin dans [l’archive Debian](https://deb.debian.org/debian/). Fournir les fichiers à plat, sous leur nom officiel ou sous `nom-du-paquet.deb`. Plusieurs options `--debs` sont possibles. Chaque contenu est vérifié avant utilisation.
- Un noyau Linux ARM64 de confiance avec initramfs gzip, terminal virtuel, devtmpfs, devpts, PTY Unix98, proc, sysfs et boucle locale. Le noyau de référence Debian `6.12.117+deb13-cloud-arm64` a le support USB désactivé et le SHA-256 `be89d978265aed1d56dc97edb5b42d3a452e6bb3a474ec386b0e3eb76ea4a448`.

Le profil `hot` montre le parcours depuis le pupitre. Depuis la racine du dépôt, renseigner les chemins du moteur, du cache Debian, du dossier de travail et la somme du moteur dans les variables ci-dessous.

```sh
python3 -B tests/ola_usb/pack.py hot "$MOTEUR" "$SHA" "$ESSAIS/hot.cpio.gz" --debs "$PAQUETS"
```

Démarrer une machine neuve avec ce noyau et cette archive comme initramfs. La configuration vérifiée utilise deux processeurs virtuels, 1 536 Mio de RAM, une source d’entropie et une sortie console virtio enregistrée intégralement dans `$ESSAIS/hot.log`. Sa ligne de démarrage est `console=hvc0 loglevel=4 panic=1 quiet rdinit=/init`. Ne connecter aucun disque, dossier, adaptateur réseau ou port matériel. Exécuter un seul profil à la fois. Les scripts `init.sh`, `check.py`, `cli.py` et `scenarios.py` sont réservés à l’image jetable.

L’invité refuse toute interface réseau autre que `lo`. Pour `hot` et `gate`, il présente son propre PTY 2 à la recherche de ports sous le nom `/dev/ttyACM65535`, en vérifiant qu’il s’agit du même inode devpts. Aucun port USB réel ne porte ce rôle dans l’essai. Les programmes de mesure tournent sous UID et GID 1000. Le délai de l’épreuve invitée est de 35 secondes. Vérifier aussi que le lanceur termine normalement et que la machine s’est arrêtée.

```sh
python3 -B tests/ola_usb/read.py hot "$SHA" "$ESSAIS/hot.log" --extract "$ESSAIS/hot-traces"
```

Répéter avec `out`, `in`, `deny` et `gate`, en remplaçant `hot` dans les commandes et les noms de fichiers. Chaque image et chaque répertoire extrait demandent un nom libre. L’option `--extract` est facultative. Conserver les journaux avec la version des scripts ayant servi à les produire. Le lecteur compare aussi les empreintes du moteur, des scripts invités, du manifeste et des bibliothèques OLA.

## Lire les preuves

Un premier moteur joue les cues 1, 4, 5, 6, 7, 2, 3. Après coupure et arrêt, un second processus repart désarmé et joue les cues 5, 1, 2, 4, 3 après autorisation. Le spectacle synthétique affecte 256 gradateurs 16 bits aux 512 canaux. Les deux rampes, les paires `7E E7`, `E7 7E`, `11 13`, `0A 0D` et le noir explicite permettent de détecter un découpage prématuré ou une transformation de caractères.

- `captured` compte les messages complets réellement lus sur le dernier PTY. `expected` cumule les envois annoncés par les deux moteurs. Le lecteur exige l’égalité, la correspondance avec l’enregistreur, le bon ordre des paliers et au moins deux répétitions de chaque palier. La durée des commandes influe sur les répétitions. Aucun total fixe de 99 images n’est imposé.
- `events.log` contient les échanges et numéros de génération. `serial.log`, `sink.log` et `cable.log` conservent, selon le parcours, les lectures et écritures en base64 horodatées par l’horloge monotone de l’invité. Le lecteur reconstitue les messages selon la longueur annoncée. `capture.ola`, `olad.log` et `libraries.log` donnent les niveaux, les pilotes actifs et les bibliothèques chargées.
- `startup.log` documente les essais de refus, de verrou et de restauration sans OLA. Le contrôle de mode intervient à l’ouverture et à l’armement. Le test de nouvelle tentative provoque explicitement ce second contrôle.

## Limites

Ces résultats portent sur le protocole série et les programmes Linux ARM64. Ils ne mesurent ni l’énumération USB, ni le pilote VCP d’un ordinateur de spectacle, ni le débit ou le signal électrique DMX, ni la réaction d’un projecteur à une rupture. La coupure seule n’impose pas de noir. Le banc envoie une cue noire avant l’arrêt.

Les bibliothèques libftdi et libusb sont chargées avec OLA, mais les plugins USB, FTDI et Open DMX sont désactivés. Un [Open DMX USB piloté par FTDI](https://docs.openlighting.org/ola/conf/ola-ftdidmx.conf.html), un modèle Mk2, le RDM et le fonctionnement matériel sur chaque système demandent leurs propres essais.
