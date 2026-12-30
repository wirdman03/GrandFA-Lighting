# Sortie directe de type Open DMX USB

Le panneau **F2 → Connector Configuration → USB DMX** offre deux profils.
Le choix indique le protocole à employer. Lanterne démarre, programme et
restitue avec ou sans boîtier, sans compte et sans nœud de déverrouillage.

| Profil | À quoi le relier | Rôle de l’ordinateur |
|---|---|---|
| **USB Pro** | Boîtier compatible avec le [protocole Pro](usb-dmx.md) | Transférer des paquets au boîtier ou recevoir son entrée. Le boîtier produit lui-même sa cadence DMX. |
| **Open DMX** | Port série virtuel acceptant le 250 000 bit/s, le mode 8N2 et la commande de BREAK | Générer les signaux de synchronisation et transmettre directement un univers en sortie. |
| **Simulation locale** | Aucun équipement | Exécuter le profil choisi en mémoire. Afficher les 512 canaux du dernier envoi simulé. |

L’[Open DMX USB 70303](https://cdn.enttec.com/pdf/assets/70303/70303_OPEN_DMX_USB_DATASHEET.pdf)
est une référence de conception. Le [comparatif ENTTEC](https://support.enttec.com/dmx/usbdmx/usbdmx-compare-enttecs-dmx-usb-devices)
distingue les boîtiers à mémoire et ceux dont le rythme dépend de l’hôte.
L’identification par un nom de port ne confirme ni le protocole ni la présence
d’un étage de sortie DMX électrique. Aucun adaptateur physique n’est qualifié
par les essais ci-dessous.

## Prendre en main la simulation

1. Dans un spectacle local neuf et sans autre transport actif, saisir
   `PATCH 1 1 1 DIM=1+512`, `SELECT 1`, puis `SET DIM 32487`.
2. Dans **USB DMX**, choisir **Open DMX**, **Simulation locale**, univers 1,
   puis **Simuler cet univers**. La confirmation doit mentionner la simulation.
3. Vérifier les valeurs en cliquant sur les cases du
   moniteur. Le code de départ zéro est inclus dans les 513 octets. La case 1
   vaut 126 et la case 512 vaut 231. Le profil Pro aurait envoyé un paquet
   de 518 octets contenant les mêmes 512 valeurs.
4. **Couper USB** interrompt les envois et retire l’échantillon. **Quitter la
   simulation** libère l’emplacement. Chaque nouveau départ demande une action.

## Choisir un port de sortie

Lors d’une recette de terrain autorisée, identifier d’abord le modèle et son
pilote. Sélectionner **Open DMX** puis **Rechercher les ports**. La liste se
limite aux [noms admissibles](usb-pupitre.md#raccorder-un-boîtier-compatible)
du système. Une autre application, y compris une passerelle OLA, doit libérer
le port avant son utilisation. Les verrous Unix exigent la coopération des
autres logiciels.

**Ouvrir le port** présente le nom complet dans la zone du moniteur. Annuler
en cas de doute. Une fenêtre trop petite empêche la confirmation. L’ouverture
configure le port et peut modifier les lignes de contrôle. La transmission de
données commence seulement après le choix de l’univers et **Armer la liaison**.
Un changement de spectacle, de port ou de connexion impose une nouvelle lecture.

Pour éteindre les projecteurs, activer un état de noir adapté à leur profil
et vérifier son effet avant d’arrêter le flux. **Couper USB** arrête la ligne.
Une perte de signal peut laisser les derniers niveaux actifs. Fermer la fenêtre
conserve la liaison. Le bouton de coupure reste accessible au pupitre.
Une fermeture du port tente de restaurer les réglages série. Après un défaut
de restauration, contrôler les réglages dans le système avant tout autre usage.

En cas d’incompatibilité du pilote, une [passerelle OLA](passerelle-ola.md)
peut prendre en charge l’interface. Cette configuration utilise une sortie
Art-Net distincte. La coupure s’effectue alors dans **DMX réseau** et le
[dernier niveau peut persister](ola-ftdi.md).

## Cadence et compteurs

Le [pilote Rust](../src/serial/direct.rs) utilise sa propre tâche. Le rendu
dépose une seule image récente sans attendre le pilote. Une nouvelle image
peut remplacer celle qui n’a pas encore commencé. Le pilote n’envoie aucune
rafale de rattrapage. Il ne rediffuse pas non plus un ancien échantillon
pendant une interruption du moteur. Une image âgée d’au moins 100 ms est
écartée avant de commencer une écriture.

Le [format DMX512](https://ww1.microchip.com/downloads/en/appnotes/00001659a.pdf#page=4)
utilise ici un code de départ nul et 512 octets, chacun transmis sur onze
temps de bit. Sans le BREAK et le marquage, l’ensemble occupe 22,572 ms à
250 000 bit/s. Lanterne demande un BREAK d’au moins 180 µs puis un marquage
d’au moins 24 µs. Le pilote borne les départs à un toutes les 33 ms au mieux,
soit environ 30 images par seconde. Il attend aussi la file de sortie déclarée
vide et réserve 25 ms supplémentaires pour le transfert. Un pilote qui attend
déjà la transmission effective peut réduire la cadence.

| Compteur | Interprétation en sortie directe |
|---|---|
| Envoyées ou Simulées | Images de 513 octets acceptées en totalité par le pilote ou par le témoin en mémoire |
| Remplacées | Images de rendu écartées avant transmission, y compris lors d’un arrêt ou d’un retard |
| Blocages | Attentes d’écriture temporaires ou interruptions d’appel |
| Défaut | Profil modifié, transfert impossible, pilote interrompu ou dépassement du budget de transmission |

Il est normal de compter des remplacements quand le moteur calcule 40 images
par seconde pour une liaison plus lente. Les compteurs ne mesurent ni le
signal de ligne ni la réponse des appareils. Une transition plus brève que
l’intervalle entre deux envois peut rester invisible sur cette liaison.

Le retrait révoque immédiatement les images en attente. Si un BREAK est
commencé, la tâche tente de le relâcher. Les octets d’une image déjà engagée
sont terminés avant le reçu de coupure, ou un défaut est signalé. Le délai
de 100 ms est contrôlé entre appels et ne borne pas une fonction système qui
ne rendrait pas la main. Le rendu reste indépendant. Une liaison en défaut
doit être fermée et choisie de nouveau.

## Portée par plateforme

- **Linux ARM64 et x86-64.** Le [module Unix](../src/serial/tty/direct.rs)
  demande le débit avec [termios2 et BOTHER](https://github.com/torvalds/linux/blob/v6.12/include/uapi/asm-generic/termbits.h).
  Il contrôle les deux débits, le format, les lignes du modem et la file avant
  le premier envoi. L’[implémentation du noyau](https://github.com/torvalds/linux/blob/v6.12/drivers/tty/tty_io.c)
  peut accepter une demande de BREAK sans pilote capable de la traduire.
- **macOS.** Le même module configure le format et demande 250 000 bit/s
  via `IOSSIOSPEED`. Le débit visible dans termios peut rester celui présent
  avant la demande. Les pseudo-terminaux valident les garde-fous et la
  restitution des réglages. Seule une mesure distincte peut confirmer le débit.
- **Windows x64.** Le [module COM](../src/serial/windows/direct.rs) vérifie le
  mappage, le profil et les délais relus sur le descripteur exclusif. Il utilise
  [SetCommBreak](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-setcommbreak)
  et [ClearCommBreak](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-clearcommbreak).
  Le champ [cbOutQue](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-comstat)
  vaut zéro en écriture synchrone. La garde temporelle indépendante reste
  nécessaire. Les essais sur doubles ne qualifient aucun pilote Windows.

## Reproduire le banc

Les [essais déterministes](../src/serial/direct/tests.rs) couvrent toutes les
tailles de fragment de 1 à 513, les écritures courtes, les défauts de ligne,
les données périmées, la saturation et la révocation pendant le transfert.
Le parcours en mémoire vérifie aussi le nouveau
patch, le rappel d’un spectacle et la séparation des profils. Exécuter les
[contrôles du pupitre](usb-pupitre.md#vérifications-reproductibles), puis
le banc FTDI virtuel pour une mesure au
niveau des requêtes USB. L’invité utilise le pilote Linux `ftdi_sio` et
un périphérique émulé. Aucune mesure électrique ou lumineuse n’en résulte.
