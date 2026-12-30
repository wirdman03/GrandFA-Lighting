# Mesurer le MTC en temps réel sur une sortie mémoire

Le [banc volontaire](../src/midi_hub/mtc_lab.rs) utilise le fil MIDI de Lanterne, son horloge monotone, son bail de sortie MTC et la file bornée `Output::memory`. Les lectures de position proviennent du moteur. Un fournisseur d’essai interdit toute énumération et toute ouverture de périphérique. Aucun pilote MIDI matériel, réseau ou lecteur vidéo n’intervient. Pour vérifier la numérotation pendant deux heures simulées, voir aussi le [banc de correspondance](mtc-interoperabilite.md).

Le [banc des changements de cadence](mtc-transitions.md) complète ces mesures par 34 scénarios à horloge simulée.

## Rejouer

Depuis la racine du dépôt avec une version locale de Rust compatible, choisir une seule cadence par exécution. Les deux essais en temps réel sont ignorés par défaut. La commande suivante exécute la mesure normale pendant trente secondes.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
LANTERNE_MTC_RATE=25 LANTERNE_MTC_SECONDS=30 \
  cargo test --locked --offline --release --bin lanterne midi_hub::mtc::lab::realtime \
  -- --ignored --exact --test-threads=1 --nocapture
```

Les cadences admises sont `24`, `25`, `29.97` avec saut de numéros et `30`. La valeur par défaut est `25`. `LANTERNE_MTC_SECONDS` accepte un entier de 10 à 3 600 secondes et vaut 30 par défaut. Pour une demi-heure, utiliser `1800`. Le profil de compilation et la charge du poste influencent les résultats. Exécuter le banc seul et conserver la sortie complète, y compris stderr et le code de retour.

Un deuxième essai de 500 ms impose un retard sur le premier quart et vérifie la coupure en sécurité. Il reprend uniquement la cadence choisie.

```sh
LANTERNE_MTC_RATE=25 cargo test --locked --offline --release --bin lanterne \
  midi_hub::mtc::lab::late_cutoff -- --ignored --exact --test-threads=1 --nocapture
```

Ce scénario retient le verrou de test de l’émetteur jusqu’au-delà du premier âge interdit, sans déplacer l’origine de temps. Il exige une perte unique `Lost` avec le défaut `Late`, zéro message et un bail retiré. La mesure se poursuit jusqu’au bout. Les indicateurs de marche normale `source_ok` et `receiver_ok` sont donc faux dans ce seul scénario attendu. Vérifier le verdict du test `late_cutoff`. Aucune des deux commandes ne demande de reprise.

## Méthode

La frise vide démarre à 1 ms, en marche avant à vitesse nominale. Sa première partie 0 porte l’image 02. Le banc calcule séparément l’instant attendu de chaque message par arithmétique entière au tiers de microseconde. Le premier quart est l’index absolu 8. Le moteur arrondit chaque échéance absolue à la microseconde supérieure.

| Images/s | Premier quart après le départ | Premier retard interdit |
| --- | ---: | ---: |
| 24 | 82 334 µs | 5 209 µs |
| 25 | 79 000 µs | 5 000 µs |
| 30 000 / 1 001 | 65 734 µs | 4 171 µs |
| 30 | 65 667 µs | 4 167 µs |

Le fil de mesure date chaque réception dès le retour de la file, avant de lire l’état du générateur. Il compare l’ordre 0 à 7, les octets, la génération, l’échéance et l’heure d’admission. Si le dernier relevé d’admission correspond déjà à un autre quart, le compteur `unpaired` augmente. Le banc n’attribue aucune date approximative au quart précédent.

Le parseur MIDI puis le décodeur d’entrée doivent restituer une position avant complète à chaque huitième partie, jamais avant. À 40 Hz, le banc avance le conducteur, transmet un relevé au maître MTC et projette la dernière position décodée à vitesse 1× en ajoutant le temps écoulé depuis sa réception. La comparaison avec la frise tient compte de la fraction de milliseconde courante. Les points de mesure manqués sont comptés sans rattrapage. Toute extrapolation cesse en cas de perte ou à 250 ms d’âge.

Le même fil d’essai effectue réception et relevés. Un ralentissement du lecteur peut donc aussi retarder les relevés. Le fil d’émission conserve son propre réveil. Le [contrat de démarrage et d’arrêt](mtc-protocole.md) et les seuils de production restent en vigueur.

## Lire les résultats

- `MTC BEGIN` annonce la cadence, la durée en microsecondes, la première échéance, le seuil et le nombre de quarts visés.
- `MTC STEP` donne les compteurs cumulés et les mesures de l’intervalle écoulé depuis la ligne précédente. Le banc mémorise un relevé toutes les dix secondes et un dernier à la fermeture. Il les imprime après l’arrêt du port mémoire, puis donne dans `MTC REPORT` la taille conservée et le temps maximal de construction d’un relevé en microsecondes. `from_us` et `at_us` sont les limites effectivement observées. Un réveil tardif qui recouvre plusieurs intervalles les regroupe. Les champs `interval_*` repartent de zéro à chaque relevé. `None` signale une mesure indisponible, notamment si l’émission s’est arrêtée.
- `MTC LOSS` donne le premier constat de perte avec le défaut du générateur. La date `observed_us`, reprise par `first_loss_us`, correspond à l’échantillon du lecteur. Il prend cette date avant de consulter le générateur. Elle peut donc précéder ou suivre la décision réelle. `MTC RX_LATE` signale les cinq premiers retards de réception et `MTC ERROR` les cinq premières incohérences. Les compteurs continuent ensuite. Les mesures se poursuivent jusqu’à la fin de la fenêtre, y compris sans trafic. Le banc vérifie la stabilité de la génération et du nombre d’admissions après perte.
- En cas de faute, `MTC GUARD` situe le premier contrôle (`CHECK`), la transmission refusée (`SUBMIT`), la perte du bail hors remise (`LEASE`), le défaut de référence (`SOURCE`) ou une autre erreur d’horloge (`CLOCK`). Le compteur `admitted` donne le nombre de quarts acceptés. Pour `CHECK` et `SUBMIT`, la grille du banc donne l’échéance `due_us`, le premier contrôle `check_us` et le début de l’interdiction `cutoff_us`, tous en microsecondes depuis le départ. Sur refus du port, `reason` précise la cause. `gate_ns` indique l’heure en nanosecondes de son propre contrôle et `margin_ns` le temps restant avant l’interdiction. Une marge nulle ou négative signifie que la limite est atteinte. `None` signifie que cette mesure est indisponible.
- `MTC END` fige l’état juste avant la fermeture. `target` compte les échéances strictement antérieures à la fin demandée. La dernière garde de retard reste entière. Si le réveil de fermeture passe sur le quart suivant, `tail` compte les quarts supplémentaires reçus. `sent` compte les admissions, `rx` les réceptions et `missing` la différence positive entre la cible et les réceptions. Une seule interruption peut expliquer de nombreux quarts manquants. `losses` compte les interruptions signalées par le maître.
- `max_late_us` est le retard maximal du maître, quart refusé compris. `drift_us` compare le dernier relevé de la frise à son ancrage. `max_snapshot_us` donne le plus long délai de consultation du générateur par le banc. `samples` et `missed_samples` suivent le rééchantillonnage à 40 Hz.
- `source_ok` exige une génération unique en marche, toutes les admissions attendues, une référence cohérente et aucun dépassement, abandon ou défaut de sortie. `receiver_ok` exige que tous les quarts admis soient reçus dans l’ordre et avant le demi-quart, avec une mesure d’admission associée, les bonnes positions et un rééchantillonnage effectif. Un réveil tardif du lecteur peut suffire à faire échouer ce second contrôle alors que la source est restée valide. Réciproquement le lecteur peut avoir correctement reçu tous les quarts précédant une perte du maître. La qualification normale exige les **deux** contrôles.
- En cas de perte, `retired` vérifie que le bail a été retiré avant l’arrêt explicite. Le banc arrête l’émetteur sous le même verrou que le relevé final, lit les dernières données déjà admises, puis contrôle la libération de la route et du bail ainsi que le silence de la file pendant 40 ms. `quiet` rend compte de ce contrôle.

Les lignes `MTC SERIES` présentent, en microsecondes, le nombre de mesures, la première et la dernière valeur, les extrêmes, la moyenne entière et la différence entre la dernière et la première valeur. Une série vide porte seulement `n=0`. Le delta inclut les variations de réveil aux deux extrémités. À lui seul, il ne mesure pas une dérive régulière de l’oscillateur.

| Série | Grandeur |
| --- | --- |
| `admission` | Heure de contrôle du quart par le générateur moins son échéance absolue |
| `dispatch` | Heure de réception moins l’heure de contrôle du quart admis |
| `arrival` | Heure de réception moins l’échéance absolue |
| `decoded` | Position décodée moins la position du conducteur à l’arrivée de la partie 7 |
| `resampled` | Position projetée moins la position du conducteur à chaque relevé exploitable |

Une avance de plusieurs millisecondes est normale pour le décodeur en marche avant. Il ajoute deux images après réception de la huitième partie, alors que sept quarts seulement se sont écoulés. Le délai de réception et la quantification de la position réduisent cette avance.
