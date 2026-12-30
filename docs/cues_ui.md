# Feuille de séquence

Dans **Vues → Feuille de séquence**, saisir un numéro de 1 à 65 535 et cliquer sur **Afficher** ou appuyer sur Entrée dans le champ de séquence. La feuille interroge le moteur deux fois par seconde. La révision affichée sous le tableau identifie le spectacle lu. Si la dernière consultation date d’au moins deux secondes, attendre une lecture fraîche avant de lancer ou d’éditer. Si le numéro saisi diffère de celui de la feuille, valider d’abord le changement.

**STOP S1**, par exemple, vise toujours la séquence 1 affichée, même si un autre numéro est en cours de saisie. Chaque appui demande l’arrêt immédiatement, y compris pendant une édition ou lorsque la feuille est périmée. En cas de perte de liaison, une demande ne garantit pas l’arrêt effectif. Vérifier la lecture quand le moteur répond de nouveau.

La ligne marquée ▶ identifie la cue en lecture. Cliquer ou utiliser les flèches pour sélectionner une ligne de travail. Cette sélection reste indépendante des changements de lecture et un double clic sur une ligne ne lance aucune cue. **Repérer le direct** sélectionne la cue en lecture. Tant que la liste est sélectionnée au clavier, Début et Fin sélectionnent les extrémités, Échap désélectionne et rétablit le suivi du défilement.

| Action | Raccourci dans la liste | Effet |
|---|---|---|
| GO sélection | Ctrl + Entrée | Lance la ligne sélectionnée, avec sa liaison vidéo éventuelle. |
| NEXT | Ctrl + → | Lance la cue qui suit celle en lecture, ou la première depuis l’arrêt. |
| BACK | Ctrl + ← | Lance la cue précédente, sans retour circulaire. |
| STOP suivi du numéro de séquence | Bouton | Demande l’arrêt de la séquence affichée. |

La feuille filtre les appuis identiques à moins de 300 ms d’intervalle, sauf STOP. GO, NEXT et BACK restent accessibles sans confirmation pendant une édition si la feuille est récente. La feuille affiche les temps généraux et le nombre de valeurs explicites de chaque cue. Les valeurs héritées et celles produites par les recettes ne figurent pas dans ce nombre.

## Mettre une cue en attente

Ouvrir [Préparation…](chargement-cue-ui.md) depuis la ligne de révision. Le prochain GO ordinaire garde sa cible. Seul le bouton portant l’adresse de la préparation la lance.

## Adapter la vitesse en direct

À côté de **Pause**, [Vitesse…](vitesse-ui.md) permet d’accélérer ou de ralentir la séquence active de 1 à 400 %. La valeur 100 % garde les temps programmés. La commande vise la cue en lecture, même quand une autre ligne du tableau est sélectionnée.

## Modifier les temps et l’enchaînement

Sélectionner la cue de travail. Le tableau indique les valeurs lues, les champs sous le tableau contiennent la préparation locale. Les durées acceptent des millisecondes entières de 0 à 4 294 967 295.

- **Régler** modifie ensemble le fondu et le délai général.
- **Suite après → Appliquer** règle FOLLOW. Une durée numérique demande la cue suivante après la fin des fondus et l’attente indiquée. Zéro enchaîne sans attente supplémentaire, OFF désactive l’enchaînement. Une modification peut agir immédiatement sur une lecture en cours.
- **Activer** et **Couper** règlent le tracking de toute la séquence.

Chaque clic d’édition correspond à une opération annulable dans l’historique. Les autres écritures de la feuille attendent l’accusé et la relecture. Le suivi de la cue en lecture continue. Une saisie faite dans l’autre champ avant la réponse reste disponible. Par exemple, régler le fondu puis taper un FOLLOW pendant l’envoi conserve ce FOLLOW localement, jusqu’à son propre clic sur **Appliquer**.

### En cas de conflit

Une modification du spectacle, même sur une autre séquence, peut rendre le brouillon périmé. La feuille laisse le texte saisi visible. Le moteur vérifie aussi la révision juste avant l’écriture. Si une autre cue a récupéré le même numéro entre-temps, il refuse la commande préparée pour l’ancienne ligne.

1. Comparer le numéro, le nom et les temps actuels de la ligne avec la saisie conservée. Vérifier le spectacle après un chargement ou une reconnexion.
2. **Reprendre la ligne** remplace les champs par les dernières valeurs lues, sans écrire. Si la cue a disparu, ce bouton abandonne les champs détachés de la feuille. Sélectionner à nouveau la bonne ligne. Changer volontairement de ligne ou de séquence et appuyer sur Échap dans la liste abandonnent également les saisies non appliquées.
3. Saisir à nouveau les modifications encore utiles, puis appliquer.

Après une réponse perdue ou incohérente, vérifier le tableau avant toute nouvelle tentative. Une commande déjà partie peut avoir abouti. La feuille ne renvoie jamais automatiquement une écriture, y compris après fermeture ou reconnexion. Si le moteur indique que la modification est appliquée mais que la sauvegarde automatique est suspendue, contrôler la sauvegarde manuelle et la disponibilité du dossier. Répéter la modification ne répare pas la sauvegarde.

La feuille reprend les noms des séquences et des cues. Sélectionner une ligne et ouvrir **Parties…** pour modifier ses [affectations et libellés](parties-ui.md). Les [règles de priorité des temps et du renumérotage](parts.md) précisent les effets sur le suivi et les départs.

## Suspendre la séquence en lecture

**Pause** agit sur la cue indiquée dans la ligne d’horloge, même quand une autre ligne est sélectionnée pour édition. Vérifier le numéro de séquence et la cue. La ligne indique la durée locale écoulée, le temps de transition restant et le délai jusqu’au prochain enchaînement quand il existe. Les durées sont des observations du moteur actualisées deux fois par seconde.

**Reprendre** poursuit le délai ou le fondu à partir de sa position suspendue. Les autres séquences, les entrées, les faders et le timecode partagé continuent. Un nouveau GO remplace cette lecture. Le bouton est désactivé sur une réponse absente, périmée ou incohérente. Si le moteur a lancé une nouvelle cue, même de même numéro, il refuse la commande adressée à l’ancienne lecture. L’horloge se recale à la lecture suivante. La pause est volatile et les [règles détaillées](pause-sequence.md) précisent les changements possibles pendant la pause.

Essai reproductible avec le moteur optimisé et une fenêtre Tk masquée dans `python3 -B tests/hold_ui.py`.

## Examiner la provenance d’un niveau

Sélectionner une cue et choisir **Suivi…** pour retrouver la source de ses valeurs absolues et relatives, y compris les presets et les recettes. La [vue de suivi des cues](origine-cues-ui.md) permet de passer à la cue d’origine et de revenir à la ligne de travail. Cette consultation ne lance aucune cue.

## Vérification locale

La forme historique `SHEET 1` reste disponible. La feuille utilise `SHEET 1 42` pour lire la séquence 1 avec le numéro de requête 42. La réponse commence par `OK SHEET #42` et finit par la révision du même relevé. Le numéro de requête est un entier positif sur 64 bits. Les réponses tardives, étrangères ou antérieures à la dernière révision connue de ce moteur ne réactivent pas une saisie.

Avec la révision 18, une modification peut prendre la forme `PARTEDIT 18 43 CUE_TIME 1:2 500 100`. Le succès donne `OK CUE_TIME 1:2 500 100 revision=19 #43`. Le refus commence par `ERR PARTEDIT #43`. Seules les commandes CUE_TIME, FOLLOW et TRACKING sont admises dans cette forme étiquetée. Le journal ne contient que la commande interne. Les autres usages de PARTEDIT et les fichiers de spectacle restent compatibles.

Les essais utilisent des fenêtres Tk masquées, des séquences fictives et le moteur optimisé du projet dans un dossier de travail temporaire. Ils couvrent notamment le réemploi du numéro d’une cue pendant la saisie, le rejet des réponses tardives, le retour après déconnexion, une erreur de sauvegarde automatique, les niveaux DMX 16 bits de deux cues et l’annulation, le rétablissement, la sauvegarde puis le rechargement du spectacle.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_BUILD_JOBS=2
cargo build --locked --offline --release
python3 -B tests/cues_ui.py
python3 -B tests/cues_revision.py
python3 -B tests/hold_ui.py
```
