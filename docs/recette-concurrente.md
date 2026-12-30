# Contrôler un lot de recettes pendant la conduite

Une fusion modifie les liens au prochain départ. Elle laisse les pistes déjà lancées en place. Pour savoir pourquoi une intensité diffère de l’aperçu, vérifier séparément les origines suivies, les propositions de chaque séquence et les deux propriétaires de l’attribut.

Le banc de conduite vérifie ce cas sur trois séquences actives. La cue `7:4.125` hérite de DIM absolu et relatif depuis `7:2.5`. Elle porte PAN et un témoin DIM manuel sur le quatrième appareil. Les deux cues ont figé leurs liens entre appareils et presets à partir du groupe 7. Sur le deuxième appareil, une saisie de 12 315 masque l’absolu calculé. La correction signée reste présente.

## Reproduire

Utiliser un moteur de la même version que le dépôt. Depuis sa racine, avec Python 3.10 ou plus récent, lancer le script sans optimisation.

```sh
python3 -X utf8 -B tests/recipe_concurrent.py
```

Le script cherche le moteur dans `target/release`. L’option `--engine chemin` permet d’en désigner un autre. Le dossier temporaire sous `.tmp` ne contient que les journaux synthétiques de cet essai. Les échanges utilisent les tubes du processus privé et les témoins internes du moteur sur boucle locale. Aucune liaison de sortie n’est configurée.

Le bloc `SHOW` donne la préparation complète. Le script lance `GO 41:1`, `GO 3:1` puis `GO 7:4.125`. Il remplace les membres 1 et 2 du groupe 7 par 2 et 3 sans rappeler la cue. Les deux calculs deviennent périmés. Le master de lecture 3 est affecté à la séquence 7. Sa baisse de 43 021 à 23 029 force la 7 à céder l’absolu de l’appareil 1 à la 41. Elle invalide aussi la confirmation précédente. Après annulation de cette baisse, le script prépare et confirme un nouveau lot dans l’ordre 4.125 puis 2.5.

## Distinguer les étapes

| Lecture | Juste après la fusion | Après le GO suivant de 7:4.125 |
|---|---|---|
| `COOKPAGE` et `TRACKVIEW` | Liens à jour sur 2 et 3 | Mêmes liens |
| `PLAYTRACK` sur la 7 | Les pistes 1 et 2 restent lancées | Les pistes 2 et 3 sont lancées |
| `TRACE 1 DIM` | Base 31 791, correction −2 445, toutes deux de la 7 | Base 23 049 de la 41, correction +3 440 de la 3 |
| `TRACE 3 DIM` | Base 23 049 de la 41, correction +3 440 de la 3 | Base 31 791, correction −2 445, toutes deux de la 7 |

À rang égal, les intensités absolues HTP des séquences 41 et 7 priment sur la 3 en LTP. La correction relative et PAN suivent le dernier GO détenant chaque piste. `MIXVIEW` donne le rang, le fader, le master de lecture et l’ordre des départs. Un passage de la 3 au rang 160 lui donne les trois premiers appareils, y compris en intensité absolue.

Le calcul indépendant utilise des fractions exactes arrondies à l’entier le plus proche. Les trois couples fader et master de lecture donnent des gains DIM de 46 109 pour la 41, 55 073 pour la 3 et 39 987 pour la 7. Après fusion des lectures, le grand master vaut 50 111 et l’inhibition des appareils 1 et 3 vaut 46 131. L’appareil 3 reste soumis à l’inhibition malgré son exemption du grand master. PAN ne subit aucun de ces gains.

| État | DIM 1 | DIM 2 | DIM 3 | DIM 4 | Univers 1 | Univers 2 |
|---|---:|---:|---:|---:|---|---|
| Avant le nouveau GO | 15 795 | 15 755 | 18 646 | 9 964 | `3d33 b332f43d` | `48d400d6 27` |
| Après le nouveau GO | 14 258 | 15 755 | 20 657 | 9 964 | `3d33 b2d55337` | `503300b1 27` |
| Séquence 3 au rang 160 | 29 436 | 41 817 | 38 496 | 9 964 | `a3d4 fcd55372` | `96d40060 27` |

Les niveaux DIM sont les résultats sur 16 bits avant conversion aux adresses physiques. Les colonnes hexadécimales montrent les adresses 1–2 et 509–512 de l’univers 1, puis 1–4 et 512 de l’univers 2. DIM 1 a l’octet fin en 509 et le fort en 512. DIM 3 a le fort en 1 et le fin en 4. Les canaux 8 bits utilisent l’arrondi du niveau divisé par 257. Le script vérifie les deux trames entières au même instant, y compris les adresses inutilisées.

## Portée de la preuve et de la reprise

La [simulation v7](recettes-fondu.md) mesure la 7 seule sur les copies du spectacle. Aux trois instants choisis, DIM 2 vaut alors 3 876 au lieu de 15 755 en conduite. La 41 n’y propose pas son intensité. Après fusion, les octets de l’univers 2 coïncident pourtant, car la 7 y gagne déjà toutes les pistes. Cet accord sur un univers ne valide pas l’autre.

Une annulation rétablit les deux anciens calculs en un geste. Rétablir réinstalle les deux nouveaux. Chaque fois, le mélange déjà lancé persiste jusqu’au GO suivant. Au total, le script vérifie 19 états de conduite et 12 trames simulées. Il compare aussi les journaux octet par octet. Il interrompt uniquement le premier moteur privé après confirmation de l’autosauvegarde. Un moteur neuf relit les nouveaux liens par `RESUME`, puis les anciens par `LOAD` depuis la sauvegarde manuelle. Chaque lecture commence au repos et exige trois nouveaux GO pour retrouver le mélange.

Ce scénario emploie des départs sans délai ni fondu. Il contrôle des états stables et la perte du processus après écriture. Les transitions intermédiaires, une coupure pendant l’écriture et les appareils physiques restent hors de ce contrôle. Voir aussi [la règle des priorités](priorites.md) et [la revue des calculs figés](recettes-lots.md).
