# Localiser les remplacements d’images DMX

Le banc peut observer les instants où une image arrive, attend, est remplacée ou passe au pilote UDP. La trace est **désactivée par défaut**. Elle ne crée aucun réseau, aucune sortie et aucune autorisation. Elle concerne seulement les sorties unicast Art‑Net ou sACN dont les deux adresses sont dans la boucle locale IPv4. Les entrées, le multicast et les pairs du réseau de spectacle ne sont pas enregistrés.

## Collecte

Dans le lanceur du banc synthétique, définir `LANTERNE_LAB_DMX_TRACE=1` uniquement dans l’environnement du moteur enfant. Affecter son flux d’erreur à un fichier temporaire propre à cet essai. Le lecteur de la sortie standard reste inchangé. Le banc doit continuer à vérifier `NET TIMING`, les paquets reçus et ses seuils habituels.

~~~python
env = dict(os.environ, LANTERNE_LAB_DMX_TRACE="1")
with trace_path.open("xb") as log:
    proc = subprocess.Popen(
        [str(exe), "--exit-on-eof"], cwd=folder, env=env,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=log, text=True, encoding="utf-8")
    # Pilotage et lecture habituels des réponses du moteur.
    # Fermer le tube et attendre la fin de cet enfant avant de lire log.
~~~

Le moteur ne choisit aucun fichier. Il ne produit les lignes `DMXTRACE` qu’à la destruction du côté rendu après l’arrêt normal, par `QUIT` ou fermeture du tube avec `--exit-on-eof`. Un `NET OFF` ne produit aucune ligne et conserve le diagnostic des générations retirées. Éviter un tube d’erreur sans lecteur. Une interruption brutale, un disque indisponible ou une sortie tronquée peuvent laisser un rapport incomplet. Vérifier la dernière ligne et le décompte des lignes reçues.

### Format v1

Chaque ligne ASCII commence par `DMXTRACE v=1` puis des champs `clé=valeur` séparés par des espaces. Lire les champs par nom. Les horodatages sont les microsecondes de l’horloge monotone depuis l’initialisation de cette sonde plus un. La valeur zéro signale un instant indisponible. Les durées sont en microsecondes entières. Une différence entre deux instants tronqués peut différer d’une microseconde d’une durée chronométrée directement.

| Champ `type` | Interprétation |
|---|---|
| `begin` | `capacity=16` générations, `ring=32` événements par catégorie et `slow_us=2000` pour la sélection des exemples lents. `skipped` dénombre les publications générales manquées au verrou de la table. `omitted` compte les armements admissibles au-delà de la capacité. |
| `summary` | Une ligne par couple `slot generation`. Date d’armement `armed_us`, compteurs et extrema. |
| `event` | Un événement lié à ce couple. Les champs `job` et `replaced` sont des numéros locaux à cette génération. `replaced` désigne l’image écartée, ou zéro. |
| `end` | `summaries` et `events` doivent correspondre au fichier. `evicted` donne le nombre d’anciens événements sortis des trois historiques bornés. |

Le rapport n’enregistre ni trame, ni valeur de canal, ni univers, ni nom de machine, ni adresse IP, ni port, ni CID, ni texte du spectacle. Les identifiants de génération et de ligne servent à recouper les relevés de laboratoire. Les erreurs système sont classées sans leur texte.

## Lorsqu’une image est remplacée

Chercher `kind=replace`. Le moteur possède une seule place par liaison. Dès qu’une image plus récente est admise, la précédente encore en attente est définitivement écartée. L’horodatage `decision_us` est pris sous le verrou déjà acquis, juste avant remplacement et avant copie des nouveaux niveaux. L’instant de l’image écartée est `victim_frame_us`. Sa copie avait été achevée à `victim_ready_us`. Son âge et la durée écoulée depuis cette copie sont `victim_age_us` et `victim_wait_us`.

1. Comparer `decision_us` avec `eligible_us`, la prochaine date de prise admissible connue. Si la décision est strictement antérieure, la cadence ou la garde de réarmement suffit à expliquer le remplacement. Vérifier `gate_us` et `gate_reason` dans l’intervalle propre à la victime. Une ancienne observation peut précéder cette image.
2. Lire `victim_signal_us` et `victim_signalled_us`, qui encadrent l’appel de réveil après libération des verrous. Un signal tardif par rapport à `victim_ready_us` oriente vers la fin de la publication, éventuellement d’autres liaisons du même tour. `victim_seen_us` indique la première visite ayant constaté une image en attente pendant cet intervalle, si elle a été observée.
3. Regarder `phase`, `phase_us` et `phase_slot`. Le fil peut encore attendre (`park`), revenir de son attente (`awake`), traiter une sortie (`output`), appeler UDP (`send`), vider la réception (`drain`) ou terminer (`end`). Une autre ligne peut partager sa socket. `moving` signale une transition concurrente, sans nouvelle tentative de lecture. `init` indique une phase encore inconnue.
4. Pendant `park`, `park_us + request_us` donne la borne visée du délai demandé. Une décision après cette borne prouve que le fil n’a pas encore marqué son retour. `wake_us` peut alors appartenir à l’attente précédente. Pour une attente terminée, `oversleep_us` mesure l’excédent sur sa durée demandée. On ne peut pas attribuer ce délai au noyau seul.
5. Recouper avec les lignes du même `job`, notamment `after_replace` si cette nouvelle image a pu partir, ainsi qu’avec les prises lentes et la plus ancienne prise de la génération. Si la nouvelle image est aussi remplacée, suivre `replaced` jusqu’à la suivante. Les catégories sont imprimées séparément, dans l’ordre interne de chaque historique.

L’indice `gate_reason` vaut 0 sans observation, 1 pour l’écart minimal des départs, 2 pour l’attente du réarmement synchronisé, 3 pour l’échec de prise du verrou de la boîte par le consommateur et 4 pour une date d’image encore future. Un échec de `try_lock` ne passe aucune durée en attente bloquante. Le prochain tour fera une nouvelle tentative sur l’image alors disponible.

### Exemple discriminant

Avec une première image datée de 0 ms et prise à 21 ms, la prochaine prise est permise à 44 ms au plus tôt. Si les deux images suivantes arrivent à 25 et 43 ms, la deuxième doit être remplacée. Les réveils peuvent tous fonctionner. La troisième image part à 44 ms dans le test synthétique, sans double envoi. À 40 Hz, le pas nominal de 25 ms ne laisse que 2 ms de marge au-dessus du minimum de 23 ms. Une variation de date du rendu ou un retard du consommateur peuvent donc se cumuler.

### Attendre la fin de la garde d’émission

À 40 Hz, la marge nominale entre une image et la suivante vaut 25 − 23 = 2 ms. Lorsqu’une sortie attend sa date de départ et que la prochaine échéance commune est à plus de 8 ms et à moins de 10 ms, le pilote laisse ces 2 ms à la dernière attente. Il le fait seulement si aucune entrée, découverte, surveillance ou autre liaison n’impose un délai plus court. Le contrôle de l’heure et de la dernière image se répète à chaque réveil, y compris après une notification. Le minimum de 23 ms reste entier. La mise en attente est interruptible et la limite au repos reste de 8 ms.

Le test volontaire suivant compare les deux répartitions sur le même fil avec des datagrammes simulés. Pour chacun des deux protocoles, 128 paires alternent l’ordre de passage. Seules les dernières 8,606 ms de la garde utilisent le temps réel. La date de concurrence est imposée par le scénario. Une perte dans l’une des variantes fait échouer cet essai court.

```sh
cargo test -j1 --offline --locked --release --bin lanterne \
  net_dmx::worker::trace_worker_tests::compare_433_waits_in_memory \
  -- --test-threads=1 --exact --ignored --nocapture
```

Les lignes `DMX MEMORY` indiquent le partage précédent avec `tail=0` et la réserve de 2 ms avec `tail=1`. Les colonnes `p95_us` et `max_us` mesurent le retard à l’échéance. `waits` compte les attentes réellement demandées et `replaced` les remplacements. Cette comparaison locale ne valide ni un pilote physique ni une conduite de trente minutes.

## Lire les compteurs et les instants

- `submitted taken contention replaced blocked stale max_age_us` reprennent les compteurs de `NET TIMING` à la fermeture de la génération. `dropped errors fault` proviennent des compteurs réseau. Une boîte encore pleine à l’arrêt peut expliquer un écart entre publications et prises. Les datagrammes et les images ne se comptent pas de la même façon. Le sACN peut omettre des niveaux inchangés, émettre un marqueur ou terminer un flux.
- `frame_us` est l’instant de début du rendu, `ready_us` celui de la fin de copie de cette ligne, avant publication du signal de disponibilité. `render_us` couvre le travail avant la tentative sur cette boîte, y compris les sorties précédentes du rendu. `publish_us` inclut tentative, copie et observation sous ce verrou. `frame_gap_us ready_gap_us` et leurs minima et maxima comparent deux soumissions acceptées. `signal_us signalled_us` sont les repères avant et après réveil du fil commun. Une prise déjà en cours peut précéder ces repères. `max_signal_us` part de la fin de copie. `max_unpark_us` couvre l’intervalle des deux repères de réveil.
- Le résumé conserve le premier numéro `max_frame_gap_job` et la date `max_frame_gap_end_us` du rendu qui termine le plus grand intervalle positif `max_frame_gap_us`. Même après éviction de l’événement, soustraire la durée à cette date donne le début de l’intervalle. Zéro indique une mesure absente. Ces champs facultatifs ne figurent pas dans les anciennes traces. Une absence de dépôt peut aussi expliquer un intervalle long. Recouper avec les compteurs de publication et `missed` du moteur.
- `turns max_turn_gap_us` montrent les passages du consommateur sur la ligne active. `turn_us` est l’horloge de décision commune aux sorties du même tour. `visit_us` marque le passage sur la ligne après ses voisines. `seen_us seen_park_us seen_wake_us` concernent la première détection d’une image en attente. `max_to_seen_us` mesure le délai depuis la copie pour les prises admises. `max_wake_us` ne compte que les signaux émis pendant l’attente précédant cette détection. `wake_samples` donne leur nombre. Un réveil anticipé ou spontané reste possible. `max_sleep_us max_oversleep_us` comprennent les périodes sans image.
- `period rearm busy future` comptent les reports observés pour cette image. Les cumuls figurent sous `period_gates rearm_gates try_busy future`. `after_due_us` commence au plus tard des instants de copie et d’admissibilité puis s’arrête à `turn_us`. `max_after_due_us` en conserve le maximum. `age_us` d’une prise utilise exactement les deux instants du verdict de fraîcheur.
- `take_us` marque la sélection sous verrou. `first_send_us` précède la première écriture, `writes` en donne le nombre et `tx_us` leur durée cumulée. `done_us` suit le traitement complet de cette image. `max_prepare_us` mesure le délai jusqu’à la première écriture, `max_write_us` la durée maximale d’un appel UDP, `max_tx_us` le maximum cumulé sur une image et `max_work_us` la durée maximale du traitement après la sélection. Ces durées murales incluent une éventuelle désactivation du fil par l’ordonnanceur.
- `busy` côté publication, `origin` avant armement, `order` face à une date au moins aussi récente dans la boîte, `duplicate` face à la dernière prise et `stale` dès 100 ms d’âge sont distincts. Compter aussi `before_origin not_newer unordered expired`. `stall` signale la garde de 250 ms depuis la date de la dernière image admise. `write` indique un refus sans panne terminale, `fault` un défaut. Les catégories de retour UDP sont `would_block interrupted partial send_error`. Les erreurs des terminaisons figurent aussi dans les compteurs. Aucun appel supplémentaire n’est fait pour mesurer ou réessayer.
- `slow` sélectionne une prise d’au moins 2 ms d’âge ou de travail. `peak` conserve séparément la plus grande valeur d’âge admise. Une prise peut donc être représentée dans plusieurs catégories. Ce filtre et les maxima ne participent jamais à la décision d’envoyer.

## Bornes et vérifications

Les 16 premiers armements admissibles réussis du processus peuvent être détaillés. Chacun réserve trois historiques circulaires indépendants de 32 lignes pour les incidents de publication, les incidents et reprises du consommateur, et les prises lentes. Une place supplémentaire conserve le pic. Au plus 1 552 événements sortent à l’arrêt. Le test sur macOS 64 bits mesure 596 120 octets pour les structures correspondantes à pleine capacité, hors métadonnées d’allocation et de comptage des références. Une tentative d’armement refusée ne consomme aucune place. Un changement de génération repart de compteurs neufs.

La collecte ajoute des lectures d’horloge et des copies de compteurs en mémoire. Elle ne crée aucune attente active, aucun nouveau verrou bloquant ni aucune allocation dans la publication du rendu. Les 23 ms entre départs, la limite d’âge stricte de 100 ms, le retrait, l’ordre des univers et le calcul du sommeil restent ceux du pilote. Les mesures indiquent où du temps a passé. Elles ne prouvent ni la réception d’un datagramme ni une garantie du système d’exploitation. Refaire une comparaison sans trace si l’on veut quantifier son influence.

~~~sh
cargo test --offline --locked -j2 --bin lanterne net_dmx::
cargo test --offline --locked -j2 --bin lanterne net_dmx::trace::tests -- --nocapture
cargo test --offline --locked -j2 --bin lanterne net_dmx::worker::trace_worker_tests
cargo clippy --offline --locked -j2 --all-targets -- -D warnings
~~~

Les tests injectent des heures de publication, de sommeil, de réveil et d’envoi. Ils reproduisent la concurrence entre deux images, les refus de verrou, les erreurs UDP, l’arrêt et le réarmement, et vérifient la même sélection avec et sans sonde. Les essais de sockets du module n’utilisent que deux correspondants privés en boucle locale.
