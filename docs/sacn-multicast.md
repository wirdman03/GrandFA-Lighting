# sACN multicast IPv4

Choisir **SACNMC** pour recevoir ou émettre des niveaux sACN par groupes d’univers. Lanterne exige un choix explicite de l’interface locale et de chaque plage. Il calcule les groupes et le port de destination. Les réglages sont volatils, comme pour [DMX réseau en unicast](net-dmx.md).

**Avant l’armement**, vérifier le câblage, les univers, l’adresse de l’interface, le préfixe, les sources et les renvois du réseau. Une entrée armée peut provoquer des adhésions IGMP. Une sortie armée peut envoyer les niveaux du spectacle dès le prochain rendu. Le trafic est destiné aux abonnés du groupe sur le réseau choisi. Le TTL de sortie vaut 1. Cette limite ne rend pas le flux confidentiel.

## Préparer une ligne

1. Définir le CID propre au poste. Les 32 chiffres hexadécimaux doivent identifier cette source sACN. Le CID nul et celui du banc `4C414E5445524E4581337814A4771209` sont réservés.
2. **Entrée** — Indiquer l’IPv4 locale avec préfixe et port 5568, l’IP **et le port source** exacts de l’émetteur, les univers et son CID distinct du CID local. Préparer la [route](routes.md) de chaque univers à exploiter. Si une source réduit sa cadence à niveaux constants, un maintien de 2 500 ms évite qu’une route expire entre deux paquets de maintien.
3. **Sortie** — Indiquer l’IPv4 locale avec préfixe et port source, `GROUP` pour le destinataire, les univers et une priorité de 0 à 200. Choisir un port source différent de 5568 si le poste doit également recevoir en multicast. Une sortie n’émet que les univers présents dans le rendu.
4. Relire la configuration et les groupes. Vérifier les renvois de la régie dans [FORWARD](routes.md#contrôle-des-boucles). Armer seulement les lignes voulues. Pour publier les [annonces de découverte des univers](sacn-decouverte.md), vérifier aussi la source et le groupe de découverte avant l’armement.
5. Suivre les états par univers et les compteurs de ligne. Pour une entrée, vérifier aussi la prise en compte par les routes. Le transport ne réarme aucune route à la reprise du signal.

Le groupe de l’univers `U` est `239.255.H.L:5568`. Les deux derniers octets représentent `U` en ordre réseau. Les univers 255 et 256 utilisent respectivement `239.255.0.255:5568` et `239.255.1.0:5568`. L’opérateur ne saisit aucune adresse de groupe. Les adresses de source et d’interface restent des IPv4 individuelles.

### Exemple de configuration hors émission

Les identités et adresses ci-dessous sont fictives. Ce dialogue part d’un moteur neuf. Il ne contient aucun armement. Le premier relevé de groupes doit afficher quatre univers en `READY` à la révision 3. Le dernier doit être vide à la révision 4.

```text
NET STATUS 40
NET CID 0 AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
NET CONFIG 1 1 IN SACNMC 192.0.2.1/24:5568 192.0.2.2:41001 255 256 BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB -
NET CONFIG 2 2 OUT SACNMC 192.0.2.1/24:5569 GROUP 511 512 - 90
NET STATUS 41
NET GROUPS 42
NET OFF
NET GROUPS 43
```

## Commandes et diagnostics

```text
NET CONFIG révision ligne IN SACNMC locale/préfixe:5568 émetteur:port début fin CIDdistant -
NET CONFIG révision ligne OUT SACNMC locale/préfixe:port GROUP début fin - priorité
NET GROUPS requête
NET ARM révision ligne [DISCOVERY]
NET DISCOVERY requête
```

`NET STATUS`, `NET CID`, `NET ARM`, `NET OFF` et `NET DROP` gardent le [contrat de contrôle](net-dmx.md#contrat-de-contrôle). Dans les 24 champs de `NET STATUS`, le protocole vaut `SACNMC`. Le champ du pair contient l’adresse de la source attendue en entrée et `GROUP` en sortie. Une requête ne modifie pas la révision. Le refus d’une commande ne la fait pas avancer.

L’armement ordinaire conserve la découverte désactivée. L’option `DISCOVERY` des sorties `SACNMC` autorise en plus des niveaux l’annonce des univers effectivement émis à `239.255.250.214:5568`. Toutes les sorties sACN armées de ce CID doivent alors partager le même port et la même IPv4 locale, chacune avec cette option. `NET DISCOVERY` permet de [lire le dernier instantané et les compteurs](sacn-decouverte.md#lire-le-diagnostic).

`NET GROUPS` renvoie une ligne par relevé, triée par numéro de liaison puis univers, pour les seules liaisons multicast. Les lignes du relevé sont séparées par des virgules. Une liste vide vaut `-`.

```text
OK NET GROUPS #requête revision=N groups=lignes
ligne@univers@groupe:5568@génération@état@âgeMs@priorité@séquence@paquets@perdus@terminaisons
```

Rapprocher les réponses de `STATUS` et de `GROUPS` par révision, ligne et génération. En cas de changement, relire les deux relevés. L’identité distante d’une entrée est celle de sa ligne. Plusieurs sources d’un même univers apparaissent séparément. Les compteurs évoluent pendant un relevé.

| État | Interprétation |
| --- | --- |
| `READY` | Ligne désarmée. Une coupure ciblée conserve génération et diagnostics. |
| `WAIT` | Ligne armée, aucun paquet valide reçu ou transmis pour cet univers. |
| `LIVE` | Dernier paquet de niveaux daté de moins de 2 500 ms. |
| `LOST` | Au moins 2 500 ms depuis le dernier paquet de niveaux. |
| `END` | Dernier paquet marqué `Stream_Terminated`. L’état persiste jusqu’au prochain paquet de niveaux, à la coupure ou au défaut. |
| `FAULT` | Défaut de la ligne. Consulter `NET STATUS` pour distinguer `IO` et `STALL`. Couper avant de réarmer. |

Les champs âge, priorité et séquence valent chacun `-` avant la première activité validée. Ensuite, l’âge est mesuré en millisecondes sur l’horloge monotone locale depuis la dernière lecture UDP acceptée ou écriture complète réussie. La priorité est comprise entre 0 et 200 et la séquence entre 0 et 255. Le zéro est une séquence valide.

Les trois compteurs sont des entiers saturants sur 64 bits. `paquets` inclut les terminaisons reçues et admises ou remises à la pile UDP. `terminaisons` en est le sous-ensemble marqué de fin. `perdus` estime les trous de séquence en entrée et reste à zéro en sortie. Un changement de cadence, une trame filtrée ou un redémarrage de source peuvent affecter l’estimation. Après un silence d’au moins 2 500 ms, la séquence est reprise sans extrapoler de pertes. Une avance de 1 à 127 est admise, modulo 256. Le filtre local est plus strict que la fenêtre de rejet d’E1.31.

Une entrée `LIVE` peut n’actualiser aucune route. Comparer `received`, `applied` et `refused` dans `NET STATUS`. Examiner `invalid`, `foreign`, `stale`, `dropped` et `errors` en cas d’écart. Un paquet non attribuable peut concerner plusieurs lignes, tandis qu’une trame valide ne va qu’à une seule source. En sortie, `LIVE` confirme une écriture UDP locale. Le destinataire ne fournit aucun accusé de réception.

## Limites et prévention des retours

- 16 liaisons NET au total, 16 univers consécutifs par liaison, 128 univers cumulés en comptant toutes les lignes y compris celles désarmées. Univers de 1 à 63 999 en entrée sACN et de 1 à 32 768 en sortie. Préfixes explicites de 1 à 30, ports de 1 à 65 535. L’émetteur attendu doit être dans le sous-réseau déclaré.
- Une seule interface de réception multicast par instance. Toutes les lignes `IN SACNMC` partagent la même IPv4, le même préfixe et le même port 5568. Dès qu’une telle ligne est configurée, elle réserve ce port local sur toutes les adresses, y compris pour OSC et ArtTimeCode. L’émission unicast reste disponible sur des ports locaux distincts.
- Le port 5568 est aussi réservé pour les correspondants de boucle locale `127.0.0.0/8` si une entrée multicast existe. Une adresse de retour vers un point local ou une collision de protocoles sur un même point sont refusées. Une ligne unicast et une ligne multicast doivent avoir des points locaux distincts. Hors boucle locale, les adresses IP locales déclarées sont exclues des pairs, même avec un port différent.
- Un univers ne peut être simultanément reçu et émis par NET. Deux entrées sACN sur des univers communs doivent avoir des CID différents, y compris entre unicast et multicast. Deux émissions sACN sur des univers communs sont refusées si au moins une est multicast. Adresses et CID sont des filtres de provenance. Un réseau d’exploitation de confiance reste nécessaire.
- Les groupes partagés sont rejoints une fois par socket. Le départ du dernier utilisateur libère le groupe. Le système peut imposer une limite plus basse que celle de Lanterne. Une adhésion refusée entraîne le retrait des seuls groupes nouvellement acquis. Si l’état des adhésions devient incertain, la socket commune est fermée et les lignes encore actives passent en défaut. Une entrée dépend aussi du bon fonctionnement du multicast et d’IGMP sur le réseau réel.

## Ouverture, vérifications système et arrêt

Seul `NET ARM` peut créer un transport. Le processus vérifie l’IPv4 locale et son indice d’interface à l’ouverture. Il refuse les adresses absentes ou ambiguës. Aucun inventaire de l’environnement local n’est nécessaire à la configuration. Le préfixe est déclaré par l’opérateur. Une modification de carte, d’adresse ou de routage demande un contrôle puis un réarmement volontaire.

En réception, la liaison interne utilise `0.0.0.0:5568` sans demander la réutilisation du port. Le système reçoit les adhésions sur l’interface choisie. Lanterne vérifie l’indice d’interface et l’adresse IPv4 **réellement destinataire** dans les métadonnées de chaque datagramme. Le groupe doit correspondre à l’univers du paquet et à la plage de la ligne. L’IP et le port de l’émetteur, le CID distant et le format sACN sont ensuite contrôlés. Aucune déduction de l’adresse du groupe à partir du seul contenu reçu n’est acceptée. Les informations absentes, incohérentes ou tronquées empêchent le traitement. Une incapacité du pilote à fournir les métadonnées conduit au refus de l’ouverture ou à un défaut de lecture.

En émission, la socket est liée à l’IP et au port source choisis. Lanterne sélectionne explicitement l’interface multicast et relit cette option avant chaque envoi. Les diffusions IPv4 sont désactivées. Le bouclage multicast est coupé sur les sockets de Lanterne. Sous Unix, cette option agit sur l’émetteur. Sous Windows, elle agit sur le récepteur. Des logiciels locaux tiers peuvent donc voir des comportements différents.

Les appels système ont lieu dans l’éditeur et sur le fil UDP. Le rendu utilise les [files bornées existantes](net-dmx.md#cadence-perte-et-coupure) sans attendre le pilote. Le fil UDP traite au plus 64 paquets par passage. Une file saturée au moment d’ajouter une ligne empêche l’armement. Le rendu écarte les entrées vieilles d’au moins 100 ms. La date de lecture locale ne mesure pas le retard dans les files réseau en amont.

Après la première image, 250 ms sans rendu frais provoquent `STALL`. Pour chaque univers déjà émis, une coupure, un retrait du rendu ou un défaut entraîne trois tentatives de terminaison à niveaux nuls avec séquences croissantes. Une coupure ciblée libère les groupes inutilisés. `NET OFF` retire toutes les générations du rendu, attend la fermeture des sockets puis oublie les liaisons et le CID. Un nouvel armement repart avec des compteurs et des files vierges. **Une coupure ne garantit pas le noir sur scène.** Des paquets en transit, un appareil qui maintient ses niveaux ou un arrêt brutal du processus échappent à ce mécanisme.

## Portée et vérification

Le profil manuel traite les données IPv4 à code initial nul et l’émission volontaire des [annonces de découverte](sacn-decouverte.md). La réception des annonces, IPv6, les paquets de synchronisation, la prévisualisation et les autres codes initiaux ne sont pas pris en charge. La découverte fait partie des exigences d’une source conforme. Lanterne ne revendique aucune conformité intégrale. Voir les [règles d’adressage E1.31-2018](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=36), la [table IPv4](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=37), la [découverte](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=41), les [paramètres de perte](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=42) et le [catalogue actuel de l’ESTA](https://tsp.esta.org/tsp/documents/published_docs.php).

Les pilotes utilisent la bibliothèque standard Rust et les API système des cibles 64 bits à octet faible en premier. Les autres plateformes refusent l’armement multicast. Aucun composant tiers n’est intégré.

| Système | Interfaces utilisées |
| --- | --- |
| macOS | Identification par IPv4, `IP_BOUND_IF`, `IP_PKTINFO` et `recvmsg`. [Options IPv4 XNU](https://raw.githubusercontent.com/apple-oss-distributions/xnu/main/bsd/netinet/in.h) et [structures de messages](https://raw.githubusercontent.com/apple-oss-distributions/xnu/main/bsd/sys/socket.h). |
| Linux | [getifaddrs](https://man7.org/linux/man-pages/man3/getifaddrs.3.html), [recvmsg](https://man7.org/linux/man-pages/man2/recvmsg.2.html), [IP_PKTINFO et IP_MULTICAST_ALL](https://raw.githubusercontent.com/torvalds/linux/master/include/uapi/linux/in.h). La désactivation de `IP_MULTICAST_ALL` limite la socket à ses propres adhésions. |
| Windows | [GetIpAddrTable](https://learn.microsoft.com/en-us/windows/win32/api/iphlpapi/nf-iphlpapi-getipaddrtable), [options IP et sens du bouclage](https://learn.microsoft.com/en-us/windows/win32/winsock/ipproto-ip-socket-options), [WSARecvMsg](https://learn.microsoft.com/en-us/windows/win32/api/mswsock/nc-mswsock-lpfn_wsarecvmsg) et [IN_PKTINFO](https://learn.microsoft.com/en-us/windows/win32/api/ws2ipdef/ns-ws2ipdef-in_pktinfo). |

Les tests unitaires multicast excluent les pilotes natifs à la compilation. Ils injectent des datagrammes, des métadonnées synthétiques pour les trois systèmes et des erreurs de pilote. Ils vérifient les 63 999 destinations, les filtres, les groupes partagés, la reprise après perte, les échecs d’adhésion ou de retrait, les compteurs et l’arrêt des générations. La compilation croisée et ces simulations ne valident ni les pilotes en exploitation, ni le réseau IGMP, ni un projecteur réel.

### Banc natif isolé Linux ARM64

Le scénario à deux interfaces est exclu du laboratoire courant. La VM de test jetable contient uniquement un noyau Debian, son module veth et un système de fichiers en mémoire. Elle ne possède ni carte reliée à l’hôte, ni répertoire partagé, ni disque. Son initialisation crée une paire virtuelle `regie` et `video`, active la première en `10.71.0.1/24`, fournit iproute2 sous `/usr/local/bin/ip` et identifie le banc par `/.lanterne-isolated` et `LANTERNE_VETH=disposable-guest`. Le script vérifie la liste et la nature des interfaces avant de créer un second espace de noms réseau pour le correspondant. Ne pas exécuter cette préparation sur une machine de travail.
