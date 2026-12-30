# Deux univers OLA, arrêt et reprise

Ce banc facultatif sépare trois observations. Une valeur peut rester lisible en mémoire alors que la source s’est arrêtée. Le greffon série peut envoyer les 512 niveaux à une interface USB Pro simulée. Pour savoir ce que reçoit réellement un projecteur, il faut ensuite qualifier le boîtier et la ligne physique.

**Résultat de référence.** Sur Linux ARM64, les trames de chaque ligne retrouvent leur ordre et leur contenu après réarmement. Pendant la coupure, OLA répond avec l’ancienne image et les deux témoins de flux de la ligne arrêtée restent silencieux. Le premier noir reçu vient d’une cue demandée explicitement. Une coupure seule ne garantit aucun noir.

## Ce que vérifient les trois profils

- `ftdi` démarre exclusivement le greffon FTDI d’OLA, avec une consigne de 40 Hz. L’énumération doit compter zéro appareil pour les deux identifiants produit 24577 et 24593. Le contrôle échoue si OLA expose un port. Le moteur est identifié dans l’image et reste arrêté dans ce profil.
- `split` coupe chaque sortie à tour de rôle, change la cue, retire puis réaffecte sa sortie série dans OLA. Pendant cette interruption, le lecteur demande deux fois l’image de l’univers par [GetDmx](https://github.com/OpenLightingProject/ola/blob/0.10.9/common/protocol/Ola.proto#L395-L397), à au moins 90 ms d’intervalle. Les valeurs conservées sont `7E E7` sur la première ligne et `E7 7E` sur la seconde, répétées 256 fois. Un enregistreur qui s’abonne à ce moment doit sauver zéro trame. La demande série de type 8 lors du retrait est vérifiée séparément. Après refus d’un armement avec l’ancienne révision, le bon armement remet la ligne en service. Le premier paquet, le premier message de type 6 et la troisième consultation de l’image doivent tous donner 512 zéros. L’autre ligne continue d’émettre pendant l’intervention.
- `sync` exerce [l’entrée ArtSync passive](artsync.md) avec des données synthétiques sur U11 et U12. Quatre routes 16 bits modifient les deux premiers et les deux derniers octets de chaque rampe. Le banc alterne les ordres d’arrivée, sépare deux demi-images par des repères, répète un repère vide puis coupe l’entrée avec une demi-image en attente. Après réarmement, un repère seul est écarté. Un ArtDmx frais du même émetteur suivi d’un repère rétablit le mode synchronisé. Trois groupes complets sont appliqués sur les deux générations et trois incomplets sont écartés, en plus de la collecte retirée par la coupure. Les sorties ArtDmx continuent et le lecteur exige les mêmes changements au même rang sur les deux univers. Lanterne n’émet aucun repère ArtSync.

Avant le premier repère de chaque génération, les trames d’amorçage reproduisent les niveaux déjà actifs. Elles peuvent être appliquées en direct ou retirées de la file au premier repère. Le lecteur rapproche les compteurs de ces deux cas et exige toujours les trois groupes complets.

Les deux derniers profils utilisent les vrais programmes Lanterne, OLA 0.10.9, ArtNet, Serial USB et deux instances de `ola_recorder`. Dans chaque invité jetable, un relais local horodate les ArtDmx et les transmet sans changer leur contenu. Deux pseudo-terminaux indépendants simulent les interfaces [USB Pro](ola-usb.md).

| Lanterne | Adresse Art-Net | Univers OLA | Numéro simulé | Récepteur |
|---|---|---|---|---|
| U1 | `0:0:0` | 16 | 87654321 | PTY 0 |
| U2 | `0:0:1` | 1 | 87654322 | PTY 1 |

## Rejouer hors ligne

Utiliser les [prérequis du banc USB Pro](ola-usb.md#rejouer-hors-ligne), Python 3.10 ou ultérieur, un moteur Linux ARM64 GNU, son SHA-256 et les 37 archives Debian vérifiées par le manifeste commun. Les scripts réutilisent l’assembleur et les lecteurs du dépôt. Aucune installation, aucun lancement automatique de machine et aucun téléchargement.

Depuis la racine du dépôt, définir `MOTEUR`, `SHA`, `PAQUETS` et `ESSAIS`. Choisir successivement `ftdi`, `split` et `sync`. Chaque image demande un nom libre.

```sh
CAS=split
python3 -B tests/ola_multiline/image.py "$CAS" "$MOTEUR" "$SHA" "$ESSAIS/$CAS.cpio.gz" --debs "$PAQUETS"
```

Démarrer uniquement une machine jetable par image. Le noyau de référence Debian `6.12.117+deb13-cloud-arm64` a le support USB désactivé. Utiliser deux processeurs virtuels au maximum, 1 536 Mio de RAM, une source d’entropie et une console virtio vers `$ESSAIS/$CAS.log`. La ligne de démarrage est `console=hvc0 loglevel=4 panic=1 quiet rdinit=/init`. Ne connecter ni disque, ni dossier partagé, ni réseau, ni port matériel. Vérifier l’arrêt normal de l’invité. Le délai interne est de 35 secondes. Seuls `guest.py` et `multi.py` orchestrent les essais et ils sont réservés à l’image. Les processus de mesure fonctionnent sans privilèges. La boucle locale de l’invité est leur seule interface.

```sh
python3 -B tests/ola_multiline/audit.py "$CAS" "$SHA" "$ESSAIS/$CAS.log" --extract "$ESSAIS/$CAS-traces"
```

L’extraction facultative exige un dossier inexistant. Conserver les scripts et les consoles ensemble. Après les trois profils, vérifier que les mesures modifiées en mémoire sont refusées.

```sh
python3 -B tests/ola_multiline/refusals.py "$SHA" "$ESSAIS/ftdi.log" "$ESSAIS/split.log" "$ESSAIS/sync.log"
```

## Lire les résultats

- `wire.log` conserve chaque datagramme complet avec l’heure monotone, le port source, celui du relais et celui d’OLA. `feed.log` conserve aussi les stimuli de l’entrée du profil synchronisé. `events.log` donne les commandes, réponses, révisions et compteurs par génération.
- `capture16.ola` et `capture1.ola` donnent les niveaux reçus par OLA. `serial.log` et `sink.log` enregistrent chaque lecture et écriture des PTY. Le lecteur vérifie les identités, les délimiteurs, les longueurs, le code de départ nul et les 512 niveaux de chaque message. Les fichiers `get*` et `snapshot*` séparent l’image consultée des nouvelles trames reçues pendant la coupure.
- `gap_ms` mesure l’intervalle entre les deux paquets qui encadrent la coupure volontaire. `peer` compte les trames reçues sur l’autre PTY pendant le changement d’affectation et l’observation tardive. `max_relay_to_pty_us` va de l’envoi du relais vers OLA jusqu’à la lecture qui termine le message sur le PTY. `max_pty_gap_us` compare les deux lectures de même rang. Ces durées incluent les files logicielles et le réveil des lecteurs. Le nombre de répétitions varie, les compteurs d’envoi et les deux observations indépendantes doivent concorder.

## Limite Open DMX USB

Le [greffon FTDI](https://docs.openlighting.org/ola/conf/ola-ftdidmx.conf.html) crée ses sorties après [détection des appareils](https://github.com/OpenLightingProject/ola/blob/0.10.9/plugins/ftdidmx/FtdiDmxPlugin.cpp#L61-L73). La version étudiée utilise une [interface concrète](https://github.com/OpenLightingProject/ola/blob/0.10.9/plugins/ftdidmx/FtdiWidget.h#L173-L227). Son [script de construction](https://github.com/OpenLightingProject/ola/blob/0.10.9/plugins/ftdidmx/Makefile.mk) ne fournit pas de double d’enregistrement. [libftdi 1.5](https://www.intra2net.com/en/developer/libftdi/documentation/ftdi_8c_source.html#l01588) exige un appareil ouvert pour transférer les octets via libusb. Les [tests libusb avec umockdev](https://github.com/libusb/libusb/blob/v1.0.28/tests/umockdev.c) utilisent une [interception des accès système](https://github.com/martinpitt/umockdev#readme) exclue ici.

D’après [le code du greffon](https://github.com/OpenLightingProject/ola/blob/0.10.9/plugins/ftdidmx/FtdiWidget.cpp#L318-L341), une image complète devrait donner 513 octets avec le code de départ. Le [travailleur FTDI](https://github.com/OpenLightingProject/ola/blob/0.10.9/plugins/ftdidmx/FtdiDmxThread.cpp#L64-L147) peut répéter son dernier tampon. Selon la précision d’attente disponible, il demande [110 µs de BREAK et 16 µs après le BREAK](https://github.com/OpenLightingProject/ola/blob/0.10.9/plugins/ftdidmx/FtdiDmxThread.h#L54-L56). Ce profil n’a aucune sortie. Le [banc distinct avec bus virtuel](ola-ftdi.md) observe ensuite les requêtes FTDI et les octets. Le contrôle du débit de 250 000 bit/s en 8N2, des pauses réelles, de la liaison RS-485 et du comportement du projecteur exige le matériel et une mesure de ligne.

Les sources consultées déclarent [GPL 2 ou ultérieure pour ce greffon](https://github.com/OpenLightingProject/ola/blob/0.10.9/plugins/ftdidmx/FtdiWidget.cpp#L1-L4), [LGPL 2.1 pour libftdi](https://www.intra2net.com/en/developer/libftdi/documentation/ftdi_8c_source.html#l00007) et [LGPL 2.1 ou ultérieure pour libusb](https://github.com/libusb/libusb/blob/v1.0.28/libusb/core.c#L7-L10). La recette fournit uniquement nos scripts et utilise les paquets locaux du banc.

## Vérification de la sortie

| Profil | U1 | U2 | Autre observation |
|---|---:|---:|---|
| Coupures alternées | 72 | 73 | 16 messages sur la ligne restée active à chaque intervention |
| Entrée ArtSync | 58 | 58 | 58 paires, trois groupes incomplets écartés et un repère ancien refusé |

Les deux lignes ont repris sur une première image noire. Pendant les interruptions, les deux lectures de la dernière image mémorisée sur chaque sortie ont renvoyé les niveaux précédents. L’enregistreur démarré pendant le silence est resté vide. Le greffon FTDI n’a vu aucun appareil. Les 23 modifications intentionnelles des relevés ont toutes été rejetées.
