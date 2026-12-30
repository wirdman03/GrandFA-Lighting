# Réveil et mesure du rendu à 40 Hz

Le moteur conserve sa grille de 25 ms. Une commande peut interrompre une attente. Avant de produire une trame, la boucle relit l’heure monotone et vérifie que l’échéance est atteinte. Si plusieurs périodes sont passées, le rendu calcule une seule trame à la position courante et reprend à la première échéance future de la grille.

Les seuils de la [recette d’endurance](endurance.md) restent applicables, notamment zéro période sautée et une borne du 99ᵉ centile du retard de départ de 5 ms au maximum. Les nouvelles mesures de réveil servent au diagnostic. Aucun réglage du système, mode temps réel, changement global de résolution des minuteurs ou attente active n’est requis.

Le [relevé du pupitre](cadence-moteur.md) conserve les huit derniers départs en retard d’au moins une période, y compris sans instrumentation de laboratoire.

## Témoin Mach expérimental sur macOS

Pour comparer le réveil du rendu avec un réveil distinct à la même cadence, l’essai peut lancer le moteur avec la variable d’environnement `LANTERNE_MACH_WATCH=1`. Elle est absente par défaut. Aucun réglage de démarrage ou d’interface ne l’active. Exemple à partir du moteur compilé selon la [recette de durée](endurance.md).

```sh
LANTERNE_MACH_WATCH=1 python3 -B tests/endurance.py 28800 --engine .tmp/moteur-mesure
```

Seul le fil de ce témoin demande à Mach un budget de calcul de 500 µs, une contrainte de 1 ms et une période de 25 ms. La [documentation du planificateur Apple](https://developer.apple.com/library/archive/documentation/Darwin/Conceptual/KernelProgramming/scheduler/scheduler.html) et la [définition de la politique XNU](https://github.com/apple-oss-distributions/xnu/blob/main/osfmk/mach/thread_policy.h) précisent les unités. Le noyau peut ignorer l’indicateur de préemption, refuser la demande ou retirer cette priorité. Le [code d’application des politiques de fil](https://github.com/apple-oss-distributions/xnu/blob/main/osfmk/kern/thread_policy.c) explique aussi la réinitialisation de la qualité de service. Le fil de rendu, les entrées, le réseau et le stockage conservent leurs politiques habituelles.

Le témoin dort jusqu’à l’échéance augmentée de 600 µs. Si la boucle principale n’a pas signalé le départ de cette période, il lui adresse un événement dédié. Aucune donnée de spectacle ou de commande ne traverse ce canal. Le moteur conserve sa propre horloge et ses compteurs. Le témoin ne crée aucune trame et il saute lui aussi les périodes passées. Sa boucle ne prend aucun verrou applicatif et n’effectue ni allocation, ni rendu, ni sortie de spectacle. Elle s’arrête avec le moteur. Une erreur désactive cette aide, la minuterie normale reste en place.

| Relevé | Interprétation |
|---|---|
| `watch_enabled`, `watch_active`, `watch_error` | Témoin demandé avec une file disponible, boucle en fonctionnement, code d’erreur éventuel. Une boucle active ne prouve pas que la priorité demandée a été maintenue. |
| `watch_samples`, `watch_skips`, `watch_max_us` | Nombre d’observations, périodes manquées et retard maximal par rapport à l’échéance du témoin. |
| `watch_posted`, `watch_received` | Notifications envoyées puis relevées dans la file. Elles peuvent être regroupées. Leur quantité ne prouve pas que le moteur a été accéléré. |

Le banc d’endurance refuse une campagne avec témoin demandé s’il manque, s’il saute des périodes, s’arrête ou signale une erreur. Les critères du rendu demeurent inchangés. Le test `tests/watch_clock.py` met uniquement son moteur jetable en pause et contrôle que les deux mesures rapportent les trous. Il vérifie également le fonctionnement normal sans variable et le repli si le système refuse la demande.

## Deux instants de mesure

Le premier relevé suit le retour de l’attente sur un événement du système ou sur le canal des commandes. Le second précède le calcul d’une trame. Entre les deux, le système peut suspendre le fil, une commande peut être traitée ou la boucle peut reprendre son attente.

| Champ de `STATS` | Lecture |
|---|---|
| `wake_due` | Nombre de retours observés à l’échéance ou après celle-ci. |
| `wake_early` | Retours anticipés, notamment les commandes et les réveils intermédiaires du repli standard. Ils sont exclus de l’histogramme des retards de réveil. |
| `wake_channel` | Nombre de recours à l’attente sur le canal Rust. |
| `wake_skipped` | Somme des périodes complètes de retard déjà constatées aux retours d’attente. |
| `max_wake_late_us`, `p99_wake_late_upper_us` | Retard maximal et borne haute du 99ᵉ centile des `wake_due`, en microsecondes. |
| `ticks`, `max_frame_gap_us`, `max_replace_us` | Nombre de trames calculées, plus grand intervalle entre deux départs et coût maximal de publication d’une version pendant un rendu. |
| `max_late_us`, `p99_late_upper_us` | Mêmes mesures sur tous les départs de trame, y compris ceux lancés sans attente préalable. |
| `worst_phase`, `worst_at_ms` | Dernière opération avant le premier départ ayant atteint le maximum arrondi, puis sa date en ms depuis le lancement. 0 désigne l’attente, 1 une commande et 2 une trame. La valeur initiale est 0. |
| `max_late_after_wait_us`, `max_late_after_command_us`, `max_late_after_frame_us` | Plus grand retard de départ selon la dernière opération. La durée d’exécution des commandes et des trames reste dans `max_command_us` et `max_frame_us`. |

Le même instant maximal est détaillé par `worst_at_us`. Les retards des deux départs précédents sont dans `prev2_late_us` et `prev_late_us` (zéro avant la première trame). `next_late_us` renseigne le premier départ suivant quand `next_known=1`. Chaque record remplace ces voisins. Ils sont issus de la boucle de rendu, indépendamment de la fréquence de lecture de `STATS`.

Quand l’attente précède le record, `worst_wait_budget_us` indique le temps qui restait juste avant la demande et `worst_wait_late_us` le temps dépassé au retour. Les deux temps se comparent à l’échéance réellement transmise au minuteur. Un départ tardif peut aussi inclure une part d’espacement volontaire après le départ précédent. Le retard total sur la grille ne permet donc pas de déduire le temps de traitement après le réveil. Le champ `worst_wait_kind` distingue l’absence d’attente enregistrée (0), le minuteur (1), une commande (2), le témoin (3), une interruption (4), un retour sans indicateur (5) et le canal Rust (6). En cas d’événements simultanés, le premier indicateur dans cet ordre prévaut. Aucun de ces codes ne détermine à lui seul la cause d’un retard.

### Grille de rendu et espacement minimal

Le rendu reste fixé à une grille de 25 ms. Après un retard, la prochaine trame doit aussi commencer au moins 23 ms après la précédente. La plus tardive des deux dates devient l’échéance de réveil. `worst_spacing_us` donne le décalage entre ces deux références pour le départ le plus tardif sur la grille. `worst_gate_late_us` mesure son retard au-delà de l’échéance de réveil. L’espacement est arrondi vers le bas et les deux retards maximaux vers le haut. La somme peut différer de `max_late_us` d’une microseconde.

- `max_gate_late_us` retient la valeur la plus élevée sur toutes les trames. Elle peut appartenir à un autre départ.
- `gate_skipped` compte les périodes entières de 25 ms au-delà des échéances de réveil. Ce compteur est déjà inclus dans `missed`. La grille nominale, le débit exigé et le verdict de conduite ne changent pas.
- Pour une attente qui se termine en retard, l’écart entre `worst_gate_late_us` et `worst_wait_late_us` approche le délai entre le retour et le départ de trame. Si l’attente a fini en avance, le second champ vaut zéro et ne suffit pas pour mesurer ce délai.
- En mode `LANTERNE_LAB_WORK=1`, chaque entrée du tampon de huit incidents porte aussi `gateN_spacing` et `gateN_late` en microsecondes tronquées. Le lecteur refuse les valeurs partielles ou incompatibles avec le nombre de périodes comptées, y compris lorsque le tampon a tourné. Les horloges témoins utilisent seulement l’intervalle de retard au-delà de l’espacement, les anciens relevés sans ces champs gardent leur fenêtre d’origine.

Exemple contrôlé sur une grille partant de zéro. Des départs à 36 353 puis 70 243 µs reportent l’échéance du troisième départ de 75 000 à 93 243 µs. Un réveil à 105 255 µs et un départ à 105 256 µs donnent 30 256 µs de retard sur la grille, dont 18 243 µs d’espacement et 12 013 µs après l’échéance. Une période manque. Le délai estimé entre réveil et départ est de 1 µs.

### Origine des horloges

Sur Mac, `mach_origin_us` est une estimation de la borne basse de l’instant du démarrage sur l’horloge Mach commune à cette machine, exprimée en microsecondes et bornée par deux lectures espacées de `mach_span_us` au plus, aux arrondis près. Deux enregistrements du même démarrage système peuvent comparer la somme de cette origine et de `worst_at_us`. Cette somme n’est ni une date UTC ni une référence partagée entre deux machines. Sur les autres systèmes ces deux champs Mach valent zéro.

Une commande disponible dès la lecture immédiate du canal natif ne produit pas d’observation d’attente. Une échéance déjà atteinte à l’entrée de `wait` non plus. Le repli Rust peut se réveiller 6 ms avant l’échéance lorsqu’il reste plus de 7 ms. Le dernier intervalle est alors attendu à nouveau, sans boucle active.

Les deux histogrammes utilisent des classes de 100 µs, une classe distincte pour le zéro et une classe de dépassement au-delà de 25 ms. Dans cette dernière classe, la borne haute est le maximum effectivement observé. Un histogramme vide retourne zéro. Les compteurs saturent sans revenir à zéro.

**Ne pas additionner `wake_skipped` à `missed`.** Le premier mesure une partie du même phénomène. La référence de verdict reste `missed`, somme de `skipped_after_wait`, `skipped_after_command` et `skipped_after_frame`. Un retard important observé dès le réveil peut venir de l’ordonnancement ou d’une suspension du processus. Deux maxima cumulés peuvent aussi décrire des incidents différents.

## Pilotes

| Champ | Portée |
|---|---|
| `native_timer`, `interactive_qos` | Voie native actuellement disponible, puis demande de niveau de service interactif reçue sur le fil du rendu macOS. |
| `timer_absolute`, `timer_relative` | Nombre de demandes d’armement du minuteur dans chaque mode. |
| `timer_reused` | Attentes macOS reprenant la même échéance déjà armée après un événement intermédiaire. |
| `timer_pair_max_ns` | Plus grand intervalle mesuré en nanosecondes entre les deux lectures Mach de la même conversion. |
| `timer_inputs`, `timer_fired` | Retours explicitement identifiés comme notification de commande ou expiration du minuteur, sous macOS, Linux et Windows. Plusieurs notifications peuvent être regroupées. |
| `timer_interrupts` | Attentes macOS ou Linux interrompues par `EINTR`. La boucle revérifie l’échéance. |
| `timer_timeouts`, `timer_faults`, `timer_last_error` | Expirations du délai de garde, erreurs système du minuteur et code de la dernière erreur. Après une erreur, le canal Rust prend le relais durant une seconde avant une nouvelle tentative. |

Les champs sans objet ou non exposés par le pilote valent zéro. Sous Linux, l’attente commune de `timerfd` et `eventfd` peut observer les deux descripteurs simultanément. Son résultat agrégé alimente les mesures de réveil communes. Les deux compteurs `timer_inputs` et `timer_fired` peuvent donc progresser au même appel.

### Attentes Linux sur minuteries retardées

Un essai dans une machine ARM64 sans disque ni carte réseau observe jusqu’à 10,229 ms de retard pour une attente de 25 ms avec `timerfd`, même sans lancer le moteur. Le même phénomène subsiste avec une échéance absolue, un délai de regroupement de 1 ns sur le processus de mesure ou une attente directe. Les attentes de 1 ms ont un retard inférieur à 0,7 ms dans ces séries. Ces mesures isolent un comportement du banc virtualisé. Elles ne déterminent pas sa cause exacte.

Le moteur garde une attente unique tant que les échéances sont tenues. Si une expiration après au moins 6 ms d’attente atteint 2 ms de retard, le prochain délai supérieur à 3 ms est fractionné. Le minuteur attend deux tiers du temps restant, le moteur relit l’heure ainsi que les commandes, puis réarme si nécessaire. Pour une période de 25 ms il faut au maximum trois attentes sans interruption. Les appels restent bloquants. La boucle ne produit aucune trame avant son échéance. Après 240 expirations longues sans retard significatif elle revient au fonctionnement simple. `timer_segments` compte les attentes raccourcies. Aucun réglage du système ni de l’ordonnanceur n’est appliqué par Lanterne.

Le témoin Mach facultatif est réservé au rendu. L’horloge de sortie MIDI conserve sa propre cadence, même si le banc d’endurance active cette option.

### macOS

Le pilote associe une seule échéance à `EVFILT_TIMER` avec `NOTE_ABSOLUTE | NOTE_MACHTIME | NOTE_CRITICAL`. Sans `NOTE_MACHTIME`, le noyau interpréterait une date absolue dans le calendrier civil. `NOTE_CRITICAL` demande au système de réduire le regroupement des réveils. La demande de qualité de service interactive du fil de rendu reste inchangée. Les définitions sont celles de [sys/event.h](https://github.com/apple-oss-distributions/xnu/blob/main/bsd/sys/event.h) et du [filtre de minuteur XNU](https://github.com/apple-oss-distributions/xnu/blob/main/bsd/kern/kern_event.c).

Pour chaque nouvelle échéance, deux lectures de `mach_absolute_time()` encadrent une lecture de `Instant::now()`. Le délai restant est converti en unités Mach en multipliant les nanosecondes par `denom`, puis en divisant par `numer` avec arrondi supérieur. Le module ajoute ce délai à la seconde lecture. Il n’accède jamais à la représentation interne d’`Instant`. [Apple décrit le rapport de conversion](https://developer.apple.com/library/archive/qa/qa1398/_index.html).

Lanterne utilise exceptionnellement un minuteur relatif si la paire est inversée, si sa durée dépasse 50 µs, si le rapport est invalide ou si la date ne tient pas dans le champ signé. Il recalcule alors le délai. Les deux modes utilisent des identifiants distincts car `filt_timertouch` dans XNU refuse de modifier `NOTE_ABSOLUTE` sur une inscription existante. Un refus `EINVAL` du mode absolu fait conserver le mode relatif lors des nouvelles tentatives. Le délai de garde laisse 10 ms supplémentaires.

Une notification `EVFILT_USER` laisse le minuteur actif. Tant que l’échéance n’a pas changé, le prochain appel attend l’inscription existante. Un ancien minuteur de l’autre mode peut se signaler entre-temps. Le moteur contrôle à nouveau la date avant chaque trame.

### Comparaison macOS sur un mot atomique

Le chemin par défaut reste la file kqueue. Sur macOS 14.4 ou ultérieur, `LANTERNE_MACH_WAIT=address` demande une comparaison avec les fonctions publiques [d’attente et de signalement sur adresse](https://github.com/apple-oss-distributions/libplatform/blob/main/include/os/os_sync_wait_on_address.h). La [mise en œuvre Apple](https://github.com/apple-oss-distributions/libplatform/blob/main/src/os/lock.c#L1296-L1327) documente le passage à l’attente du noyau. Les deux symboles doivent être disponibles et la conversion des échéances possible. Sinon le pilote par défaut est conservé. Le test d’endurance demandé avec ce mode exige `address_wait=1`, zéro faute de notification et de minuteur et au moins 39 attentes absolues par seconde en moyenne.

Le producteur place la commande dans le canal et incrémente le compteur avant de signaler. Le consommateur charge la génération **avant** sa dernière tentative de lecture du canal. Si la génération a changé avant l’attente, la comparaison évite de dormir avec une commande déjà disponible. Si le changement arrive ensuite, le signal réveille l’attente. Les notifications ne contiennent aucune commande et peuvent fusionner. Les 32 bits bas suivent les commandes, les hauts les avis du témoin facultatif. Seule la comparaison des 64 bits participe au réveil. Le débordement de la partie basse peut donner un avis de témoin supplémentaire dans les statistiques. Une notification sans destinataire endormi est normale. Les autres erreurs de signalement incrémentent `address_faults`. Une éventuelle erreur d’attente utilise le repli sur canal décrit plus haut.

```sh
LANTERNE_MACH_WAIT=address python3 -B tests/endurance.py 120 --interval 30 --engine .tmp/moteur-mesure
```

### Veille du système

- Sur macOS, [Rust 1.85 emploie CLOCK_UPTIME_RAW](https://github.com/rust-lang/rust/blob/1.85.0/library/std/src/sys/pal/unix/time.rs). Cette horloge et `mach_absolute_time` excluent le temps passé en veille. Le pilote n’emploie pas l’époque Mach continue. Il ne conserve aucune estimation d’écart entre les deux horloges d’une échéance à la suivante.
- Sous Linux, [CLOCK_MONOTONIC](https://man7.org/linux/man-pages/man2/timerfd_create.2.html) exclut également la suspension du système.
- Sous Windows, [Rust utilise QueryPerformanceCounter](https://github.com/rust-lang/rust/blob/1.85.0/library/std/src/sys/pal/windows/time.rs), qui [inclut la veille](https://learn.microsoft.com/en-us/windows/win32/sysinfo/acquiring-high-resolution-time-stamps). Depuis Windows 8, [SetWaitableTimer en mode relatif](https://learn.microsoft.com/en-us/windows/win32/api/synchapi/nf-synchapi-setwaitabletimer) exclut la veille. Le délai restant peut donc s’écouler après la reprise. Au retour de l’attente, la boucle relit l’horloge Rust et saute les périodes dépassées. L’intervalle reste négatif en unités de 100 ns, arrondi au-dessus de la durée demandée. La garde d’attente reste fixée à 40 ms.

Ces différences concernent la suspension du système. Une simple pause d’exécution du processus peut créer du retard sur les trois systèmes. Aucun de ces mécanismes ne réveille physiquement une machine endormie et aucun ne garantit un délai maximal sous charge.

## Vérifications isolées

```sh
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked --bin lanterne cadence::
cargo clippy --offline --locked --all-targets -- -D warnings
```

Les tests couvrent les limites exactes des périodes, les compteurs saturés, les horloges décalées et une veille simulée de six heures, les conversions fractionnaires, les retours anticipés et la reprise après une erreur système. Sous macOS, un témoin local vérifie la conservation du minuteur lors de notifications successives et le passage au repli relatif.

Deux mesures isolées de trois secondes sur Mac, sans rendu ni changement de qualité de service, ont compté chacune 120 échéances à 40 Hz et 24 commandes. Les deux versions ont observé zéro saut et une borne du 99ᵉ centile de 100 µs. La nouvelle version a compté 120 armements absolus, 24 réutilisations, 24 retours anticipés et zéro expiration de garde. Ces observations valident le chemin d’attente et ses compteurs. Elles ne permettent pas de conclure à une amélioration sous la charge de la campagne longue.

## Attentes Windows et échéances MIDI

Sous Wine 10 x64 avec un noyau Debian ARM64 isolé, la création du minuteur haute résolution réussit. Des attentes demandées de 8,2 ms ont cependant dépassé leur échéance de plus de 4,167 ms dans 28 essais sur 100. À 10 ms, 10 sur 100 ont dépassé cette limite. Ce relevé porte sur les appels individuels et ne mesure aucune interface MIDI physique.

Le moteur et les deux horloges MIDI sous Windows gardent l’échéance absolue inchangée. Si plus de 12 ms restent, le prochain réveil est demandé à la moitié du délai. Sinon chaque attente dort jusqu’à 4 ms, dans la limite du temps restant. Après chaque réveil, la boucle relit le temps monotone et les commandes. La dernière fraction peut être inférieure à 4 ms. Ce chemin n’utilise ni attente active ni modification de la résolution globale de l’hôte. Les compteurs de réveils anticipés incluent ces échéances intermédiaires.

Sur la même machine virtuelle, 10 séries sur 25 avaient échoué avant modification, puis 6 sur 25 avec le diagnostic enrichi des pertes. Après modification, deux séries de 25 et 100 exécutions des six essais de sortie MTC sur port mémoire ont réussi. Les limites d’admission et les refus de messages expirés restent identiques. Vérifier la répartition des réveils, la charge et la sortie sur un Windows natif avant de qualifier cette plateforme.

## Quatre nouvelles mesures après optimisation de la fusion

| Ordre | Paquets/s | Retard p99 au plus | Retard maximal | Construction maximale |
|---|---:|---:|---:|---:|
| A1 | 320,0239 | 0,1 ms | 7,129 ms | 9,710 ms |
| B2 | 320,0441 | 2,1 ms | 4,809 ms | 5,421 ms |
| B3 | 319,9965 | 2,1 ms | 9,900 ms | 16,043 ms |
| A4 | 320,0129 | 0,1 ms | 8,046 ms | 10,876 ms |

Chaque essai court satisfait les seuils. Aucun paquet perdu ou mal formé, aucune trame du moniteur écartée, aucune période sautée et aucun défaut de minuteur. Le p99 de l’intervalle d’affichage vaut 100 ms avec A et 102 ms avec B. La fréquence des incidents des campagnes de huit heures ne permet pas de conclure à leur disparition après huit minutes. Conserver kqueue par défaut.

## Essai macOS à priorité de fil fixe

L’option de laboratoire `LANTERNE_LAB_RR37=render` conserve kqueue et demande au seul fil de rendu `SCHED_RR` de base 37. Ce niveau utilisateur reste distinct du mode à contraintes temporelles de Mach. Voir [l’ordonnanceur Darwin](https://developer.apple.com/library/archive/documentation/Darwin/Conceptual/KernelProgramming/scheduler/scheduler.html), [libpthread](https://github.com/apple-oss-distributions/libpthread/blob/main/src/pthread.c#L2794) et la [description des files de XNU](https://github.com/apple-oss-distributions/xnu/blob/main/doc/scheduler/sched_clutch_edge.md). Le lancement ordinaire conserve la classe interactive. Aucun réglage global ou persistant.

Le [contrôleur](../src/cadence/round_robin.rs) mémorise les paramètres du fil appelant, vérifie la politique et la base réellement observées et répète la lecture après 250 ms. Il mesure le temps processeur du fil aux passages de boucle espacés d’au moins 10 ms. Dépasser 50 ms de CPU dans la fenêtre déclenche une tentative de retour aux paramètres antérieurs. Cette limite réagit au passage suivant et ne peut interrompre une fonction bloquée. Le propriétaire seul tente de rétablir la politique à la destruction. Les compteurs `rr_requested`, `rr_active`, `rr_error`, `rr_restore`, `rr_checks` et `rr_cpu_us` donnent la demande, l’état effectif, les deux erreurs, le nombre de vérifications et le maximum CPU sur une fenêtre. Une valeur de restauration nulle pendant le fonctionnement indique seulement l’absence d’erreur enregistrée jusqu’ici.

Sur un Mac ARM64, trois fils de mesure peu chargés, sans synthèse de trame, ont attendu côte à côte toutes les 25 ms pendant 30 min. La classe interactive a sauté une période (maximum 27,172 ms, p99 77,8 µs). Aux bases fixes 37 et 47, aucune période sautée sur 72 000 et des maxima respectifs de 12,007 et 12,006 ms, avec p99 de 65,2 et 66,3 µs. Seule la base la plus basse a été retenue pour les essais du moteur.

| Passage | Paquets reçus | Retard maximal | Construction maximale | Vérifications de la base | CPU maximal par fenêtre |
|---|---:|---:|---:|---:|---:|
| A1 | 38 464 | 11 128 µs | 7 716 µs | — | — |
| B2 | 38 424 | 156 µs | 2 353 µs | 457 | 20 624 µs |
| B3 | 38 424 | 413 µs | 2 231 µs | 458 | 16 117 µs |
| A4 | 38 424 | 3 058 µs | 7 638 µs | — | — |

Les quatre passages ont un retard p99 au plus égal à 100 µs et un intervalle p99 du moniteur de 100 ms. Aucune perte ni période sautée. Ces essais courts justifient un [essai de huit heures](endurance.md) avec la même grille et les mêmes seuils. La variante pour le [banc MTC](mtc-banc.md) reste réservée aux tests.

```sh
cargo test --offline --locked --release --bin lanterne local_round_trip -- --ignored --test-threads=1
cargo build --offline --locked --release
LANTERNE_LAB_RR37=render python3 -B tests/endurance.py 28800 --interval 60
```

### Distinguer demande et activation

Les bancs `tests/bench.py`, `tests/sync.py` et `tests/av_endurance.py` contrôlent les deux relevés STATS si le réglage du rendu est demandé. Le moteur doit indiquer une demande acceptée et toujours active, sans erreur ni défaut de restauration observé. Le nombre de contrôles doit progresser entre les relevés. Le maximum CPU, initialement nul si la fenêtre vient de commencer, doit être positif à la fin, croissant ou stable et inférieur ou égal à 50 ms. Ces observations ont lieu pendant la vie du moteur. La trace du pilote UDP dispose en plus d’une confirmation après fermeture.

Sur le poste de développement, le lancement en tâche de fond par le shell a changé le résultat d’une sonde indépendante. La politique obtenue était bien RR mais sa base observée était 32 au lieu de 37, sur le fil principal comme sur un fil lancé ensuite. Le contrôleur a aussitôt rétabli la politique standard et signalé 1002. Sur trois essais de 60 secondes menés dans ces conditions, le dernier respectait les seuils de cadence avec la politique de repli. Il ne permet aucune conclusion sur RR37. La répétition courte vérifie que le banc retourne un échec même si la cadence est bonne. Lancer les comparaisons avec des processus enfants d’un même lanceur au premier plan et conserver les deux relevés. Ne pas modifier les priorités de la machine.
