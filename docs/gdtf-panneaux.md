# Panneaux de pixels avec modules imbriqués et plusieurs départs

Un panneau peut regrouper ses pixels en barres réutilisables. Pour les modes GDTF 1.2 décrits ici, l’import calcule un seul patch à partir de toutes les références. Une barre sans canal propre ne prend aucun ID. La tête commune éventuelle occupe uniquement l’ancre. Si les barres portent leurs propres canaux, voir les [têtes répétées sur plusieurs départs](gdtf-tetes-departs.md).

## Exemple de contrôle

Dans **Départs DMX…**, vérifier chaque base et les intervalles du mode. Un MVR fournit directement les bases. Pour un GDTF seul, les renseigner avant l’ajout. Garder le journal d’origine et vérifier que les autres postes savent relire les [placements M5](gdtf-tete-pixels.md) si l’appareil a une tête commune.

| ID | Bloc | Départ GDTF | Base | DMXOffset successifs | Intervalle |
|---:|---|---:|---|---|---|
| 41 | Portique | 1 | 3.492 | tête directe | 3.492–495 |
| 42 | Nord / B | 1 | 3.492 | 5 puis 11 | 3.506–512 |
| 43 | Nord / A | 1 | 3.492 | 5 puis 3 | 3.498–504 |
| 44 | Sud / Rail / D | 2 | 9.495 | 2 puis 3 puis 9 | 9.506–512 |
| 45 | Sud / Rail / C | 2 | 9.495 | 2 puis 3 puis 1 | 9.498–504 |

Pour l’octet local de rang `k`, l’adresse vaut `base + (k − 1) + somme(DMXOffset − 1)`. Le premier octet du bloc D se trouve donc à `495 + 1 + 2 + 8 = 506`. Son DIM 16 bits en ordre `3,1` occupe 508 puis 506. Le panoramique du portique garde ses octets 495 puis 492. Les trous internes restent réservés, dont 3.494.

L’ordre des ID suit la tête, puis les départs croissants et le parcours XML en profondeur. Un pixel déclaré avant son voisin peut donc avoir une adresse supérieure. Les poses statiques composent dans l’ordre les repères de chaque parent, de chaque référence et de la géométrie des canaux, puis s’inscrivent dans la scène MVR.

## Périmètre et refus

Les [tables 9, 48, 49 et 58 de GDTF 1.2](https://gdtf-share.com/help/developers/gdtf_1_2/file-format-definition/index.html) définissent les attributs, la référence vers une racine, le décalage neutre 1 et le remplacement de `Overwrite`. Le cumul des décalages reprend la [convention de lecture des références imbriquées](gdtf-cells.md) de Lanterne. Cette interprétation se limite à un seul numéro de départ invariant par branche. La spécification ne détaille pas toutes les combinaisons imbriquées.

- Chaque référence déclare un unique Break explicite avec DMXBreak et DMXOffset. Les départs forment la série 1 à N, de 2 à 32. Les canaux des pixels portent `Overwrite`. Deux barres de départs différents peuvent partager une même feuille. Un changement de numéro à l’intérieur d’une branche bloque le mode.
- Les racines référencées ont une pose neutre. Seuls Geometry et Beam statiques sont admis autour des références. La tête éventuelle porte les seuls canaux directs, sur le premier départ, et contient toutes les branches. Aucune articulation, relation de gradation ou photométrie n’est déduite.
- Une fonction brute par canal, sur 8 ou 16 bits, pour DIM et couleurs additives, ainsi que PAN ou TILT sur la tête. Les unités physiques, sens angulaires déclarés, conditions, fonctions personnalisées, plages multiples, roues, valeurs par défaut non nulles et contrôles intermédiaires sont refusés. Les mouvements admis conservent leur valeur DMX brute sans conversion en degrés.
- Refus des cycles, chemins ambigus ou de plus de 256 caractères, poses finales singulières, collisions et dépassements. Avant développement du graphe, contrôle des 16 niveaux et 512 blocs au maximum. Le lecteur limite l’ensemble à 512 canaux par mode après expansion, 32 768 blocs et 131 072 visites de références par lecture.
- Les placements existants restent inchangés. Sans tête, le cas d’un pixel par départ utilise M3 et les départs répétés utilisent M4. L’export générique regroupe les feuilles sous un seul parent et conserve les noms composés, poses, attributs, adresses et octets. Garder le GDTF constructeur pour la hiérarchie originale et les modèles.

Le banc synthétique contrôle notamment les 512 octets des deux univers dans l’aperçu et la restitution du moteur privé après sauvegarde et réouverture, puis après réimport MVR avec les mêmes valeurs. Il ne qualifie aucun lecteur tiers ni matériel.

```sh
export TMPDIR="$PWD/.tmp"
python3 -B tests/gdtf_panel_breaks.py -v
```
