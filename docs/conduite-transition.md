# Repartir pendant une extinction progressive

**Un GO sur la séquence qui s’éteint reprend chaque contribution encore active à son niveau courant.** Si le nouvel attribut a un délai, il tient ce point de départ pendant le délai, puis rejoint sa cible. Une coupure programmée avec un fondu nul reste une coupure au terme du délai.

Auparavant, `STOP 7 1000` puis `GO 7:20` après 250 ms pouvaient donner un noir de 400 ms. Le GO retirait l’extinction en cours et conservait le niveau de départ du prochain fondu, mais la séquence ne participait plus au mélange pendant son nouveau délai. Dans le cas reproduit, le gradateur tombait de 30 000 à zéro, puis revenait brusquement à 30 000.

## Ce que l’opérateur peut prévoir

- [Pause](pause-sequence.md) et arrêt ont des effets différents. `HOLDSEQ` suspend les temps locaux de la cue et garde son taux. `STOP` retire la lecture, son attente `FOLLOW` et son taux, même avec un fondu de sortie. Ce fondu utilise le temps réel et rejoint le mélange inférieur, recalculé à chaque trame.
- La reprise par GO ne concerne que les couches encore restituées par **cette séquence** et présentes dans sa nouvelle cible. Les couches absolue et relative sont distinctes. Une correction seule ne fait pas prendre la main prématurément à une valeur absolue. Un attribut absent jusque-là attend son propre délai.
- Une autre séquence ne récupère pas ce maintien. À l’échéance exacte de l’extinction, après un arrêt immédiat ou après `STOP ALL`, il n’y a plus de point à tenir. Les contrôles habituels de [priorité et de fusion](priorites.md) restent en place. Un niveau de la séquence peut donc être masqué par une autre source.
- Le premier départ après un arrêt repart à 100 %. Un autre GO pendant une lecture ou une pause reprend le taux actif et remet la position locale à zéro. Le dernier départ réussi détermine la transition et l’attente automatique. Un ordre refusé ne doit retirer ni la lecture ni la restitution en cours.
- L’effet d’un changement volontaire de mode, de fader ou de source pendant la restitution dépend du nouveau mélange. Le maintien d’une contribution ne garantit pas une trame figée. Le programmeur, les maîtres applicables, les corrections physiques et les contrôles de sécurité restent actifs.

## Refaire le cas du noir

Sur un spectacle d’essai vide, sans sortie armée, préparer ces deux cues. Les niveaux indiqués sont des mots DMX de 16 bits.

~~~text
PATCH 1 1 1 DIM16
SELECT 1
SET DIM 50000
ADJUST DIM -10000
STORE 7:10 0
SET DIM 18000
ADJUST DIM 2000
STORE 7:20 600 400
CLEAR
GO 7:10
~~~

Le gradateur vaut 40 000. Envoyer `STOP 7 1000`. À 250 ms d’extinction, lancer `GO 7:20`. Le maintien dure 400 ms, puis le fondu dure 600 ms. Les deux couches sont arrondies séparément et leur somme est bornée. `TRACE 1 DIM` permet de comparer la base, la correction et leurs propriétaires.

| Temps depuis le second GO | Base | Correction | Niveau |
|---|---:|---:|---:|
| 0 à 400 ms | 37 500 | −7 500 | 30 000 |
| 700 ms | 27 750 | −2 750 | 25 000 |
| 1 000 ms | 18 000 | +2 000 | 20 000 |

Le niveau réel de départ dépend du moment de la frappe. Le banc Rust impose ces dates exactement et recommence en HTP, LTP, SWAP et SUPER.

## Croisement Soft LTP

Une extinction progressive incorpore déjà le poids du fader Soft. Reprendre directement son résultat comme valeur brute appliquerait le fader une seconde fois. Pour un poids partiel `p`, le moteur part du niveau de restitution `v` et du niveau inférieur `b` au moment du GO. Il calcule la contribution la plus proche de `b + (v − b) × 65 535 / p`, avant le nouveau mélange Soft. Le niveau inférieur suit la même règle que le vote ordinaire. Il vaut le niveau de repos, ou zéro pour la correction, si aucune lecture de même classe et priorité ne sert de base.

La contribution reste dans la plage du canal, 0 à 65 535 en absolu ou −65 535 à 65 535 pour la correction. Si le niveau inférieur ou le fader a bougé, l’ancien résultat peut devenir inaccessible. Un poids nul laisse la main. Dans le test avec deux séquences, le fader et le master de lecture à mi-course, DIM vaut 16 250 au début du fondu. Le calcul antérieur donnait 11 062. Le panoramique reprend à 18 000 et son octet fin précède l’octet fort.

## Traversée complète de la séquence 23

Le parcours complète [les essais de conduite](temps-conduite.md). La cue 20 dispose d’un délai de 400 ms et d’un fondu de 600 ms en partie 6 pour DIM. Le temps individuel de PAN l’emporte avec un délai de 180 ms puis un fondu de 200 ms. TILT, absent de la première cue, attend 850 ms avant une coupure. La partie 32 est vide, ses durées maximales ne repoussent aucune échéance.

| Date moteur | Action et résultat |
|---:|---|
| 0 à 200 ms | GO de la cue 10, passage à 151 %, pause puis STOP sur 1 000 ms. |
| 450 ms | GO de la cue 20 pendant la restitution. DIM reprend à 30 000 et PAN à 37 500. TILT reste libre. |
| 530 ms | Pause à 80 ms locales puis réglage à 137 %. Il reste 920 ms de transition et 975 ms jusqu’au FOLLOW. |
| 540 et 550 ms | Insertion par `COPYCUE 23:20 23:25 BLOCK`. Affectation de DIM à la partie 7, délai 113 ms puis fondu 451 ms. `ONLY 23:25` modifie DIM et PAN en rétablissant leurs anciennes valeurs dans la cue 30. |
| 1 750 ms | Deux annulations puis deux rétablissements conservent la pause et les octets. |
| 3 000 ms | Reprise à 137 %. |
| 3 371 ms | `NEXT 23` prélève DIM à 31 381 − 4 519 = 26 862, après 588,27 ms locales de la cue 20. La cue 25 prend le relais. Son TILT est immédiat. |
| 3 805 ms | Pause à l’échéance du FOLLOW de la cue 25. Le délai final est de 30 ms. Les 434 ms réelles à 137 % ont joué 594,58 ms pour un seuil de 594 ms. Réglage à 199 %. |
| 5 100 ms | À la reprise, un seul départ automatique de la cue 30. Les 0,58 ms locales de reliquat sont conservées malgré le changement de vitesse. |
| 5 603 ms | DIM atteint 20 000, PAN 12 000 et TILT 30 000. Aucune seconde notification. |

L’essai compare les 512 octets à chaque milliseconde des segments en mouvement. Il contrôle aussi les origines `TRACKVIEW`, les jetons périmés, les notifications lumière et vidéo ainsi que la relecture du journal à l’arrêt.

## Vérification sur le moteur local

Le second parcours utilise les auxiliaires du pupitre masqué. Il allonge le STOP à 50 secondes et programme les délais de la cue 20 à 24, 30 et 40 secondes. Le PAN sert de repère indépendant, car il descend exactement d’un code par milliseconde. Les deux pupitres successifs doivent retrouver le même processus privé, le même jeton, les mêmes niveaux et le même état de pause. Une seule annulation retire ici toute l’insertion, regroupée dans un lot. Le simulateur interne confirme quatre départs vidéo, dont un FOLLOW. Aucun projecteur ni logiciel vidéo externe n’est utilisé.

Depuis la racine du projet, avec Python, Tk et Rust déjà disponibles.

~~~sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=2
cargo test --offline --locked -j2 --test conduite_transition --test temps_conduite --test sequence_hold --test sequence_rate
cargo test --offline --locked -j2 --test priority --test merge_oracle --test relative --test parts --test tracking_view --test long_play
cargo build --offline --locked -j2 --release --bin lanterne
python3 -B tests/conduite_transition.py
python3 -B tests/temps_conduite.py
~~~
