# Conduite au timecode · horloge interne et référence simulée

Le lecteur associe des positions absolues en millisecondes à des cues. Chaque séquence a sa propre piste. Un repère déclenche un GO avec les temps de la cue et ses éventuelles liaisons vidéo. Le banc reste local.

## Préparer et conduire

Exemple avec les séquences de Prisme déjà créées. Le passage en pause et les recherches se font pendant la conduite.

```text
TC ADD 0 1:1
TC ADD 1200 2:1
TC ADD 3600 3:1
TC LIST
TC PLAY
TC STATUS
TC PAUSE
TC SEEK 2000
TC PLAY
TC STOP
```

| Commande | Effet |
|---|---|
| `TC ADD ms séquence:cue` | Ajoute un repère sur une cue existante. Identifiants de 1 à 65 535. Un seul repère par instant et par séquence. |
| `TC DELETE ms séquence:cue` | Retire le repère si l'instant, la séquence et la cue correspondent. Aucun arrêt immédiat. |
| `TC LIST` | Donne les repères sous la forme `ms@séquence:cue`, triés par temps puis numéro de séquence. |
| `TC PLAY` | Démarre à zéro ou reprend à la position actuelle en horloge interne. Le premier rendu inclut les repères à zéro. |
| `TC PAUSE` | Maintient la position. Les repères atteints à l'instant de pause sont traités une dernière fois au prochain rendu. |
| `TC SEEK ms` | Recale au rendu suivant. La lecture interne en marche continue. Dans les autres modes, la recherche quitte la référence externe et place le lecteur en pause. |
| `TC STOP` | Arrête le défilement et réarme le lecteur à zéro. Les lectures déjà lancées persistent. Pour les arrêter aussi, envoyer ensuite `STOP ALL`. |
| `TC SYNC ms` | Injecte un échantillon de référence externe simulée à l'instant courant du moteur. |
| `TC STATUS` | Renvoie `mode`, `position_ms` et `events`. Modes STOPPED, PLAYING, PAUSED, SYNC et LOST. |

Seuls ADD, DELETE et LEVEL figurent dans le journal du spectacle. L'annulation transfère le transport à la nouvelle liste. Une modification d'un repère déjà franchi ne le rejoue pas immédiatement. Une recherche explicite permet de réévaluer la liste. Les numéros de position sont des entiers non signés sur 64 bits. Un dépassement de l'horloge sature au maximum.

## Franchissement et perte de référence

Le moteur interroge le lecteur avant chaque rendu. Si plusieurs repères d'une même piste ont été franchis depuis la dernière trame, seul le plus récent est lancé. Cette règle évite les rafales après un saut et peut masquer un repère plus bref qu'une période de rendu. Les repères retenus sont ordonnés par temps puis par numéro de séquence croissant. Cet ordre tranche les prises de contrôle simultanées en LTP. Une seconde occurrence volontaire de la même cue à un autre instant reste un événement distinct.

La recherche retrouve le dernier repère de chaque piste à la position visée. Un repère inchangé ne se relance pas. Revenir avant le premier repère d'une piste déjà déclenchée libère cette séquence. Refranchir un repère après un retour en arrière le réarme. Un GO manuel, y compris par exécuteur, retire la séquence des lectures que le lecteur peut libérer lors du retour avant le premier repère. Un nouveau franchissement ou une recherche sur une cue existante peut reprendre la main. Le recalage relance les cues retenues à l'instant du rendu, sans reconstruire la phase précise d'un fondu ou effet passé.

Après un échantillon SYNC, l'horloge extrapole à vitesse normale pendant 250 ms, soit dix périodes nominales à 40 Hz. À cette limite elle indique LOST et gèle le défilement. Les lectures et modulations libres poursuivent leur propre horloge. Les [cycles TC](phaser.md) gèlent avec le transport. Une répétition du même échantillon ne prolonge pas le délai. Si une nouvelle position est supérieure à l'échantillon précédent mais en retard sur l'extrapolation, aucun repère n'est répété pendant le rattrapage. Une position inférieure au dernier échantillon est interprétée comme une recherche arrière. Aucune réorganisation de paquets hors ordre n'est effectuée.

## Pistes de niveau

`TC LEVEL 0 1 65535` et `TC LEVEL 2000 1 0` font décroître le gain de la séquence 1 sur deux secondes. Le gain multiplie le fader DIM manuel avant la fusion. Il vaut 100 % avant le premier point et après TC STOP. L'interpolation est linéaire entre points, la dernière valeur est maintenue. Pause et perte de source figent le gain à la position du transport. Une nouvelle valeur au même instant remplace la précédente. `TC LEVEL 2000 1 OFF` retire le point. `TC LEVELS` restitue les points par séquence puis instant.

## Référence ArtTimeCode

`TC ART 0 4172742D4E6574000097000E00000C00000000` injecte une trame du flux 0 à la douzième image à 24 images/s. Le décodeur accepte 24, 25, 29,97 avec saut de numéros et 30 images/s. Voir [Art-Net 4, ArtTimeCode, pages 54 et 55](https://art-net.org.uk/downloads/art-net.pdf) et le principe de numérotation [SMPTE ST 12-3](https://pub.smpte.org/latest/st12-3/st0012-3-2016.pdf#page=9). Le banc décode les octets fournis par commande, sans écoute réseau externe. Le changement de jour, LTC, MTC et le recalage optique restent ouverts.

## Vérification isolée

```sh
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked --test timing
cargo test --offline --locked --lib
```

## Édition groupée de la frise

Le [guide de la frise](timeline-ui.md) décrit le travail au pupitre. Ces deux commandes de l’éditeur utilisent des identifiants de requête temporaires. Les temps sont en millisecondes entières de 0 à 18 446 744 073 709 551 615. Un niveau va de 0 à 65 535, une séquence et une cue de 1 à 65 535.

```text
TCVIEW 0 0 0 14
TCEDIT 8 15 ADD 0 1:1 ; LEVEL 0 1 65535 ; LEVEL 5000 1 0
TCEDIT 9 16 DELETE 0 1:1 ; ADD 1000 1:1
```

- `TCVIEW séquence début décalage requête` filtre les points de la révision courante. La séquence 0 regroupe toutes les pistes. Le début est inclus, le décalage est un multiple de 256. Dans la page triée, `0@1:1` indique un départ de cue et `0@1=65535` un niveau. Un tiret indique une liste vide. La première page lue pour une révision reconstruit un index sur le fil d’édition. Le mode et la position viennent du moteur actif. Lire ou filtrer cette liste ne déplace pas la tête de lecture.
- `TCEDIT révision requête opérations` accepte de 1 à 128 ajouts et retraits pour une ligne strictement inférieure à 4 000 octets. `DELETE` vérifie le numéro de cue occupé. `LEVEL temps séquence OFF` retire un point de niveau. Toute insertion demande une place libre, y compris pour les points hors page. Pour une permutation, retirer les deux points puis les réinsérer. Le moteur vérifie les positions touchées avant de les modifier. Les autres pistes et le transport restent actifs. Un lot sans changement est refusé.
- Le journal retient une seule ligne normalisée `TCSET`. Une annulation annule tout le lot. La relecture contrôle le contenu du lot sans récupérer les identifiants ni l’horloge de travail. Un échec de sauvegarde signalé après application nécessite de relire la révision avant toute autre décision.

Vérification avec `cargo test --offline --locked --test timeline`, puis après compilation optimisée `python3 -B tests/timeline_protocol.py` et `python3 -B tests/timeline_ui.py`. Les deux derniers scénarios utilisent des spectacles synthétiques dans des dossiers temporaires.
