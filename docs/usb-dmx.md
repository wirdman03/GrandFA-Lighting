# E1 · DMX sur une liaison USB Pro

Le module Rust `lanterne::usb_dmx` sait préparer un univers de 512 canaux et lire les niveaux renvoyés par une interface qui utilise le protocole public **ENTTEC DMX USB Pro 70304**. Le module travaille sur des octets et un objet `std::io::Write` fourni par l’appelant. Il n’énumère aucun port, ne configure aucun pilote et n’ouvre aucune liaison. Le protocole est testé en mémoire et sa [liaison au moteur](#transport-de-la-console) sur pseudo-terminaux isolés.

Le [panneau USB DMX](usb-pupitre.md) choisit, ouvre, arme et ferme une liaison en cours de session. Le témoin local montre les 512 canaux sans ouvrir de port série. Le [terminal binaire](usb-terminal.md) gère temporairement les réglages Unix d’un port choisi au pupitre.

Sur Windows, consulter le [transport COM](usb-windows.md) et les limites des essais sur doubles. Sur Unix, la section transport ci-dessous détaille les prérequis du terminal.

## Périmètre matériel

Sur le 70304, le port physique doit être affecté à un seul sens à la fois. Une réception DMX sur ce port ne constitue donc pas un accusé de réception de la sortie. Le modèle Open DMX USB dispose d’un [profil de sortie distinct](usb-direct.md). Les extensions à deux ports du Mk2 restent à prendre en charge. [ENTTEC, sens de circulation et modèles](https://support.enttec.com/dmx/usbdmx/usbdmx-input-output).

Un constructeur peut annoncer la compatibilité logicielle avec le protocole Pro, comme pour l’ancien [DMXking ultraDMX Micro](https://shop.dmxking.com/ultraDMX-Micro_p_47.html). La compatibilité de chaque variante et de son micrologiciel reste à vérifier sur matériel avant utilisation. Le module ne traite ni la programmation du micrologiciel, ni les réglages persistants, ni le RDM, ni les retours différentiels de type 9.

## Format binaire

L’enveloppe du protocole contient un octet `7E`, un type, la longueur utile sur deux octets de poids faible en premier, le contenu puis `E7`. La longueur utile maximale vaut 600. Les octets `7E` et `E7` peuvent être des niveaux ordinaires dans les données. Seule la longueur annoncée détermine la position de la fin. [API ENTTEC v1.44, enveloppe](https://cdn.enttec.com/pdf/assets/70304/70304_DMX_USB_PRO_API.pdf#page=1).

| Sens | Début du paquet en hexadécimal | Données suivantes | Fin |
|---|---|---|---|
| Sortie complète | `7E 06 01 02 00` | 512 niveaux | `E7` |
| Réception complète valide | `7E 05 02 02 00 00` | 512 niveaux | `E7` |
| Exemple de réception courte | `7E 05 05 00 00 00` | `7E 80 E7` | `E7` |

Le type 6 contient le code de départ et les niveaux. Le type 5 ajoute avant le code de départ un octet d’état qui doit être nul. Tout état d’erreur entraîne le rejet du paquet entier. [API ENTTEC v1.44, messages 7 et 8](https://cdn.enttec.com/pdf/assets/70304/70304_DMX_USB_PRO_API.pdf#page=4). Le module retient le code de départ nul pour les niveaux DMX et ignore les codes alternatifs. [ESTA, ANSI E1.11-2024](https://tsp.esta.org/tsp/documents/docs/ANSI%20E1.11%20-%202024.pdf#page=27).

## Émission

`encode(&frame)` transforme le tableau de 512 niveaux en un tableau de `PACKET_BYTES` octets, soit 518. La sélection de l’univers logique se fait avant l’appel, car cette enveloppe ne transporte aucun numéro d’univers. Une seule instance d’écriture doit piloter un flux à la fois.

`write_frame(&mut destination, &frame)` écrit un message et vide le tampon local. La destination doit gérer son propre délai. Pour les écritures limitées à un octet, le maximum est de 518 appels ayant progressé, huit interruptions tolérées et une vidange. La neuvième interruption, une écriture nulle ou un blocage signalé par `WouldBlock` fait échouer l’appel. Après une erreur, abandonner le flux qui peut déjà contenir un préfixe. Utiliser l’interface progressive pour reprendre une écriture non bloquante.

`Writer::default()` crée une sortie progressive vide.

- `queue(&frame)` conserve la dernière demande jusqu’au premier octet écrit. Une fois un paquet commencé, il reste entier et une seule trame suivante peut attendre. Tout nouvel envoi remplace cette dernière.
- `pump(&mut destination)` effectue au plus une écriture ou une vidange. `Ok(true)` indique une file vide. `Ok(false)` conserve la progression, y compris lors de `WouldBlock` et `Interrupted`. Attendre la prochaine disponibilité de la destination avant de réessayer.
- Une erreur définitive vide la file et interdit toute nouvelle écriture. Après avoir abandonné l’ancien flux, `reset()` permet une nouvelle connexion sans rejouer les valeurs en attente. Il faut soumettre une nouvelle trame.
- `pending()` retourne de zéro à deux paquets. `failed()` indique l’éventuelle cause du blocage. `stats()` conserve les nombres de demandes, de paquets vidés, de paquets écartés, d’octets acceptés, de blocages temporaires, d’interruptions et d’erreurs.

Une vidange locale réussie confirme la remise au transport. Le boîtier cadence sa sortie indépendamment et peut remplacer une donnée avant sa diffusion. [ENTTEC, cadence et mémoire de sortie](https://support.enttec.com/dmx/usbdmx-dmx-usb-pro-70304/dmx-usb-pro-api). Suspendre les écritures ne garantit pas l’extinction des projecteurs. Le comportement de maintien, d’arrêt et de reprise doit être qualifié sur chaque matériel.

## Réception

`Decoder::default()` crée un lecteur à tampon fixe de 605 octets. `feed(fragment, rappel)` accepte des fragments arbitraires. Le rappel reçoit au plus 512 octets de niveaux, dans l’ordre réel des canaux, sans état, code de départ ni remplissage. Un message limité à son état et à son code de départ livre une tranche vide. L’appel retourne le nombre de messages livrés.

Exemple de lecture en deux fragments, avec des valeurs égales aux deux délimiteurs.

```rust
use lanterne::usb_dmx::Decoder;

let mut lecteur = Decoder::default();
assert_eq!(lecteur.feed(&[0x7e, 5, 5], |_| unreachable!()), 0);
let fin = [0, 0, 0, 0x7e, 0x80, 0xe7, 0xe7];
assert_eq!(lecteur.feed(&fin, |niveaux| {
    assert_eq!(niveaux, [0x7e, 0x80, 0xe7]);
}), 1);
```

Une longueur supérieure à 600 ou une fin incorrecte relance la recherche d’un début possible dans les octets déjà reçus. Plusieurs `7E` consécutifs à la place du début et du type sont traités comme un seul début, car `7E` ne désigne aucun type du protocole pris en charge. Les messages complets d’autres types et les paquets signalés corrompus sont consommés en entier. Un motif de paquet à l’intérieur de leurs données ne déclenche aucun rappel.

Une longueur plausible devant un paquet tronqué peut retarder la reconnaissance du paquet suivant. `finish(rappel)` permet de rechercher une fin exploitable dans un enregistrement terminé. Comme le contenu d’un paquet interrompu peut lui-même ressembler à une trame, réserver cette récupération à l’analyse des enregistrements. Pour une déconnexion en direct, `reset()` écarte le fragment sans rappel. Ne pas appeler `finish` entre deux lectures normales. `buffered()` donne la taille du fragment en attente. Le protocole série n’ajoute pas de contrôle d’intégrité permettant de reconnaître toute altération de niveaux.

Les compteurs de `stats()` enregistrent les trames livrées, les octets de bruit, les tailles invalides, les mauvaises fins, les messages tronqués, les autres types, les états d’erreur et les codes de départ alternatifs. Les compteurs de réception comme d’émission sont saturants et conservés par `reset()`.

## Options libres étudiées

Le module utilise exclusivement la bibliothèque standard de Rust. Aucun code, pilote ou service de ces projets n’est embarqué.

| Projet et source | Usage envisageable | Licence annoncée |
|---|---|---|
| [serialport-rs](https://github.com/serialport/serialport-rs#licensing) | Accès série multiplateforme en Rust | MPL 2.0 |
| [libserialport](https://sigrok.org/wiki/Libserialport) | Accès série multiplateforme en C | LGPL 3 ou ultérieure |
| [Open Lighting Architecture](https://docs.openlighting.org/ola/doc/latest/#licensing) | Accès à plusieurs modèles USB via une passerelle | LGPL pour le socle et le client C++, GPL pour le démon olad |

Toute intégration future devra examiner la version retenue, ses dépendances et son mode de distribution.

## Vérifications reproductibles

```sh
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked --test usb_dmx
cargo clippy --offline --locked --test usb_dmx -- -D warnings
```

Les essais couvrent les 513 nombres possibles de niveaux reçus, toutes les découpes en deux d’un paquet complet, les lectures octet par octet, le bruit, les marqueurs imbriqués, les états d’erreur et les ruptures. En sortie, ils contrôlent les adresses 1 et 512 sur l’univers 32 768 du moteur, chaque position d’écriture partielle et une saturation de 20 003 demandes. Ces contrôles ne mesurent ni le signal électrique DMX, ni la cadence d’une interface physique.

## Transport de la console

Le moteur sans option démarre avec `USB STATUS mode=NONE armed=false`. Le chargement d’un spectacle ne choisit jamais de port. Le processus en ligne de commande accepte au démarrage **une seule** des options `--dmx-pro-rx chemin` ou `--dmx-pro-tx chemin`. Le chemin doit désigner directement un terminal préconfiguré en mode binaire sous /dev. Les fichiers ordinaires, les liens symboliques et les chemins non canoniques sont refusés. Une option de démarrage donne accès au terminal mais la liaison reste désarmée. Cette interface est prévue sur macOS et Linux x86-64 et arm64, vérifiée sur pseudo-terminaux macOS et Linux ARM64 virtualisé. Pour ces deux options Unix, le réglage du pilote, du débit et du mode binaire reste extérieur au moteur. Lanterne prend un [verrou coopératif et vérifie le mode](usb-terminal.md#ouverture-en-ligne-de-commande) à l’ouverture, puis contrôle à nouveau le même terminal à chaque armement. Le pupitre peut aussi préparer temporairement le port avec `USBLINK`. Pour le retour d’utilisation sur matériel, voir [le premier branchement](usb-pupitre.md#univers-sans-appareil). Les mesures du banc restent virtuelles.

| Commande | Effet |
|---|---|
| `USB STATUS` | Indique la direction disponible, l’armement, la source, l’univers et les compteurs. |
| `USB ARM OUT 1` | Affecte l’univers déjà patché 1 au terminal de sortie déclaré au lancement. |
| `ROUTE 1 DIM USB 4 8 511 130 HOLD 250` | Prépare une délégation pour le DIM du projecteur 1 avec la source logique 4 et les données entrantes de l’univers 8 à partir du canal 511. Un DIM fin utilise aussi le 512. |
| `USB ARM IN 4 8` | Vide le tampon antérieur à l’armement et associe cette entrée à une route existante. |
| `REARM 1 DIM USB 4` | Autorise à nouveau la route après expiration. |
| `USB OFF` | Désarme la liaison. Aucune trame de noir automatique. |

Les commandes USB sont transitoires. Seule la déclaration de route est conservée. La réception respecte les mêmes règles de priorité, de maintien et de repli que les autres sources externes. Une trame courte ne modifie pas un attribut dont un des deux octets manque. Après désarmement, le dernier échantillon valide garde sa durée de maintien et son fondu de retour. Une liaison bloquée pendant au moins 100 ms, déconnectée ou interrompue en cours d’écriture est retirée. Pour un port fixé au démarrage, lancer un nouveau processus puis réarmer explicitement. Pour un port choisi au pupitre, le fermer et refaire la sélection avant tout nouvel armement. L’arrêt de l’émission ne garantit pas l’extinction du matériel ni le comportement d’un tampon résiduel.

`python3 -B tests/usb_port.py` crée ses propres paires de pseudo-terminaux temporaires. Le test a contrôlé trois fois le refus d’un fichier ordinaire, le désarmement au chargement, les octets fins non contigus, la saturation de l’écriture, le retour après perte du signal, le refus d’une trame courte et le réarmement. Il ne recherche et ne sollicite aucun port réel.

Le port série utilise l’indicateur de refus des liens symboliques propre à chaque architecture. Sur Linux arm64, le bit 15 défini dans [l’en-tête arm64 du noyau](https://github.com/torvalds/linux/blob/master/arch/arm64/include/uapi/asm/fcntl.h) remplace le bit 17 de [l’en-tête générique](https://github.com/torvalds/linux/blob/master/include/uapi/asm-generic/fcntl.h). Le moteur vérifie également le type et l’identité du fichier avant et après ouverture.
