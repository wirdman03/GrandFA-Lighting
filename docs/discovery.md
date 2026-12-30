# Découverte privée des univers

Les commandes `DISCOVER SACN` et `DISCOVER ARTNET` montrent quels univers **du patch de sortie** une source ou une passerelle simulée annoncerait. Elles fonctionnent aussi quand `OUTPUT` indique `sacn=OFF`. Pour suivre les flux réellement traités par les témoins, utiliser `OUTPUT` et `STATS` comme décrit dans [les protocoles de sortie](protocoles.md).

Avec les univers 1, 16 et 17, les réponses sont les suivantes.

```text
OK DISCOVER SACN scope=patch count=3 pages=1 cid=4C414E5445524E4581337814A4771209 universes=1,16,17
OK DISCOVER ARTNET scope=patch count=3 polls=1 replies=2 universes=1,16,17
```

`count` compte les univers distincts dans `universes`, par ordre croissant. Avec un patch vide, la liste devient `-`, la source sACN envoie une page vide et la passerelle Art-Net ne répond à aucune adresse. Les champs sont alors `count=0 pages=1` ou `count=0 polls=1 replies=0`.

## Ce qui est vérifié

Le fil d’édition prend un instantané des univers puis ouvre deux sockets UDP sur `127.0.0.1`, avec deux ports éphémères. Chacune est connectée exclusivement à l’autre. Aucune adresse fournie par l’opérateur ou lue dans un paquet ne sert de destination. Les deux sockets sont fermées dès la fin de la commande, y compris après une erreur. Aucun abonnement, service, envoi périodique, broadcast ou multicast. La commande ne modifie ni le spectacle, ni l’historique, ni la priorité et les compteurs des sorties.

Chaque paquet reçu est décodé, comparé aux octets envoyés et intégré à la liste. Une liste qui diffère du patch provoque une erreur. Un échec ne restitue aucune liste partielle. Le banc limite chaque appel à 4 096 univers distincts de 1 à 32 768, avec au plus 65 535 entrées avant dédoublonnage. Il fixe un délai de 20 ms par opération UDP et rejette les réponses qui arrivent après 250 ms pour l’ensemble de l’échange. Ces limites sont propres au banc.

### sACN

Le banc encode une annonce ponctuelle avec le CID réservé de `wire.rs`. Il vérifie les trois vecteurs 8, 2 et 1, les trois longueurs, le nom, le CID et l’ordre des univers. Chaque page contient jusqu’à 512 numéros sur 16 bits, poids fort en premier. Seule la dernière peut être incomplète. Les quatre octets réservés sont émis à zéro et ignorés par le décodeur. Les pages sont numérotées depuis zéro, sans compteur de trames de données. Le réassemblage accepte un ordre d’arrivée différent et refuse les doublons, les trous, les annonces contradictoires de dernière page et les chevauchements. [ANSI E1.31-2018, table 4-3](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=21), [§ 6.4](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=30) et [§ 8](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=34).

Cette vérification reprend le profil 2018 du moteur. ESTA a remplacé cette édition par [ANSI E1.31-2025](https://webstore.ansi.org/standards/esta/ansie1312025) qui inclut IPv6. Le banc ne qualifie ni cette révision, ni la présence d’une source active sur un réseau, ni la cadence de ses annonces. [Catalogue ESTA](https://tsp.esta.org/tsp/documents/published_docs.php).

### Art-Net

Art-Net™ Designed by and Copyright Artistic Licence Engineering Ltd

Une requête ArtPoll ciblée de 22 octets couvre les adresses du patch entre ses deux extrémités. Pour un patch vide, la plage de test est de 0 à 32 767. Les valeurs du champ Port-Address suivent la convention du témoin ArtDmx, soit l’univers logique moins un. **L’adresse zéro est dépréciée** dans la révision 1.4dp. Le banc conserve cette correspondance pour l’univers logique 1, à réexaminer avant interopérabilité externe. [Art-Net 4, révision 1.4dp, p. 9 et 16–19](https://art-net.org.uk/downloads/art-net.pdf).

Chaque réponse de 239 octets représente au plus quatre sorties DMX512 partageant un Net et un Sub-Net. Le banc simule une racine par Net, identifiée dans le contenu du paquet par `127.0.0.(Net + 1)`. Les numéros BindIndex et le compteur de réponses repartent à 1 sur chaque racine. Le port 6454 figure dans le message uniquement. Le décodeur vérifie les types de port, le nombre de sorties, les adresses et le compteur. Il sait lire les réponses simples du témoin à partir de 207 octets et reconnaît aussi l’ancien ArtPoll sans ciblage à partir de 14 octets. Le banc exige une plage explicite pour sa requête unicast. [Art-Net 4, p. 6 et 25–33](https://art-net.org.uk/downloads/art-net.pdf#page=36).

Les champs OEM et fabricant restent à zéro dans ces vecteurs privés. Ils ne constituent pas des identifiants attribués. [Artistic Licence](https://art-net.org.uk/) demande le crédit ci-dessus et un [code OEM](https://art-net.org.uk/oem-code-zone/) pour le produit. Aucun enregistrement n’a été demandé. Ce banc ne vérifie aucun appareil externe, abonnement réel, délai aléatoire de passerelle ou comportement de déconnexion réseau.

### Charge Art-Net et comportement en cas de perte

Après décodage de la requête, le fil d’édition émet jusqu’à huit réponses successives puis lit le même nombre de datagrammes sur l’autre socket. Sur Windows, au-delà de 256 univers distincts, un fil temporaire émet les réponses par quatre. Il attend que le lecteur prenne la série avant d’en émettre une autre. Pendant la lecture de quatre réponses, quatre de plus peuvent donc arriver. Les deux parcours gardent la même borne de 1 912 octets de charge utile en attente. En cas de rejet le lecteur clôt la réception des séries avant d’attendre la fin de l’émetteur, ce qui libère le témoin en attente. La commande attend sa sortie avant de rendre le résultat. Les paquets restent distincts. Le récepteur réutilise son tampon et vérifie chaque longueur, le décodage puis tous les octets, y compris ceux que le décodeur seul ignorerait. La liste des quatre sorties et les chiffres du compteur tiennent dans des tableaux fixes.

Un réordonnancement, une perte ou une duplication qui décale la série attendue entraîne un refus. Le banc abandonne la série sans renvoyer de requête ou de réponse. L’échéance de 250 ms est commune à la requête et à toutes les séries, y compris la dernière série incomplète. Les délais de 20 ms restent configurés sur chaque socket. Le temps observé au pupitre inclut aussi la récupération des univers et la transmission du résultat. Il peut dépasser le temps des seuls échanges UDP.

À 4 096 univers, la dispersion des adresses détermine la charge. Les 2 048 Sub-Nets disponibles peuvent chacun recevoir un premier univers. Obtenir une réponse de plus sur un même Sub-Net demande ensuite quatre univers supplémentaires. Le maximum atteint donc 2 048 + (4 096 − 2 048) / 4 = **2 560 réponses**.

## Reproduction

Depuis la racine de Lanterne, avec le dossier `.tmp` du projet disponible, exécuter les tests Rust puis le parcours du binaire.

```sh
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked --bin lanterne discovery::tests
cargo build --offline --locked --release
python3 -B tests/discovery.py
python3 -B tests/discovery_capacity.py --engine target/release/lanterne --rounds 7
```

Les vecteurs Rust couvrent les tailles limites, les réserves, les données tronquées et altérées, un paquet périmé, le délai dépassé et une charge de 4 096 univers. Le parcours Python vérifie les deux protocoles sur un spectacle temporaire, les sorties active et arrêtée, la stabilité des journaux et de la révision, les annulations, le rétablissement, le chargement et le redémarrage. Avec 513 univers consécutifs, il attend deux pages sACN et 129 réponses ArtPollReply. Les encodeurs et décodeurs appartiennent au même programme. Aucune implémentation tierce ne participe à cet essai.

Le dernier parcours lance un moteur distinct pour chacune des trois répartitions de 4 096 univers. Il compare intégralement chaque réponse, vérifie la stabilité de `STATUS` et affiche les durées minimale, médiane et maximale en millisecondes. Il s’arrête au premier échec. Le paramètre `--rounds` accepte 1 à 100 appels par patch, avec 3 par défaut.

| Répartition | Adresses utilisées | Réponses | Médiane côté pupitre sur 7 appels |
| --- | --- | ---: | ---: |
| Dense | 1 à 4 096 | 1 024 | 2,64 ms |
| Espacée | 1 puis une adresse tous les 8 univers | 2 048 | 5,14 ms |
| Clairsemée | Une adresse par Sub-Net et quatre de plus tous les quatre Sub-Nets | 2 560 | 6,20 ms |

Relevé local indicatif sur macOS arm64 avec Rust 1.85.0 optimisé. Pour isoler le coût interne, un essai de développement a appelé directement `discovery::command` sur les mêmes données, avec deux échauffements puis 31 mesures par variante en alternant l’ordre de passage. Les médianes en microsecondes incluent l’ouverture des sockets et le formatage de la liste.

| Réponses | Ancien parcours unitaire | Tableaux fixes seuls | Séries de huit et tampon réutilisé | Ensemble sur le même fil |
| ---: | ---: | ---: | ---: | ---: |
| 1 024 | 6 297 | 6 211 | 2 494 | 2 363 |
| 2 048 | 12 668 | 12 466 | 4 960 | 4 637 |
| 2 560 | 16 020 | 15 630 | 6 142 | 5 757 |

Ces temps dépendent de la charge de la machine et de sa pile UDP. Ils ne qualifient ni Windows natif, ni Wine, ni une passerelle physique. Pour comparer deux moteurs, reprendre le dernier parcours avec le même nombre d’appels et le chemin de chaque exécutable sur le système à qualifier.
