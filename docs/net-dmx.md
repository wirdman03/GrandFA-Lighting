# DMX réseau en unicast IPv4

Lanterne peut recevoir des niveaux ArtDmx et sACN et envoyer le rendu des univers patchés vers des destinataires désignés. Une entrée doit aussi correspondre à une [route du spectacle](routes.md) pour agir sur la lumière. Le transport ne renvoie aucun paquet automatiquement au correspondant.

**Tout couper** ferme toutes les liaisons réseau DMX et retire la configuration des lignes et le CID local. Fermer la fenêtre **DMX réseau** laisse la configuration et les flux en place. Couper une seule ligne garde ses réglages et ses compteurs. Un projecteur ou un logiciel distant peut continuer à maintenir le dernier niveau après une coupure. L'arrêt du transport ne garantit donc pas le noir sur scène.

## Préparer une liaison

1. Dans **DMX réseau**, consulter les lignes et leur état. Au démarrage, la liste est vide et aucune adresse n'est ouverte.
2. Pour sACN, définir dans **Identité sACN** le CID unique du poste. Conserver la même identité pour cette installation. Le spectacle ne la mémorise pas.
3. Créer une ligne. Indiquer la direction, le protocole, l'IPv4 locale avec son préfixe et son port, le correspondant avec son port et la plage d'univers. Une entrée attend une source précise. Une sortie sACN attend une priorité.
4. Enregistrer la ligne. Elle apparaît en `READY`. Contrôler les renvois extérieurs et, en entrée, préparer la route dans le spectacle.
5. **Préparer l'armement** puis **Confirmer** ouvre la liaison. Cette étape peut mettre immédiatement des niveaux sur le réseau. L'état `ARMED` indique une liaison ouverte. Surveiller l'âge, les compteurs et la bonne attribution des routes dans `ROUTES`.
6. Après un défaut, vérifier l'interface, le pair, la cadence du rendu et les compteurs. Couper la ligne avant de la réarmer. Si la route a expiré ou reçu une terminaison, employer également `REARM` sur la route concernée.

Une perte du pupitre, une sortie normale du processus ou le remplacement à froid du spectacle retire les lignes. Une modification du spectacle et son annulation n'enregistrent aucune commande `NET`. La commande générale `NET OFF` a la même portée que **Tout couper**. Les ports MIDI, la sortie USB et le transport OSC ont leurs propres commandes.

## Exemple de configuration sans armement

Ce dialogue suppose un moteur neuf, sans autre opérateur. Les adresses de documentation, ports et identités fictives servent uniquement à vérifier la saisie. L'univers 2 est une entrée Art-Net, l'univers 3 une entrée sACN et l'univers 1 une sortie sACN. Le champ `5:0` associe la source locale 5 au port physique 0.

```text
NET STATUS 10
NET CID 0 E1C149ACE86641AA90463A8595D87210
NET CONFIG 1 1 IN ARTNET 192.0.2.1/24:40001 192.0.2.2:40002 2 2 5:0 -
NET CONFIG 2 2 IN SACN 192.0.2.1/24:40003 192.0.2.3:40004 3 3 11223344556677889900AABBCCDDEEFF -
NET CONFIG 3 3 OUT SACN 192.0.2.1/24:40003 192.0.2.3:40004 1 1 - 100
NET STATUS 11
NET DROP 4 3
NET DROP 5 2
NET DROP 6 1
NET OFF
NET STATUS 12
```

Le relevé 11 annonce la révision 4 et trois lignes `READY` de génération 0. Le relevé 12 doit donner `OK NET STATUS #12 revision=8 cid=- slots=-`. Seule la commande `NET ARM` peut ouvrir une adresse.

## Contrat de contrôle

```text
NET STATUS requête
NET CID révision cid
NET CONFIG révision ligne IN|OUT ARTNET|SACN locale/préfixe:port pair:port début fin source priorité
NET ARM révision ligne
NET OFF révision ligne
NET DROP révision ligne
NET OFF
```

La requête et la révision sont des entiers décimaux non signés sur 64 bits. Lire `NET STATUS` avant de modifier les liaisons. La révision est propre au transport réseau et avance après chaque changement accepté. Un refus conserve la révision. Un identifiant ancien ne peut pas couper ou réaffecter une ligne remplacée. `NET OFF` sans argument reste utilisable même sans relevé ou à la dernière révision possible. Une ligne de commande `NET` est plafonnée à 1 024 octets ASCII imprimables.

| Opération | Réponse du processus |
| --- | --- |
| Lecture | `OK NET STATUS #requête revision=N cid=ID slots=lignes` |
| Identité | `OK NET CID revision=N cid=ID` |
| Modification ciblée | `OK NET CONFIG ligne revision=N`, même forme pour `ARM`, `OFF` et `DROP` |
| Coupure générale | `OK NET OFF revision=N` |
| Refus | `ERR NET verbe motif` ou `ERR NET STATUS #requête motif` si l'identifiant est lisible |

La configuration d'une ligne désarmée remplace ses réglages avec une génération et des compteurs à zéro. Un armement réussi attribue sa révision comme nouvelle génération et remet les compteurs à zéro. Une coupure ciblée conserve la dernière génération et les compteurs. `DROP` supprime une ligne désarmée. Modifier le CID exige de couper toutes les lignes sACN, y compris celles en défaut.

### Adresses, plages et sources

- 16 lignes, numérotées de 1 à 16. Chaque plage inclusive couvre au plus 16 univers consécutifs. Le total de 128 comprend les lignes en attente et chaque destination supplémentaire.
- Les univers sont numérotés à partir de 1. Art-Net et toutes les sorties vont jusqu'à 32 768. Une entrée sACN accepte jusqu'à 63 999. Sur le fil, l'adresse ArtDmx vaut le numéro Lanterne moins un.
- Les deux adresses IPv4 doivent appartenir au même sous-réseau déclaré, avec un préfixe de 1 à 30 et des ports de 1 à 65 535. Exclure l'adresse de réseau, la diffusion du préfixe, `0.0.0.0/8` et les adresses à partir de `224.0.0.0`. Le préfixe est déclaré par l'opérateur. Le module ne parcourt pas les interfaces. À l'armement, il vérifie la liaison à l'IP et au port locaux, désactive la diffusion et utilise UDP non bloquant. Le routage de la machine reste celui du système.
- La boucle locale est possible entre deux adresses de `127.0.0.0/8`, avec des ports distincts si l'adresse est identique. Hors boucle locale, un pair ne peut employer l'une des IP locales déclarées, même avec un autre port. Deux lignes sur la même IP locale utilisent le même préfixe. Un même point local ou distant, défini par une IP et un port, exige le même protocole.
- Une entrée Art-Net indique `numéro:physique`. Le numéro de source est local, de 1 à 65 535, et correspond à celui de `ROUTE`. Le champ `Physical` reçu doit correspondre à l'octet de 0 à 255 indiqué. Écrire uniquement le numéro signifie `Physical=0`.
- Toute ligne sACN exige d'abord le CID du poste. Un CID comporte 32 chiffres hexadécimaux. Le CID nul et celui du banc `4C414E5445524E4581337814A4771209` sont réservés. Chaque entrée attend un CID distant explicite, différent du CID du poste. Le nom UTF-8 reçu ne suffit jamais à établir l'identité.
- En sortie, écrire `-` pour la source. Seule une sortie sACN demande une priorité de 0 à 200. Écrire `-` pour toutes les autres priorités.

Aucun univers ne peut figurer simultanément en entrée et en sortie, même entre protocoles. Deux sorties peuvent couvrir les mêmes univers vers des pairs distincts. Deux entrées peuvent se chevaucher avec des identités de source distinctes si le datagramme reste attribuable à une seule ligne. En ArtDmx, des lignes sur les mêmes points local et distant doivent alors différer par `Physical`.

Ces règles limitent les retours locaux. Déclarer aussi les renvois d'univers extérieurs avec [`FORWARD`](routes.md#contrôle-des-boucles). Le logiciel ne connaît pas les conversions ou les chemins qui ne lui ont pas été déclarés. Adresse, port, champ physique et CID servent au filtrage. Ils n'authentifient pas l'émetteur.


## Lire le relevé

`slots=-` désigne une liste vide. Sinon, les lignes sont classées par numéro et séparées par des virgules. Chacune contient exactement 24 champs.

```text
n@direction@protocole@locale@pair@début@fin@source@priorité@génération@état@âge@received@sent@applied@refused@invalid@foreign@stale@lost@dropped@errors@terminated@défaut
```

L'âge indique le nombre de millisecondes depuis la dernière réception validée ou la dernière émission acceptée par le système, terminaison comprise. Un tiret signifie qu'aucun paquet n'a encore établi cet instant. `FAULT@…@IO` signale un échec d'entrée ou de sortie. `FAULT@…@STALL` signale une interruption du rendu vers cette sortie. Les lignes `READY` et `ARMED` indiquent `-` dans le champ défaut.

| Compteur | Signification |
| --- | --- |
| `received` | Paquets entrants valides, attribués et retenus par le contrôle de séquence, terminaisons comprises. |
| `sent` | Paquets de niveaux transmis intégralement à la pile UDP, terminaisons exclues. |
| `applied` | Paquets ayant actualisé au moins une route. Une trame affectant plusieurs attributs compte une fois. |
| `refused` | Paquets remis au moteur sans route applicable. Vérifier identité, univers, longueur, maintien et réarmement. |
| `invalid` | Trames mal formées, surdimensionnées ou hors du profil pris en charge. |
| `foreign` | Correspondant inconnu ou trame sans entrée compatible pour ce pair, y compris les retours. |
| `stale` | Numéros rejetés par le transport, trames expirées ou dates de rendu périmées. |
| `lost` | Estimation locale des numéros sautés entre deux paquets admis. Une discontinuité sACN de signe négatif, une nouvelle référence ou un compteur ArtDmx désactivé n’ajoutent aucune perte estimée. |
| `dropped` | File pleine, remplacement d'une image en attente, accès concurrent à la boîte de sortie ou écriture momentanément indisponible. |
| `errors` | Déclenchement d'un défaut ou échec dur d'une tentative de terminaison. |
| `terminated` | Paquets de fin sACN reçus et acceptés, ou remis à UDP en sortie. |

Les compteurs sont des entiers saturants sur 64 bits. Ils évoluent pendant la lecture du relevé. Une socket partagée attribue une trame valide à une seule entrée. Une trame d'origine inconnue peut incrémenter plusieurs compteurs `foreign`. Une trame mal formée peut incrémenter `invalid` sur plusieurs entrées du même pair. Additionner les alertes ne mesure donc pas le nombre de datagrammes distincts.

## Transfert du rendu vers le pilote

`NET TIMING 42` interroge uniquement les compteurs. La réponse conserve le numéro de requête et la révision réseau. Elle contient `skipped`, nombre cumulé de passages de sortie ignorés parce que la liste commune des liaisons était occupée, puis `outputs`. Ce dernier champ vaut `-` ou contient une ligne par sortie, séparée de la suivante par une virgule. La forme de `NET STATUS` demeure inchangée.

```text
n@génération@déposées@prises@concurrence@remplacées@indisponibles@périmées@âge_max_us
```

Les valeurs concernent l’armement indiqué, y compris après sa coupure. Un nouvel armement repart à zéro. Le compteur commun `skipped` appartient au processus et ne désigne aucune liaison particulière. L’éditeur peut lire une ligne entre deux mises à jour de compteurs. Pour comparer des totaux, utiliser la même génération et tenir compte d’une image encore en attente.

- **Déposées** compte les lots publiés par le rendu. **Prises** compte les lots frais recueillis par le pilote avant traitement de chaque univers, même quand sACN conserve un niveau inchangé sans réémettre.
- **Concurrence** compte les tentatives où la boîte de sortie était occupée. **Remplacées** compte les anciennes images écartées au dépôt d’une image plus récente. **Indisponibles** compte les datagrammes dont l’envoi n’a pas pu aboutir temporairement. Ces trois compteurs détaillent `dropped` pour une sortie.
- **Périmées** reprend `stale`. L’âge maximal en microsecondes va du début du rendu à la prise d’un lot frais. Il ne couvre ni le temps de transmission ni celui de l’affichage. Les lots de 100 ms ou plus sont exclus de ce maximum et comptés comme périmés.

Le pilote regarde un indicateur atomique avant de tenter la lecture d’une boîte. Quand elle est vide, il ne prend aucun verrou de cette boîte. La publication et la remise à zéro de l’indicateur s’effectuent sous le même verrou que la modification des données. Le rendu ne fait aucune attente supplémentaire et le pilote continue le contrôle des interruptions à chaque tour, même sans image.

Chaque publication complète réveille le fil responsable de la sortie, une seule fois par socket partagée. Les verrous des boîtes et de la table des liaisons sont relâchés avant la notification. Une commande ou une image peut interrompre le repos du pilote. Le délai demandé reste au plus de 1 ms pour une entrée ou pour la découverte. Un fil uniquement chargé de sorties peut attendre 8 ms au repos. La prochaine échéance d’envoi ou de surveillance raccourcit ce délai. Ces durées sont des demandes à l’ordonnanceur. Une notification tardive ne restitue ni autorisation ni image antérieure.

## Cadence, perte et coupure

Le fil d'entrée et de sortie est partagé par les lignes de même adresse et port locaux. Il traite des groupes d'au plus 64 datagrammes par passage. Avant d'ajouter une ligne, il consomme la file UDP déjà disponible pour les lignes précédentes. S'il ne peut constater une file vide dans cette limite, l'armement échoue.

Le rendu ne lit et n'écrit aucune socket. Il essaie de prendre les boîtes de transfert sans attendre. Une entrée conserve au plus quatre fois la largeur de sa plage, soit 64 paquets par ligne au maximum. Chaque rendu peut consommer la totalité des trames déjà arrivées, dans l'ordre de réception de chaque ligne, jusqu'à 512 paquets sur 128 univers cumulés. Cette réserve permet de suivre une source à 44 Hz avec un rendu à 40 Hz. En saturation, le premier marqueur de fin reçu pour chaque univers est préservé en priorité. Un paquet âgé d'au moins 100 ms est écarté.

L'horodatage suit l'horloge monotone locale à la lecture UDP. Il ne mesure ni la date d'émission distante, ni le délai dans les files du système. En ArtDmx, les numéros circulent de 1 à 255. Lanterne accepte les avances de 1 à 127 et reprend une référence après 4 s d’inactivité. Le numéro zéro désactive le contrôle. Le premier numéro ordonné après ce zéro sert de nouvelle référence.

### Ordre des données sACN

Pour un même CID et un même univers, on retranche le dernier numéro admis du numéro reçu, modulo 256, puis on interprète le résultat sur huit bits signés. Le premier paquet établit la référence. Le zéro est un numéro ordinaire. Le contrôle porte également sur les paquets de terminaison. Un rejet ne déplace ni le numéro de référence ni son horodatage. [ESTA E1.31-2018, § 6.7.2](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=31).

| Dernier numéro → reçu | Écart signé | Décision | Ajout à `lost` |
| --- | --- | --- | --- |
| 255 → 0 | +1 | Accepter | 0 |
| 254 → 1 | +3 | Accepter | 2 |
| 0 → 0 | 0 | Écarter le doublon | 0 |
| 0 → 255 ou 237 | −1 ou −19 | Écarter, même si le paquet annonce une fin | 0 |
| 0 → 236 ou 128 | −20 ou −128 | Accepter la discontinuité | 0 |

Les écarts de −19 à 0 inclus sont les seuls rejets liés au numéro. Une avance signée positive ajoute à `lost` sa valeur moins un. Pour une discontinuité de −128 à −20, les seuls numéros ne distinguent pas un redémarrage d’une longue perte. Lanterne adopte le nouveau numéro sans inventer de quantité manquante. Un paquet très retardé, même de fin, peut alors être admis. Ce compteur est une estimation de supervision.

Après **2,5 s sans paquet admis**, le contrôle de l’ordre accepte un nouveau numéro de départ. Une terminaison admise signale immédiatement la perte de la source pour cet univers. Lanterne ignore ses niveaux et garde le contrôle d’ordre sur les fins redondantes. Le délai d’inactivité est indépendant de la durée de maintien configurée. [ESTA, § 6.2.6](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=28), [§ 6.7.1](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=31) et [annexe A](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=42).

Deux contrôles interviennent. Le transport filtre avant la file de réception et alimente `received`, `stale`, `lost` et `terminated`. Le moteur vérifie ensuite l’ordre des paquets remis à chaque route et ses droits. Ce contrôle couvre aussi les injections locales `FEED`. Un paquet du transport qui actualise dix composantes donne une seule unité à `applied`. Si aucune route ne l’applique, il donne une unité à `refused`. Les paquets périmés ou retirés de la file n’arrivent pas au deuxième contrôle.

Un paquet sACN court fait avancer la référence d’ordre des composantes manquantes d’une route encore disponible. Il laisse inchangés leur niveau, leur priorité, leur âge et leur dernier échantillon dans `ROUTES`. Par exemple, après un pixel RVB complet de numéro 0 puis le seul rouge de numéro 200, un paquet complet de numéro 237 peut actualiser les trois couleurs. Les composantes absentes conservent leur propre échéance de maintien. Un réarmement individuel ou par `PIXELRESET` efface seulement les échantillons et les références des routes visées. La référence de la socket reste active.

### Maintien et coupure

Le contrôle de séquence du transport et le maintien d'une route ont des fonctions distinctes. **Pour une source sACN qui réduit sa cadence lorsque les niveaux restent stables, prévoir par exemple `HOLD 2500`.** Les 250 ms par défaut pourraient expirer entre deux paquets de maintien. La première terminaison sACN lance le fondu de la route. Les terminaisons redondantes ne redémarrent pas le fondu. Après perte, la réception de nouveaux datagrammes ne réarme pas la route.

Une sortie ne conserve que l'image la plus récente. Deux émissions ordinaires sont espacées d'au moins 23 ms. Les sorties envoient 512 niveaux par univers présent dans le rendu. ArtDmx utilise les numéros 1 à 255 et le port physique 0. sACN utilise le nom `Lanterne`, le CID du poste, la priorité de la ligne et une séquence modulo 256. Une image sACN inchangée est répétée trois fois avant réduction de cadence, puis rafraîchie au premier rendu disponible à partir de 900 ms. Ces délais dépendent de l'ordonnancement et de la disponibilité de la machine.

Après la première image prise en charge, 250 ms sans rendu frais placent la sortie en défaut. Le retrait d'un univers, l'arrêt de la ligne, l'interruption du rendu et un défaut dur terminent les flux sACN déjà commencés. Pour chaque flux, le module tente trois paquets successifs avec le bit `Stream_Terminated`, des compteurs croissants et des niveaux nuls. ArtDmx cesse d'émettre. La réception par le matériel n'est jamais garantie par UDP.

`NET OFF` retire d'abord toutes les générations du rendu, puis attend l'arrêt des fils et la fermeture des sockets avant de répondre. La coupure ciblée laisse la socket aux autres lignes si nécessaire. Un armement repart avec des boîtes vides. Les paquets déjà remis au système, un datagramme retardé sur le réseau et l'arrêt brutal du processus échappent à cette garantie locale.

La [reprise Art-Net](reprise-artdmx.md) continue la numérotation
séparément pour chaque destinataire, univers et adresse IPv4 locale.
La [reprise sACN](reprise-sacn.md) conserve les compteurs de données
par CID et univers dans le processus. Lors d’une nouvelle activation,
les compteurs de diagnostic de la ligne repartent de zéro et le numéro
de paquet poursuit sa progression.

## Profil pris en charge et références

Art-Net™ Designed by and Copyright Artistic Licence Engineering Ltd

Le module emploie les encodeurs locaux de Lanterne et la bibliothèque standard de Rust. Le profil manuel est limité à deux types de datagrammes, sans bibliothèque externe, balayage de réseau, découverte automatique ou diffusion.

- **Art-Net 4**. Le récepteur valide l'opcode ArtDmx, la version de protocole 14, les adresses sur 15 bits et une charge utile paire de 2 à 512 niveaux. Le port usuel est 6454. Les deux ports doivent être saisis explicitement. L'opérateur désigne les correspondants. Les mécanismes `ArtPoll` et `ArtPollReply` de suivi des abonnements restent à réaliser. [Spécification Art-Net 4, ArtDmx](https://art-net.org.uk/downloads/art-net.pdf#page=74).
- **Diffusion du produit**. Artistic Licence demande le crédit ci-dessus et un code OEM pour les produits mettant en œuvre Art-Net. Aucun code n'est créé ou présumé acquis par cette implémentation. Vérifier cette formalité avant diffusion d'un produit. [Conditions officielles](https://art-net.org.uk/) et [registre OEM](https://art-net.org.uk/oem-code-zone/).
- **sACN**. Le profil de données IPv4 reprend les paquets E1.31-2018 à code initial nul, de 0 à 512 niveaux. Le port usuel est 5568. La validation couvre les trois longueurs de PDU, les vecteurs, l'adresse et l'incrément DMP, le décompte des valeurs, la terminaison, le CID et le nom de source terminé par zéro. Le profil ordinaire écarte la prévisualisation, la synchronisation, la découverte, les options non prises en charge et les codes initiaux alternatifs. [Options et terminaison](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=28), [cadence et réception](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=31) et [couche DMP](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=32).
- **Limites du profil**. Les entrées ordinaires et multicast restent en IPv4 et refusent les adresses de synchronisation non nulles. Sur une entrée unicast, l’armement explicite [SACNSYNC](sacn-sync.md) accepte une adresse précise et regroupe plusieurs univers d’un même émetteur. Une sortie unicast peut [émettre les repères](sacn-emission.md) d’un lot de seize univers au plus. L’[annonce des univers en sortie multicast](sacn-decouverte.md) relève d’un armement distinct. La règle d’ordre vérifiée ici est celle de l’édition 2018. Le module ne revendique aucune conformité intégrale. [Catalogue des normes ESTA](https://tsp.esta.org/tsp/documents/published_docs.php).
- **Multicast IPv4**. Le [profil SACNMC](sacn-multicast.md) permet de choisir l’interface, d’armer les univers et de contrôler les adhésions. Les lignes NET et SOCKET vérifient aussi leurs conflits avant tout armement. [Adressage E1.31](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=36).

## Vérifications reproductibles

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked -j2 --bin lanterne -- net_dmx:: control::pixels:: --test-threads=1
cargo test --offline --locked -j2 --test routes --test pixel_routes --test continuity
cargo clippy --offline --locked -j2 --all-targets -- -D warnings
cargo build --offline --locked -j2 --release --bin lanterne
python3 -B tests/net_live.py
```

Le test exhaustif de réception sACN parcourt les 65 536 couples de numéros pour les niveaux et les fins de flux. Chaque étage en accepte 60 416 et en refuse 5 120 en présence d’une référence active. Des essais vérifient séparément l’expiration, deux CID sur deux univers, le maintien, les trames courtes et le réarmement. Le script `net_live.py` vérifie également les compteurs sur un moteur isolé et des correspondants éphémères sur `127.0.0.1`.

Les tests Rust du module désactivent l'ouverture native configurée. Les doubles en mémoire couvrent notamment les 131 072 paires de numéros de séquence, les tailles de trames, les retours de CID, les interruptions de service, les files saturées, le passage de 44 à 40 Hz, les 16 lignes avec 128 univers et la coupure générale. Deux essais UDP utilisent chacun deux sockets éphémères réservées sur `127.0.0.1`. Ils comparent les octets en entrée et en sortie, la coupure et les trois fins de flux sACN. Ils n'ouvrent aucun port standard. Ce banc ne qualifie ni MadMapper réel, ni un équipement DMX, ni un réseau de spectacle.
