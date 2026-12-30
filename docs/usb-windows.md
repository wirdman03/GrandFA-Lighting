# USB DMX Pro sur Windows

Lanterne peut utiliser un port COM local pour une interface au protocole [DMX USB Pro](usb-dmx.md). Le [panneau USB DMX](usb-pupitre.md) permet de choisir le port et la direction en cours de session. Les options ci-dessous servent à fixer le port au lancement en ligne de commande. Les deux méthodes demandent un armement distinct. Le spectacle ne conserve ni le nom du port ni l'armement.

**État de la qualification**. Les tests du pilote utilisent des doubles en mémoire. Le code d'appel à Windows a passé les contrôles croisés GNU et MSVC en 64 bits. Aucun port matériel n'a été listé, ouvert ou modifié pendant ces vérifications. Le fonctionnement avec le pilote Windows et l'interface physique reste à vérifier.

## Choisir le port et la direction

Sans option, `USB STATUS` indique `mode=NONE armed=false`. Aucune recherche de périphérique n'a lieu. Avant une utilisation réelle, identifier le port de l'interface déjà installée et prévoir un accès exclusif. Lanterne n'installe pas de pilote et ne change pas le numéro de port. [ENTTEC, identification du port USB série](https://cdn.enttec.com/pdf/assets/70304/70304_DMX_USB_PRO_USER_MANUAL.pdf#page=5).

| Direction | Syntaxe de lancement | État de départ |
| --- | --- | --- |
| Réception | `lanterne.exe --dmx-pro-rx COMn` | `mode=IN armed=false` |
| Émission | `lanterne.exe --dmx-pro-tx COMn` | `mode=OUT armed=false` |

Remplacer `COMn` par le seul nom du port choisi. Lanterne accepte les noms canoniques de `COM1` à `COM4096`, en majuscules, sans zéro initial, suffixe, chemin ni espace. Il s'agit de la limite de saisie de ce profil. Un port occupé, non reconnu, redirigé vers un chemin ou impossible à configurer fait échouer le lancement. Le programme n'essaie aucun autre port.

Le choix au lancement ouvre et configure effectivement la ressource série. Aucune trame USB Pro n'est émise à ce stade. Le pilote du système peut néanmoins modifier les lignes de contrôle lors de l'ouverture. Le modèle ENTTEC 70304 n'utilise qu'un sens à la fois. Pour une option de lancement, changer de port ou de sens demande de fermer normalement le processus puis de sélectionner à nouveau l'interface. Dans le panneau, couper puis fermer le port avant de choisir à nouveau.

### Émission

Préparer un univers contenant au moins un projecteur. Pour l'univers 1, `USB ARM OUT 1` autorise l'envoi de son rendu courant. Dès l'armement, les projecteurs raccordés peuvent réagir. `USB OFF` retire l'autorisation et purge les données locales en attente pour cette direction. Si l'univers disparaît du rendu, le port se désarme.

La coupure ne produit aucune trame automatique de noir. Un boîtier peut continuer à émettre les derniers niveaux reçus. Pour une extinction voulue, appliquer les niveaux appropriés avant la coupure et contrôler le résultat sur l'installation. [ENTTEC, cadence et mémoire de sortie](https://support.enttec.com/dmx/usbdmx-dmx-usb-pro-70304/dmx-usb-pro-api).

### Réception

Créer d'abord une [route USB](routes.md). Par exemple, sur un spectacle vide, ces commandes préparent un gradateur 16 bits et délèguent sa valeur à la source logique 4 sur les canaux 511 et 512 de l'univers d'entrée 8.

```text
PATCH 1 1 1 DIM16
ROUTE 1 DIM USB 4 8 511 130 HOLD 250
USB STATUS
```

`USB ARM IN 4 8` associe la liaison ouverte à cette route après purge des données antérieures. L'univers et la source sont des références locales. Le paquet du boîtier n'envoie ni identifiant d'univers ni numéro de source. Une trame courte qui s'arrête au canal 511 ne peut pas modifier cette valeur 16 bits.

La suppression de la dernière route correspondante désarme l'entrée. Après perte, `REARM 1 DIM USB 4` réarme la route du spectacle. Ce geste n'ouvre aucun port. Après une commande `USB OFF`, un nouvel armement du transport reste nécessaire. Le dernier échantillon reçu conserve ses règles de maintien et de fondu.

## Lire l'état et réagir aux défauts

`USB` et `USB STATUS` donnent le même relevé. Le numéro de source vaut zéro pour une sortie. La source et l'univers valent zéro lorsque la liaison est désarmée.

```text
OK USB STATUS mode=NONE armed=false source=0 universe=0 fault=- sent=0 dropped=0 blocked=0 received=0 applied=0 ignored=0 invalid=0
```

- `sent` compte les paquets complets remis au pilote. `dropped` comptabilise les images remplacées, trop anciennes ou retirées avec la file. `blocked` indique le nombre d'écritures qui ont dû attendre une nouvelle occasion.
- `received` compte les trames DMX valides à code de départ nul. `applied` et `ignored` distinguent les trames remises au moteur ayant ou non actualisé une route. `invalid` cumule les longueurs invalides, mauvaises fins, statuts d'erreur, codes de départ non pris en charge et fragments abandonnés.
- `fault=-` indique l'absence de défaut de transport signalé. `READ` ou `WRITE` signale un échec série dans la direction sélectionnée. `STALL` indique une écriture qui n'a pas terminé son paquet dans le délai. `INTERRUPTED` signifie qu'un préfixe a pu atteindre l'interface avant coupure. `DRIVER` signale une défaillance interne du fil série ou de sa communication.
- Un défaut terminal interdit toute reprise sur le flux incertain. Contrôler la liaison, fermer le processus puis le relancer avec la sélection explicite. Une coupure normale entre deux paquets permet un nouvel armement dans le même processus.

## Fonctionnement du transport

**Sélection locale.** L'API Win32 est appelée uniquement sur Windows, hors compilation de test. `QueryDosDeviceW` reçoit toujours le nom COM demandé. Lanterne retient la cible courante directe dans l'espace `\Device\`, vérifie sa stabilité après ouverture et la revérifie avant armement. Le programme construit lui-même le préfixe de périphérique local. `CreateFileW` utilise `OPEN_EXISTING`, le partage nul, un modèle nul et un handle synchrone non héritable. Le contrôle du type caractère est complété par les opérations propres aux communications série. Ces vérifications ne prouvent ni le modèle ni le numéro de série physique d'une interface. [Mappages DOS](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-querydosdevicew), [ouverture d'une ressource série](https://learn.microsoft.com/en-us/windows/win32/devio/communications-resource-handles), [CreateFileW](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew) et [GetFileType](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-getfiletype).

**Réglages réversibles.** La configuration de départ est lue avant toute modification. Le profil applique huit bits, sans parité, un bit d'arrêt, un transfert binaire et aucun contrôle de flux matériel ou logiciel. Le débit initial et les états statiques DTR et RTS sont conservés. Le débit du port virtuel ne règle pas la vitesse USB du 70304. [API ENTTEC v1.44](https://cdn.enttec.com/pdf/assets/70304/70304_DMX_USB_PRO_API.pdf#page=1), [structure DCB](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-dcb), [GetCommState](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-getcommstate) et [SetCommState](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-setcommstate).

**Délais.** La lecture demande uniquement les octets immédiatement disponibles. Avec `ReadIntervalTimeout=MAXDWORD` et les deux autres délais de lecture nuls, zéro octet peut simplement indiquer une file vide. La limite d'une écriture synchrone demandée au pilote est de 20 ms. Le transport abandonne un paquet encore bloqué après 100 ms, au premier contrôle disponible. [COMMTIMEOUTS](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-commtimeouts), [GetCommTimeouts](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-getcommtimeouts) et [SetCommTimeouts](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-setcommtimeouts).

**Fermeture.** Les valeurs appliquées sont relues à l'ouverture. Même un échec pendant la configuration déclenche les tentatives de restauration des groupes déjà touchés. Les délais et le DCB sont restaurés indépendamment. Une restauration incomplète est signalée sur la sortie d'erreur. Le handle appartient à un unique `File` Rust, qui le ferme en fin de vie. Un débranchement, un pilote qui ne répond plus ou l'arrêt forcé du processus peut empêcher une restauration complète. [Réglages hérités d'une ouverture à l'autre](https://learn.microsoft.com/en-us/windows/win32/devio/modification-of-communications-resource-settings).


**Rendu.** Le fil série est le seul propriétaire de l'interface pendant la conduite. Il lit au plus quatre fragments de 4 096 octets par passage et garde jusqu'à 16 trames reçues. Un paquet vieux d'au moins 100 ms est écarté au rendu. En sortie, le rendu propose l'image courante sans attendre de verrou occupé. Le fil termine un paquet commencé et ne conserve que la proposition suivante la plus récente. Les dates sont locales à la lecture et à la soumission.

**Armement et coupure.** Chaque armement reçoit une nouvelle génération. Le moteur peut retirer immédiatement une génération sans bloquer le rendu. Le fil série répond aux commandes explicites après traitement des opérations de purge et de changement d'état. Les commandes abandonnées reçoivent une erreur, y compris si le fil quitte avec une réponse encore en attente. Un paquet non commencé est supprimé. Un paquet dont les 518 octets ont déjà été remis peut terminer son contrôle local. Si seuls 1 à 517 octets ont été acceptés, le port est retiré. Ces garanties ne permettent pas de rappeler les octets déjà reçus par le boîtier.

**Erreurs de ligne.** Le transport contrôle les erreurs de communication et utilise une purge limitée à la direction choisie. Il évite `FlushFileBuffers` sur le port COM, car cette fonction ne respecte pas les délais d'écriture. Un pilote système défaillant peut malgré tout retarder l'arrêt du fil. Les limites de temps ne constituent pas une garantie temps réel de Windows. [ClearCommError](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-clearcommerror) et [PurgeComm](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-purgecomm).

**Interface Win32.** Le module n'ajoute aucune dépendance logicielle. Les appels `extern "system"` ciblent `kernel32`. Les structures `repr(C)`, de 28 et 20 octets, bénéficient d'assertions de compilation sur les tailles, les alignements utiles et les positions des champs. Les appels synchrones reçoivent des tableaux UTF-16 terminés par zéro, des structures initialisées et des pointeurs valides pour la durée de chaque appel. Aucune opération asynchrone Win32 ne conserve de pointeur vers un tampon Rust.
