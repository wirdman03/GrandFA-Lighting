# Télécommandes OSC et horloge ArtTimeCode en unicast

Lanterne peut recevoir les gestes d'une surface OSC par UDP et suivre un flux ArtTimeCode désigné. Au démarrage, les huit lignes sont vides. Aucune adresse n'est ouverte par défaut. Une ligne ne commence à recevoir qu'après configuration puis armement explicite.

**Pour couper ces liaisons**, utiliser `SOCKET OFF`. Cette commande ferme les sockets et oublie les lignes, même sans avoir lu leur état. Elle concerne OSC et ArtTimeCode. Les [flux DMX réseau](net-dmx.md), le [MIDI](midi-hub.md) et la [passerelle MadMapper](madmapper.md) ont leurs propres réglages.

## Préparer la commande d'une cue

1. Créer une liaison [`REMOTE`](remote.md) dans le spectacle. Par exemple, si la cue 1 de la séquence 1 existe, `REMOTE BIND 1 42 OSC 2F476F B GO 1:1` associe l'adresse littérale `/Go` de la source 42 à cette cue. Le `B` attend un booléen.
2. Déclarer une ligne `OSC` ayant la même source 42. L'adresse locale appartient à l'ordinateur de Lanterne. Le pair est l'adresse et le port d'émission de la surface, qui serviront aussi à recevoir les retours d'état explicites.
3. Consulter `SOCKET STATUS`, contrôler les adresses, puis armer la ligne. Dès cet instant un paquet valide peut lancer une action du spectacle. Un geste bien formé sans affectation correspondante apparaît dans les refus du moteur.
4. Un appui `,T` puis un relâchement `,F` à `/Go` déclenchent la cue et réarment le bouton. Vérifier l'état de la commande avec `REMOTE STATE 1`. Un appui prolongé ne relance pas la même action.
5. Pour renvoyer l'état, consulter `SOCKET BINDINGS` puis demander `SOCKET SEND` avec les révisions actuelles du transport et du spectacle, le numéro de liaison et sa source. Consulter l'état ou recevoir un geste n'envoie rien.

Une liaison `REMOTE BIND` appartient au spectacle. Les adresses réseau, les profils d'armement, les gestes et les commandes `SOCKET` restent temporaires. La configuration réseau n'est pas rétablie par une annulation. La libération d'une source OSC n'agit pas sur les touches d'une source MIDI portant le même numéro.

## Exemple sans ouverture de port

Ce dialogue suppose un moteur neuf et utilise des adresses de documentation. Il prépare deux lignes désarmées puis les retire. Il ne demande ni armement ni envoi.

```text
SOCKET STATUS 41
SOCKET CONFIG 0 1 OSC 42 192.0.2.1/24:40001 192.0.2.2:40002
SOCKET CONFIG 1 2 ART 43 192.0.2.1/24:40003 192.0.2.3:40004 0
SOCKET STATUS 42
SOCKET DROP 2 2
SOCKET OFF
SOCKET STATUS 43
```

Le relevé 42 contient deux lignes `READY` de génération zéro, à la révision 2. Le dernier relevé doit répondre `OK SOCKET STATUS #43 revision=4 slots=-`.

## Configuration et contrôle

```text
SOCKET STATUS requête
SOCKET CONFIG révision ligne OSC source locale/préfixe:port pair:port
SOCKET CONFIG révision ligne ART source locale/préfixe:port pair:port flux
SOCKET ARM révision ligne
SOCKET OFF révision ligne
SOCKET DROP révision ligne
SOCKET OFF
SOCKET BINDINGS requête
SOCKET SEND révisionSocket révisionShow liaison source
```

- `ligne` va de 1 à 8, `source` de 1 à 65 535 et `flux` de 0 à 255. Un même numéro de source ne peut figurer sur deux lignes de ce transport. Une ligne ART exige un identifiant de flux, même s'il vaut zéro.
- Les règles [d'adressage unicast IPv4](net-dmx.md#adresses-plages-et-sources) s'appliquent. Chaque ligne réserve un couple local IP et port distinct. Les deux points doivent relever du même préfixe de 1 à 30. Aucun nom DNS, port 0, multicast ou adresse de diffusion. Un pair ne peut coïncider avec un point local déclaré. Hors boucle locale, son IP seule ne peut être celle d'un point local. Une même IP locale doit conserver le même préfixe.
- Prévoir un port local disponible. Un autre transport peut déjà occuper le port Art-Net usuel 6454. Si l'émetteur accepte un port différent, le désigner explicitement aux deux extrémités. Il n'y a ni réaffectation automatique ni partage de la socket `NET`.
- Chaque mutation acceptée avance la révision `SOCKET`. Lire un relevé frais après une modification, une erreur de révision ou le remplacement du spectacle. Les révisions et les identifiants de requête sont des entiers décimaux non signés sur 64 bits.
- `CONFIG` crée ou remplace une ligne désarmée, compteurs à zéro. `ARM` réserve l'adresse et attribue la nouvelle révision comme génération. `OFF révision ligne` ferme uniquement cette ligne et conserve sa génération, ses compteurs et son dernier relevé. `DROP` retire une ligne désarmée. La coupure générale `SOCKET OFF` est inconditionnelle.
- Les réponses ciblées sont de la forme `OK SOCKET ARM 1 revision=3` avec le verbe approprié. Une coupure générale renvoie `OK SOCKET OFF revision=N`. Un refus commence par `ERR SOCKET`, suivi du verbe et du motif lorsque la commande est identifiable. Une lecture peut inclure le rappel `#requête`.

### Retour OSC explicite

`SOCKET BINDINGS 11` donne `OK SOCKET BINDINGS #11 show=R` puis les liaisons OSC au format de `REMOTE LIST`. Les champs d'une entrée sont séparés par `@`. Pour l'exemple ci-dessus, la ligne contient `1@42@OSC:2F476F:B@GO:1:1`. La valeur `show` identifie la révision du spectacle, indépendante de la révision `SOCKET`.

`SOCKET SEND S R 1 42` demande au moteur de produire le retour de la liaison 1 de la source 42 avec les révisions observées `S` et `R`. Le moteur vérifie l'affectation et fabrique le message OSC à partir de l'état courant. Une nouvelle affectation, une source incorrecte, une liaison MIDI, une ligne absente ou en défaut et des révisions périmées font échouer la demande. Elle n'accepte ni message OSC arbitraire, ni destination libre. Le succès `OK SOCKET SEND 42 revision=S` confirme le dépôt du datagramme dans la pile UDP locale. Il ne change aucune révision et ne confirme pas sa réception distante.

Sur une ligne OSC, une copie exacte d'un geste sur le même chemin à moins de 10 ms du précédent geste admis est écartée. Un changement de valeur réarme le chemin immédiatement, ce qui conserve un double clic rapide. Lanterne garde au plus 64 chemins récents. Le filtre de retour compare également les 64 derniers messages distincts émis sur cette ligne pendant moins de 250 ms, y compris quand des reflets arrivent dans l'ordre inverse. Une entrée différente sur ce chemin met fin à sa protection. Un geste réel identique au retour pendant ce bref délai peut lui aussi être ignoré. Un retour retardé, modifié ou relayé sur une autre ligne peut échapper au filtre. Désactiver les renvois automatiques sur la surface.


## Horloge ArtTimeCode

Une seule ligne ART peut être armée à la fois. Arrêter le transport en cours et retirer tout autre maître avant d'en choisir un nouveau. Une ligne ART en défaut reste réservée jusqu'à sa coupure. Le retrait d'un maître précédemment entendu est signalé au moteur avant la mise en service des données de la génération suivante. Le profil est en réception seule.

L'émetteur doit adresser directement les paquets ArtTimeCode à l'IPv4 et au port locaux sélectionnés, depuis le point distant déclaré. Le décodeur attend 19 octets, l'identifiant Art-Net, l'opcode `0x9700`, la révision de protocole 14, un octet de remplissage nul et le `StreamId` exact. Il contrôle les heures, minutes, secondes et images. Les quatre cadences de ce profil sont 24, 25, 29,97 avec sauts de numérotation et 30 images par seconde. Une position peut reculer à la suite d'un repositionnement. Le paquet ne contient pas de sens de lecture.

Une copie identique reçue à moins de 10 ms est écartée. Le compteur `position_ms` du relevé réseau désigne la dernière position admise. Pour connaître la position extrapolée et l'état du transport, lire `TC STATUS`. Le transport externe peut avancer pendant 250 ms après le dernier changement de référence avant de passer en `LOST`. La réception continue d'une même étiquette horaire peut donc laisser l'horloge en perte malgré un port actif. Une perte de signal n'autorise pas automatiquement un autre maître.

## Relevé et diagnostic

`SOCKET STATUS 42` renvoie `OK SOCKET STATUS #42 revision=N slots=…`. Un tiret indique l'absence de ligne. Sinon, les lignes triées par numéro sont séparées par des virgules. Chacune comprend 22 champs.

```text
ligne@OSC|ART@source@locale/préfixe:port@pair:port@flux@génération@état@âge_ms@position_ms@received@sent@applied@refused@invalid@foreign@duplicate@echo@stale@dropped@errors@défaut
```

`flux` et `position_ms` valent `-` pour OSC. L'âge mesure le temps depuis la dernière admission en entrée, en millisecondes sur l'horloge monotone locale. L'âge et la position valent `-` avant la première admission. L'état est `READY` pour une ligne enregistrée et désarmée, `ARMED` pour une ligne active ou `FAULT` pour une ligne à couper avant toute tentative de réarmement.

| Champ | Lecture |
| --- | --- |
| `received` | Paquets admis dans la file après validation et filtrage. |
| `sent` | Retours explicitement envoyés au pair OSC et acceptés par le système. |
| `applied` et `refused` | Messages traités ou refusés par le moteur. Vérifier la source, le type OSC, le chemin et la cible dans le spectacle. |
| `invalid` | Paquets trop longs, mal formés ou de format non pris en charge. |
| `foreign` | Autre IP, autre port ou autre identifiant de flux ArtTimeCode. |
| `duplicate` et `echo` | Répétitions rapprochées et copies de retours OSC écartées. |
| `stale` | Messages ou demandes d'envoi arrivés hors délai. |
| `dropped` | Messages retirés pour contenir la file ou abandon d'une écriture momentanément indisponible. |
| `errors` | Passage en défaut. Les compteurs sont saturants sur 64 bits et lus séparément. |
| `défaut` | `-` sans défaut actif, `IO` pour un problème de transport, `OVERFLOW` pour une file OSC pleine ou `STALE` pour un geste OSC périmé. |

Une ligne active possède un fil UDP non bloquant. Avant l'armement, la file disponible est purgée dans une limite de 32 lectures. Si elle reste chargée, le moteur refuse l'armement. Un fil lit ensuite au plus 32 paquets par passage. La file vers le moteur garde au plus 16 messages par ligne. Le rendu traite au plus 128 messages par passage, en plus des libérations nécessaires, sans attendre une socket ou un verrou occupé.

Le rendu écarte les messages âgés d'au moins 100 ms. Une surcharge ArtTimeCode conserve les positions les plus récentes. En OSC, écarter un relâchement risquerait de laisser une touche active. Une saturation ou une expiration détectée met donc la ligne en défaut, abandonne sa file et libère les gestes déjà remis au moteur. La coupure volontaire attend la fermeture de la socket. Au prochain passage du rendu, les anciens gestes sont libérés avant les nouveaux, y compris après réaffectation d'une source à une autre ligne.

UDP ne garantit ni livraison, ni ordre, ni identification sûre de l'émetteur. Aucun mécanisme OSC standard de présence n'est supposé. Une perte sur le réseau, en amont du programme, peut rester invisible. Après la disparition d'une surface, couper sa ligne pour libérer les gestes. Les impulsions Flash et Solo sont déjà bornées à cinq secondes par le moteur. Les protections locales ne remplacent pas l'isolation du réseau de conduite.

## Limites du profil et références

- OSC accepte un seul message de 108 octets maximum, un chemin ASCII littéral de 2 à 96 octets et un unique argument. Les entiers `,i` vont de 0 à 65 535 et les flottants `,f` de 0 à 1. Les booléens `,T` et `,F` n'ont pas de charge supplémentaire. Les paquets groupés, chaînes, jokers, commandes textuelles et données en trop sont refusés. L'alignement sur quatre octets et l'ordre réseau suivent la [spécification OSC 1.0](https://opensoundcontrol.stanford.edu/spec-1_0.html) et ses [exemples d'encodage](https://opensoundcontrol.stanford.edu/spec-1_0-examples.html).
- ArtTimeCode reprend le [format du paquet et son identifiant de flux](https://art-net.org.uk/downloads/art-net.pdf#page=65) et les [cadences de la spécification Art-Net 4](https://art-net.org.uk/downloads/art-net.pdf#page=66). Le profil se limite aux correspondants unicast explicitement sélectionnés. Il ne participe à aucune découverte ou diffusion. Les [conditions et formalités OEM](https://art-net.org.uk/) s'appliquent à la mise en œuvre Art-Net du produit.
- Le transport utilise la bibliothèque standard de Rust et les décodeurs du projet, sans nouvelle dépendance. Les [télécommandes du spectacle](remote.md) définissent les actions autorisées, leurs priorités et leur réarmement.

Art-Net™ Designed by and Copyright Artistic Licence Engineering Ltd

## Vérification locale

```sh
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked --bin lanterne telemetry
cargo clippy --offline --locked --bin lanterne -- -D warnings
```

Le banc désactive l'ouverture des adresses configurées. Il utilise des doubles en mémoire et des sockets éphémères réservées sur `127.0.0.1`. Les essais incluent les doubles clics, les échos hors ordre, le changement de maître, les dates limites de péremption, les huit files simultanées, les paquets mal formés, les quatre cadences et une cue réelle du moteur déclenchée par OSC. L'essai de retour vérifie aussi que l'encodage du spectacle reste identique. Aucun matériel, logiciel tiers ou réseau de scène n'a été sollicité.
