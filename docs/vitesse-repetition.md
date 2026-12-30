# Régler une séquence pendant une répétition à trois copies

La vitesse et la pause de répétition agissent uniquement dans la passerelle et ses trois répliques passives. L’horloge du spectacle en direct, le programmeur, les sorties et les armements restent indépendants. Les réponses portent `output=INTERNAL`. Les départs de répétition ne transmettent ni ordres vidéo ni notes MIDI.

## Procédure

1. Démarrer une [répétition](cluster.md), synchroniser le spectacle si nécessaire puis élire un titulaire. Contrôler dans `CLUSTER STATUS` que la copie est courante, que le titulaire est connu et qu’au moins deux copies sont prêtes. Le bail dure 500 ms. Pour conserver la même autorité, demander son renouvellement avant son expiration.
2. Après le départ d’une cue par `CLUSTER EXEC`, lire l’horloge de sa séquence avec le titulaire et la génération affichés. Vérifier le numéro de requête, le titulaire, la génération, la révision de la répétition, la séquence et la cue.
3. Envoyer un seul geste avec le jeton reçu. Relire l’horloge pour voir l’état obtenu. Après une erreur ou une réponse manquante, relire le statut puis l’horloge avant toute autre décision. Ne jamais renouveler un geste automatiquement.

Exemple pour la séquence 1 sur le nœud 2, avec des temps et des identifiants d’illustration. Chaque geste reçoit l’accusé habituel `OK CLUSTER EXEC …`. Les numéros d’élection, les dates et les jetons dépendent de la répétition.

~~~text
CLUSTER RATEVIEW 2 7 1 41
OK CLUSTER RATEVIEW #41 owner=2 generation=7 commit=3 time_ms=74 copies=3 seq=1 cue=1 state=RUNNING token=R327681 rate=350 elapsed_ms=95 fraction=25 transition_ms=5 follow_ms=25 output=INTERNAL
CLUSTER EXEC 2 7 HOLDSEQ 1 ON R327681
CLUSTER RATEVIEW 2 7 1 42
OK CLUSTER RATEVIEW #42 owner=2 generation=7 commit=3 time_ms=85 copies=3 seq=1 cue=1 state=HELD token=R327682 rate=350 elapsed_ms=98 fraction=75 transition_ms=2 follow_ms=22 output=INTERNAL
CLUSTER EXEC 2 7 RATESEQ 1 125 R327682
CLUSTER RATEVIEW 2 7 1 43
OK CLUSTER RATEVIEW #43 owner=2 generation=7 commit=3 time_ms=89 copies=3 seq=1 cue=1 state=HELD token=R327683 rate=125 elapsed_ms=98 fraction=75 transition_ms=2 follow_ms=22 output=INTERNAL
CLUSTER EXEC 2 7 HOLDSEQ 1 OFF R327683
~~~

L’ordre `RATESEQ` prend une valeur entière de 1 à 400 %. Utiliser 100 % pour retrouver la vitesse programmée. Pendant une pause, le réglage prend effet à la reprise et ne déplace pas le point d’arrêt. Le temps de séquence gouverne fondus, délais, FOLLOW et effets libres. Les horloges partagées, les autres séquences et les variations de gain peuvent encore modifier une trame. Voir [la vitesse individuelle](vitesse-sequence.md) et [la pause](pause-sequence.md).

## Signification de la lecture

`CLUSTER RATEVIEW titulaire génération séquence requête` accepte un titulaire de 1 à 3, une séquence de 1 à 65 535 et un numéro de requête décimal sur 64 bits. La réponse d’erreur commence par `ERR CLUSTER RATEVIEW #requête`, avec `#0` en l’absence de numéro lisible. Une séquence absente ou sans cue active donne `cue=- state=IDLE token=- rate=100 elapsed_ms=0 fraction=0 transition_ms=0 follow_ms=-`. Aucun réglage ne peut y être préparé.

- `time_ms` est la date monotone de la passerelle lors de l’échantillonnage. Les copies projettent exactement la même date, indépendamment du délai des liaisons. La date d’une consultation ne remplace jamais celle de la dernière opération enregistrée.
- `elapsed_ms` et `fraction` donnent le temps local joué, la fraction étant en centièmes de milliseconde. Les temps restant avant la fin de transition et le FOLLOW sont arrondis à la milliseconde locale supérieure. `follow_ms=-` signifie qu’aucun enchaînement vers une cue suivante n’est prévu.
- Une lecture ne produit ni `TICK`, ni trame, ni numéro de lot, ni ligne d’historique. Une échéance dépassée peut donc s’afficher à zéro avec la cue précédente toujours active. Le prochain `CLUSTER FRAME` fait avancer la conduite. Un geste arrivé auparavant agit sur la cue encore active, à la date de ce geste. Si une nouvelle cue a effectivement démarré entre les deux, l’ancien jeton est refusé, même après relance du même numéro.
- `commit` désigne la révision du groupe de répétition. Le champ `primary` de `CLUSTER STATUS` désigne la révision du spectacle local. Une publication et une annulation peuvent faire évoluer ces deux compteurs différemment.

## Identité et confirmations

La passerelle compare chaque réponse à sa propre projection, octet par octet, sur les connexions courantes. Elle exige le titulaire et au moins deux copies distinctes à jour, dans le même bail. Le délai commun des sondes reste 40 ms et une lecture vieille de 100 ms ou davantage est refusée. Le bail expire dès sa borne exacte. Une réplique trop lente ou discordante est retirée. Une réponse de l’ancienne incarnation d’un nœud ne compte jamais. La consultation ne renouvelle pas le bail.

Le jeton de geste est la lettre `R` suivie d’un entier non nul sur 64 bits en notation canonique. Le premier numéro utilise un préfixe aléatoire fourni par le système. Le compteur croît au sein du processus et refuse de déborder. Il ne revient pas à zéro avec `STOP` ou `START`. Ce numéro sert à reconnaître un relevé, tandis que l’authentification des pairs distants relève de [mTLS](noeuds.md).

La passerelle conserve un seul relevé utilisable, avec son titulaire, son élection, la révision et l’identifiant de la publication, la séquence, la cue, son ordre de départ, la génération de son horloge et sa vitesse. Relire la même séquence sans changement, même après renouvellement du bail, conserve le numéro. Une consultation confirmée d’une autre séquence ou d’un état inactif le remplace ou l’efface. La première commande acceptée avec ce jeton le consomme, même si le réglage demandé est identique. Un nouvel ordre de départ, une autre élection, une édition du spectacle, un relâchement global ou une déconnexion empêchent de réutiliser l’ancien relevé.

Les jetons locaux du type `1:0` sont refusés dans les commandes publiques de répétition. Inversement, un jeton de répétition est inutilisable sur le moteur local. La forme CLI historique `CLUSTER EXEC titulaire génération HOLDSEQ séquence ON|OFF` sans jeton agit sur la lecture courante au moment où la passerelle l’accepte. Utiliser la forme gardée pour tout geste reposant sur un écran. `RATESEQ` exige toujours la garde. `LOADCUE`, les modifications du spectacle et les commandes de sortie restent exclues de la répétition.

## Refus et reprise

Un refus de forme, de jeton, de capacité ou d’autorité avant application laisse intacts le curseur de restitution et l’historique. Tant que la séquence et le contexte restent inchangés, on peut relire puis corriger la saisie. Le contrôle du bail continue à tenir compte du temps écoulé.

Après l’application à la référence, la passerelle conserve l’ordre effectivement exécuté, sa date et la garde interne de départ et d’horloge. Le coût est calculé sur cet ordre, avec le forfait de 256 octets par entrée et le plafond de 64 Mio. La consultation ne prend aucune place dans cet historique. Les commandes recomposées sont limitées à 400 octets. Les relais et les répliques contrôlent la même liste de formes admises.

Si les confirmations manquent après cette décision, la passerelle répond `ERR CLUSTER lecture consignée, bail perdu pendant la confirmation`. **Ne pas réexpédier l’ordre.** Vérifier le statut et rallier les nœuds manquants avec `JOIN`. Une copie neuve rejoue les ordres et les `TICK` dans leur ordre d’origine, sans les consultations. Chaque réglage reste lié à son départ d’origine. Une divergence de garde fait échouer le rattrapage. Après retour de la majorité, élire explicitement un titulaire puis relire l’horloge. Aucun ralliement ne délivre de bail.

Cette reprise suppose que la passerelle conserve son historique en mémoire. Après perte du processus, le fichier du spectacle ne permet pas de restaurer la conduite éphémère. Voir [la reprise de passerelle](reprise-passerelle.md). Les binaires des quatre participants et les relais mTLS doivent prendre en charge le même protocole.

## Vérifications reproductibles

~~~sh
cargo test --offline --locked -j2 --bin lanterne cluster::
cargo test --offline --locked -j2 --test cluster_rate --test sequence_rate --test sequence_hold --test journal_node --test quorum
cargo build --offline --locked -j2 --release --bin lanterne
python3 -B tests/cluster_rate.py
python3 -B tests/cluster.py
python3 -B tests/node_gateway.py
python3 -B tests/node_transport.py
~~~

Les essais Rust injectent les dates, notamment 99 et 100 ms d’âge, l’expiration exacte, la saturation du journal, les changements de génération et le passage du FOLLOW avec une fraction de milliseconde. Le test CLI vérifie trois processus par tubes, puis trois pairs TLS sur des ports éphémères de `127.0.0.1`. Il simule aussi la disparition des trois réponses après acceptation par les répliques, puis vérifie après ralliement la vitesse obtenue et le coût d’une seule opération. Ces essais restent locaux et ne qualifient aucune sortie physique ni un réseau de spectacle.
