# M5 · Partager le tempo entre lumière et vidéo

Lanterne peut produire un tempo musical commun à sa [frise de conduite](timecode.md) et à un destinataire MIDI Clock. Un seul départ explicite du maître lance le défilement musical local. Ouvrir un port MIDI, consulter l’état, charger un spectacle ou relire un journal ne doit jamais activer cette horloge.

Le générateur produit exclusivement l’octet `F8`, 24 fois par noire. Il ne transmet ni notes ni code de position ni commandes MIDI de démarrage, de reprise ou d’arrêt. Ces messages sont distincts dans le [tableau MIDI 1.0 de la MIDI Association](https://midi.org/summary-of-midi-1-0-messages) et sa [présentation des messages temps réel](https://midi.org/about-midi-part-3midi-messages).

**Un tempo commun ne fournit aucune origine de mesure ni position de film.** Une machine qui commence à écouter en cours de route peut suivre la vitesse sans connaître le numéro du premier temps. Pour un départ ponctuel de vidéo, consulter les [liaisons OSC](madmapper.md) ou les [cues MIDI](midi-cues-transport.md). Pour une position absolue, consulter les [références MTC et LTC](time_inputs.md).

## Ce qui est documenté dans MadMapper

Les guides de l’éditeur livrés avec le paquet macOS 5.6.6 se trouvent dans `Contents/Resources/Guides`.

- **Cue Scheduler**, page 4, classe MIDI Clock parmi les sources possibles du tempo global. Un déroulement de cues peut utiliser un intervalle exprimé en battements. La [FAQ de l’éditeur](https://madmapper.com/madmapper/faq) précise aussi que des animations sensibles au tempo peuvent rester figées si la référence est absente.
- **Knowledge Base**, page 4, distingue la synchronisation musicale de l’affectation d’une référence de temps MIDI à la position d’un film, avec la plage de la source réglée en secondes. Cette dernière opération exige une configuration vidéo distincte.
- **OSC Channels**, page 5, donne des réglages généraux dont la vitesse du moteur. Cette liste fournie avec le logiciel porte encore la mention de MadMapper 4. Elle ne suffit pas à identifier un canal OSC de tempo utilisable tel quel avec toutes les configurations de la version 5.6.6.

Sur le poste vidéo, il faut vérifier que l’entrée MIDI attendue alimente bien la référence globale et que les animations ou le séquenceur utilisent cette référence. Deux automatismes de lancement, par exemple un enchaînement déjà actif sur la vidéo et une [cue liée](madmapper.md) côté lumière, peuvent chacun provoquer un départ.

Le banc n’a lancé aucune instance de MadMapper. La réception des seules impulsions `F8`, le filtrage du tempo, la phase de départ, la réaction à une coupure et la latence de projection de la version installée restent à mesurer. Aucun pilote, SDK de synchronisation, fichier ou code de l’éditeur n’est incorporé au [générateur](../src/sync_clock.rs).

## Contrat de commande

Choisir une [sortie MIDI](ports-midi-ui.md) dédiée et vérifier son identité avant d’autoriser le tempo. La génération de cette sortie identifie son ouverture. La génération du segment musical identifie un départ ou une reprise. Ces deux numéros ont des rôles différents.

| Commande | Effet demandé |
| --- | --- |
| `MCLOCK STATUS tag` | Lire l’état sans activer le transport ni examiner de nouveaux ports. |
| `MCLOCK START port génération_sortie milli_BPM` | Activer le maître musical sur la sortie choisie. La première impulsion est due une période plus tard. |
| `MCLOCK TEMPO génération milli_BPM` | Modifier la vitesse du segment en cours en conservant la fraction d’impulsion déjà parcourue. |
| `MCLOCK RESUME génération` | Après une rupture, poursuivre depuis le dernier numéro d’impulsion admis. La génération change. |
| `MCLOCK OFF [génération]` | Désactiver le maître. Indiquer la génération pour éviter d’arrêter une activation plus récente. |

Le réglage va de 30 000 à 300 000 milli-BPM. Pour 123,456 BPM, indiquer `123456`. À 120 BPM, l’horloge produit 48 impulsions par seconde. À 300 BPM, elle en produit 120. La grille musicale de Lanterne garde 500 ms de spectacle pour 24 impulsions. Une noire prend donc 200 ms réelles à 300 BPM tout en avançant de 500 ms sur la frise.

Une lecture renvoie `OK MCLOCK STATUS #tag port=… lease=…`, les autres réponses positives commencent par `OK MCLOCK verbe port=… lease=…`. Les deux formats sont suivis de l’état du générateur. Un tiret indique une information absente. Le champ `lease` identifie la génération de la sortie, `generation` celle de l’horloge.

## Départ, perte et recalage

Le pilote utilise une cadence dédiée, indépendante du rendu à 40 Hz. Le moteur consomme la dernière impulsion admise lorsqu’il est explicitement réglé sur ce maître. Trois impulsions admises entre deux rendus à 300 BPM font ainsi avancer la position de trois pas. Les repères intermédiaires d’une même piste suivent la [règle de franchissement de la frise](timecode.md). Une autre occurrence de la même cue à un autre instant reste volontairement distincte.

La sortie doit rester réservée au maître musical. Le pilote vérifie l’autorisation d’émission à l’admission puis lors de l’écriture. Il écarte les impulsions périmées et signale toute perte de sortie. Une impulsion déjà remise au système peut encore parvenir à destination après une coupure. Le compteur logiciel ne permet pas de la rappeler.

| État | Comportement |
| --- | --- |
| `OFF` | Horloge inactive. `START` ouvre un nouveau décompte depuis zéro. |
| `RUNNING` | La position avance uniquement après admission locale d’une impulsion. Un réveil précoce ne produit rien. |
| `LOST` | Aucune nouvelle impulsion. Le curseur reste au dernier pas confirmé. Corriger la cause et demander explicitement une reprise ou un arrêt. |

La limite de retard choisie dans Lanterne est une demi-période à compter de l’échéance entière, arrondie vers le haut à la microseconde. À 300 BPM, 4 166 µs de retard sont acceptés, 4 167 µs déclenchent la perte. À 120 BPM, la perte commence à 10 417 µs. Un retard inférieur à ce seuil ne décale pas toutes les échéances suivantes. Après une perte, la reprise attend une période complète. Elle conserve le nombre de pas, abandonne la fraction interrompue et ignore tout le temps de l’interruption. Aucune rafale de rattrapage.

Une recherche de position sur l’appareil vidéo reste à effectuer séparément s’il n’a pas conservé sa phase. Un départ volontaire depuis zéro réarme les repères, contrairement à une reprise. La perte gèle la référence musicale locale. Les fondus, les effets libres et les éventuels enchaînements déjà lancés suivent leurs propres horloges.

### Changement de maître

L’origine d’un segment, la reprise et l’arrêt de la source sont publiés avec les attributions d’entrée. Le premier relevé disponible restitue ces décisions même si le travailleur MIDI est occupé à admettre une impulsion. Une impulsion en préparation pourra être lue au relevé suivant. Le fil de rendu n’attend jamais le fil du tempo. En particulier, un arrêt ne doit pas être reporté après la première activité du nouveau maître physique. Le [test de concurrence](../src/midi_hub/tempo_tests.rs) maintient volontairement le verrou des impulsions pendant chaque transition.

## Interpréter les mesures

- `bpm_milli`, `ticks` et `position_ms` donnent le tempo nominal, le nombre d’impulsions admises depuis le départ et la position sur la grille de conduite. `last_us` et `deadline_us` désignent le dernier instant d’appel accepté et la prochaine échéance dans la base monotone locale.
- `losses` compte les ruptures depuis le départ. `fault` indique un recul de l’horloge (`REGRESSION`), une échéance manquée (`LATE`), une sortie indisponible (`OUTPUT`) ou la limite d’un compteur (`OVERFLOW`).
- `send_…` mesure le retard du réveil dont la demande a été admise. Le point de départ est l’échéance théorique et le point d’arrivée est la date fournie à `poll`. L’attente du pilote, l’écriture effective sur le câble et le rendu vidéo restent en dehors de cette mesure.
- `witness=0` indique qu’aucune mesure indépendante de réception n’est disponible. C’est le réglage du transport courant. Les compteurs `recv_…` sont alors vides ou nuls. Le [témoin du banc](../src/sync_clock/meter.rs) mesure le retard à la réception par rapport à la même échéance théorique. Il exige un numéro de segment, un numéro d’impulsion et une date sur la même base monotone. Un simple `F8` reçu ne fournit aucun de ces numéros.

Pour les deux séries, `count` et `max_us` portent sur la conduite depuis le dernier départ. `p50_us` et `p95_us` portent sur les 1 024 observations les plus récentes de chaque série. La médiane d’un nombre pair de valeurs est la moyenne entière des deux valeurs centrales. Le 95e percentile prend le premier rang atteignant 95 % des valeurs triées.

La dérive `drift_us` est le dernier retard moins le premier dans le segment courant, en ordonnant les mesures par échéance. Elle peut être négative. `ppm_milli` donne cette différence multipliée par un milliard et divisée par l’intervalle entre les deux échéances, avec troncature vers zéro. Une valeur de 25 000 indique 25 parties par million. Deux mesures distinctes sont nécessaires. La reprise réinitialise ces deux indicateurs pour exclure la durée de la panne. Ce calcul est sensible aux deux observations extrêmes dans le temps. Il ne mesure pas directement l’oscillateur d’un appareil.

Le témoin accepte les réponses dans le désordre. Les 1 024 derniers numéros admis délimitent la fenêtre d’association. `recv_pending` compte les observations attendues. Une attente encore ouverte à l’éviction, à la perte ou à l’arrêt passe dans `recv_missing`. Les doublons (`recv_duplicates`) et les numéros étrangers, hors fenêtre ou antérieurs à l’envoi (`recv_stale`) ne modifient aucun percentile. Les mesures de [réception d’une cue et du premier changement DMX](synchronisation.md) sont indépendantes.

## Intégration et essais

`Clock::start` initialise un segment. Le fil de cadence consulte `deadline_us()` puis appelle `poll(now_us, send)` avec le temps monotone réel de son réveil. Le rappel non bloquant reçoit au plus un octet et renvoie un booléen d’admission. Une échéance déjà atteinte doit être traitée avant `tempo`. Sinon `Fault::Pending` est renvoyé. `fail()` signale une panne tardive du pilote. `status()` trie une copie bornée des mesures du côté consultation. Le rendu n’a besoin que de `state()`, `generation()` et `latest()`.

Relayer les transitions locales `ClockChange::Start` au départ, `Lost` à la rupture et `Continue` à la reprise. Ne transmettre `Tick` que pour le dernier pas nouveau de la génération active. `set_witness(true)` se règle à l’arrêt pour les essais instrumentés. `observe(génération, pas, date_us)` rapporte une réception indépendante et n’émet aucun message.

~~~sh
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked --release --test sync_clock --test midi_stream --test timing
cargo clippy --offline --locked --test sync_clock -- -D warnings
~~~

Les cas de contrôle vérifient chaque tempo entier de 30 à 300 BPM, des vitesses fractionnaires, les changements en pleine période et les bornes de l’horloge. Sur 30 minutes **simulées** à 300 BPM, un décodeur distinct compte 216 000 impulsions. Le témoin retrouve les 45 000 µs de dérive introduites volontairement. Un autre essai traverse une panne et une annulation suivie d’un rétablissement avec des repères à 0, 500 et 1 000 ms de spectacle. Seuls ces trois repères produisent un lancement vidéo en mémoire. Ces tests n’ouvrent aucun périphérique et ne constituent pas une campagne de durée réelle.

Le [pilote de tempo](../src/midi_hub/tempo.rs) utilise le réveil natif du système dans un fil dédié. L’éditeur vérifie la génération du port, l’exclusivité du billet d’émission, l’absence de maître concurrent et l’arrêt de la frise avant le départ. Le lecteur du moteur consulte la position sans attendre l’éditeur. Après une perte, un dernier pas déjà admis est transmis au rendu avant le gel. La reprise se fait sur demande. Si le pilote a révoqué le billet, la reprise exige une nouvelle réservation pour la même ouverture du port. Une sortie fermée doit être configurée de nouveau.

Les [tests du pilote](../src/midi_hub/tempo_tests.rs) incluent des réveils en temps réel sur un port mémoire et un raccord à la frise avec temps synthétique. La [vue Tempo](tempo-ui.md) se vérifie avec `python3 -B tests/tempo_ui.py` et `python3 -B tests/tempo_protocol.py`. Le second essai interroge le binaire optimisé sans périphérique ouvert et contrôle le bouton de secours du pupitre principal.
