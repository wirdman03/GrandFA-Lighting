# Vitesse de conduite et battements simulés

Le [lecteur de timecode](timecode.md) accepte une vitesse variable pendant la conduite. La grille de référence contient un battement tous les 500 ms à vitesse normale, soit 120 BPM. Un spectacle programmé avec ses accents à 0, 500 et 1 000 ms joue ces trois accents à 0, 750 et 1 500 ms lorsque le tempo demandé est de 80 BPM. Le réglage agit sur le franchissement des repères et les courbes de niveau. Les fondus de cue, PHASER et CYCLE FREE gardent leur propre horloge. [CYCLE TC](phaser.md) suit la position du transport.

## Commandes

| Commande | Effet |
|---|---|
| `TC RATE 50` | Vitesse en pourcentage entier de 1 à 400. Ici, une seconde écoulée fait avancer la conduite de 500 ms. |
| `TC BPM 90` | Tempo entier de 30 à 300 BPM. Ici, la vitesse devient 75 %. |
| `TC TAP` | Une frappe manuelle. La première attend une seconde frappe. Les suivantes règlent la vitesse d'après le dernier intervalle reçu. Le tempo reste acquis sans nouvelle frappe. |
| `TC BEAT` | Un front d'une source simulée périodique. La perte du flux gèle le défilement en conduite. |
| `TC TEMPO` | Affiche la vitesse configurée en pourcentage, le tempo correspondant, la source et l'état des battements. |

Ces commandes n'engagent aucune lecture. Pour lancer la conduite, employer `TC PLAY`. Chaque réglage remplace le précédent. Les commandes de vitesse sont transitoires. Une annulation d'édition conserve le réglage en cours. Un arrêt par `TC STOP` ou `STOP ALL` rétablit 100 % et efface les frappes. Une nouvelle référence `TC SYNC` ou `TC ART` impose son horloge à 100 %. Tant que cette source reste sélectionnée, même perdue, les réglages de vitesse sont refusés. Quitter cette source par PLAY, PAUSE, SEEK ou STOP.

## Acquisition et perte

La vitesse change à l'instant de réception mesuré par le moteur. La position courante est conservée avec sa fraction de milliseconde. Il n'y a ni saut sur le battement le plus proche, ni réémission des repères antérieurs. Les battements pilotent la cadence sans imposer une origine de mesure musicale. Pour aligner le premier temps, préparer la vitesse puis démarrer sur ce temps. Le recalage absolu relève de SEEK ou SYNC.

- Le champ `source` vaut RATE, BPM, TAP ou BEAT. Les champs `rate_pct` et `bpm` indiquent la cadence nominale même en pause.
- `beat_state=OFF` indique une vitesse manuelle. WAIT signifie que la première frappe a été reçue. L'ancienne vitesse continue pendant l'acquisition.
- Un intervalle de 200 à 2 000 ms donne une vitesse égale à 500 divisé par l'intervalle. Une frappe plus proche est refusée sans déplacer le dernier front. Après un intervalle supérieur à 2 000 ms, la frappe ouvre une nouvelle acquisition.
- HOLD indique une vitesse réglée par TAP, maintenue jusqu'au réglage suivant. LOCKED indique une cadence mesurée pour BEAT. Après deux périodes sans front BEAT, ou plus de deux secondes après la toute première impulsion, l'état devient LOST et la position se fige. La première impulsion après perte reprend depuis la position gelée à la dernière vitesse et retourne en WAIT. La deuxième donne la nouvelle cadence. RATE, BPM ou TAP permettent de quitter immédiatement le suivi des impulsions.
- En pause, les battements actualisent la cadence et l'état de réception sans avancer la position. Une recherche remplace explicitement la position et garde la vitesse. Si BEAT est perdu, PLAY seul ne simule pas une récupération du signal.

L'entrée est simulée par commandes, sans connexion MIDI, audio ou réseau. La latence de la file de commandes affecte les intervalles mesurés. La dernière période est utilisée sans filtre. Un test sur horloge synthétique ne mesure pas le comportement d'un dispositif externe.

## Vérification

Depuis la racine du dépôt sur le disque de travail, les tests couvrent la continuité des gains de niveau, les doubles frappes, la perte et le retour du signal, les commandes invalides, la priorité du timecode externe, les recherches, la pause, les positions extrêmes et 100 000 périodes de lecture synthétique à vitesse constante.

```sh
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked --lib timecode::tests
```
