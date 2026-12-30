# E7 · Autorité de sortie à trois voix

**Une seule passerelle locale décide de la sortie.** Elle possède l’unique instance active de `Quorum`, sérialise les appels et fournit une même horloge monotone en millisecondes. Les trois nœuds passifs sont reliés directement à cette passerelle. Aucun nœud ne peut émettre par une autre voie. La perte d’un lien doit être signalée à la passerelle dès sa détection.

Le module `src/quorum.rs` conserve en mémoire les numéros de révision, les votes et le droit d’émettre. Le journal canonique et sa validation restent sous la responsabilité de l’éditeur et des processus de réplique. Voir [les contrôles de réplication](replication.md). Les règles ci-dessous ont été testées sur horloge simulée. Elles n’établissent pas une tolérance à la panne de la passerelle ou du disque.

## Publication ordonnée

1. Créer un nœud avec `connect(node, now)`, où `node` vaut 1, 2 ou 3. Garder l’incarnation retournée avec le canal de cette connexion. Toute reconnexion retire les votes précédents, même si le numéro de nœud reste identique.
2. La passerelle associe à chaque tentative un `Snapshot { revision, id }` et conserve les octets exacts correspondants. L’identifiant est un compteur local strictement croissant. Il ne mesure pas le contenu. Pour une même paire, les octets doivent rester immuables.
3. `propose(snapshot, now)` ouvre une publication. La première peut reprendre une révision existante. La suivante doit valoir exactement la dernière révision engagée plus un, même si une annulation a raccourci le journal. Une seule proposition peut être en attente. Sa répétition à l’identique conserve les votes.
4. Chaque nœud prépare une copie distincte de sa révision active. Après relecture, réencodage et comparaison intégrale des octets reçus par la passerelle, appeler `ack(node, incarnation, snapshot, now)`. Un nœud en retard doit d’abord confirmer l’instantané complet de la dernière révision engagée. Une réponse tardive d’une ancienne connexion est refusée.
5. Le premier vote laisse active la révision précédente. Le deuxième vote distinct pour la même paire engage la publication et vaut `Ok(true)`. Toutes les autres confirmations acceptées valent `Ok(false)`, y compris le rattrapage du troisième nœud. Les nœuds qui n’ont pas voté doivent se remettre à jour avant de participer à nouveau. La passerelle doit faire appliquer la décision aux processus et retirer toute liaison dont l’application reste incertaine avant d’émettre.
6. `cancel(snapshot, now)` abandonne uniquement la proposition correspondante avant majorité. Les copies engagées restent disponibles. La révision peut être représentée avec un nouvel identifiant. Le précédent reste consommé et ses votes tardifs sont refusés. Après majorité, une correction impose une nouvelle révision.

## Droit de sortie

| Appel | Règle |
|---|---|
| `elect(node, now)` | Le candidat doit compter parmi au moins deux nœuds connectés à jour. En l’absence de bail actif, la passerelle alloue une nouvelle génération et un bail de 500 ms. |
| `renew(node, generation, now)` | Prolonge le même bail pour 500 ms à compter de l’appel, avant son échéance et avec majorité. |
| `resign(node, generation, now)` | Retire le bail indiqué sans toucher au journal. Une ancienne génération ne peut pas révoquer son successeur. |
| `disconnect(node, now)` | Invalide la connexion du nœud et son vote préparé. La perte du maître ou de la majorité révoque le bail immédiatement. |
| `status(now)` | Actualise les délais et rend une observation. `nodes[0]` décrit le nœud 1, `ready()` compte les nœuds à jour, `votes()` les voix préparées et `eligible(node)` vérifie la candidature. |
| `frame(node, generation, snapshot, serial, created_ms, now)` | Valide et consomme un numéro de lot d’univers juste avant transmission. L’autorisation vaut pour ce seul lot. |

La passerelle vérifie le bail sur chaque appel. À l’instant exact de son échéance, l’ancien jeton a déjà perdu son autorité. Le changement de révision retire aussi le bail si le maître n’a pas participé à la majorité. Une reconnexion ou un rattrapage ne restaure jamais un bail retiré. Une nouvelle élection explicite est indispensable. Une horloge qui recule invalide le bail et entraîne une erreur. Il faut retrouver au moins la dernière date observée pour reprendre les opérations.

Le numéro `serial` est attribué globalement par la passerelle et doit croître strictement, y compris entre deux générations. La première valeur peut être zéro. Les trous sont admis. `created_ms` et `now` proviennent de la même horloge locale. Un lot doit être créé au plus tôt lors de l’élection ou du dernier engagement, sans antidater le lot précédent. Son âge doit être inférieur à 100 ms, soit quatre périodes à 40 Hz. Une date future est refusée. Les fenêtres de 100 ms et 500 ms sont des paramètres du banc, à qualifier avant usage sur le terrain. Les dépassements de compteur ou d’échéance sont refusés.

Un numéro accepté est consommé même en cas d’échec du transport qui suit. Le module garantit au plus une autorisation pour ce numéro dans cette passerelle. La livraison, l’ordre de réception et l’effet sur des équipements distants restent hors de cette garantie.

## Reprise

`Quorum::default()` démarre sans lien, publication ou bail. `Quorum::recover(generation, committed, last_serial)` initialise un point de départ vérifié avec des canaux neufs. Les trois paramètres seuls ne décrivent pas les incarnations antérieures ni les identifiants annulés. L’utiliser uniquement lorsque ces informations ne sont pas nécessaires et que les anciens canaux sont définitivement fermés.

Pour conserver les compteurs existants sur la même base de temps, utiliser `Quorum::restart(dernier_status)`. La reprise préserve l’horloge, les incarnations, la génération, l’identifiant maximal déjà affecté, la révision engagée et le dernier lot. Elle abandonne toute proposition et repart en retrait avec zéro connexion. Reconnecter, vérifier les instantanés et élire à nouveau.

Le module ne stocke aucun point de reprise durable. Restaurer une observation obsolète pourrait réutiliser un numéro déjà consommé. Une passerelle de production devrait conserver ses compteurs et la décision d’engagement durablement avant d’en publier les effets, exclure l’ancienne passerelle et contrôler la disponibilité réelle des processus. Le modèle ne comporte ni détecteur de panne autonome, ni horloges de machines indépendantes, ni modification dynamique du collège de trois nœuds. Un lien reste déclaré présent jusqu’à indication contraire. La garantie dépend de la remontée des ruptures, de la vérification des copies et de l’absence de tout autre chemin d’émission.

## Vérification du module

```sh
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked --test quorum
cargo clippy --offline --locked --test quorum -- -D warnings
```

Les essais couvrent les 27 combinaisons de nœuds absents, à rattraper ou à jour, les six ordres de vote, les pertes de liens, la guérison, les annulations, les réponses tardives et les limites de `u64`. Un parcours supplémentaire explore les 20 736 suites de quatre opérations parmi douze transitions de connexion, d’élection et de durée de bail. Après chaque transition, il tente les trois identités avec toutes les générations délivrées et la prochaine valeur non délivrée. Les tentatives utilisent des numéros de lot distincts afin de détecter une seconde autorité éventuelle indépendamment du filtre de doublons. Cette exploration est limitée à la profondeur et aux opérations indiquées.
