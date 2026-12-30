# Plusieurs pixels sur plusieurs départs DMX

**Un ID par pixel, une adresse de base par départ et un seul appareil MVR.** Ce cas utilise le format de placement M4. Il concerne les appareils dont au moins deux pixels partagent un départ, avec au moins un autre départ utilisé. Pour une seule cellule par départ, consulter [le cas M3](gdtf-references-breaks.md). Pour un seul départ, consulter [les matrices M2](gdtf-cells.md).

## Préparer l’import

1. Choisir le mode GDTF ou la scène MVR. Vérifier sur la ligne le nombre de breaks et le nombre d’ID. Cocher **Conserver les ID numériques du MVR** pour réutiliser le numéro d’ancre. Les ID suivants doivent être disponibles.
2. Ouvrir **Départs DMX…**. Dans un GDTF seul, la première adresse vient de l’import. Pour les départs suivants, saisir l’univers et l’adresse de **base** du départ. Toutes ses lignes changent ensemble. **Suivant** passe au départ suivant. Les adresses d’un MVR sont en lecture seule.
3. La colonne **Pixel** indique le début de l’intervalle du pixel. Sélectionner une ligne pour vérifier sa base, son décalage, les offsets locaux et les adresses physiques dans l’ordre des poids. **Voir les plages DMX…** donne les offsets effectifs depuis le début du départ, décalage déjà inclus.
4. Pour un GDTF, **Retenir les départs** garde le plan dans la fenêtre d’import. Seul **Ajouter le patch** transmet le lot. Un échec d’assemblage, une collision ou une révision modifiée entre deux pages bloque l’ensemble.

## Exemple à quatre pixels

Le premier départ débute en 3.500, le deuxième en 9.3. Chaque canal de gradateur porte ses deux octets aux offsets locaux 3 puis 1. Les pixels couleur utilisent les offsets 1, 2 et 3.

| ID | Nom | GDTF | MVR | DMXOffset | Début du pixel | Adresses physiques |
|---:|---|---:|---:|---:|---|---|
| 41 | Ouest 2 | 1 | 0 | 11 | 3.510 | DIM 512 puis 510 |
| 42 | Ouest 1 | 1 | 0 | 3 | 3.502 | DIM 504 puis 502 |
| 43 | Est 1 | 2 | 1 | 1 | 9.3 | R 3, G 4, B 5 |
| 44 | Est 2 | 2 | 1 | 5 | 9.7 | R 7, G 8, B 9 |

L’adresse du pixel vaut `base + DMXOffset − 1`. L’adresse d’un octet de numéro local `k` vaut `adresse du pixel + k − 1`. L’offset `1.11` équivaut à 11. Le 1 désigne le premier univers dans la notation de l’offset. Il n’impose aucun univers au patch. Voir [GDTF 1.2, DMXAddress, référence de géométrie, table 49 et DMXChannel](https://gdtf-share.com/help/developers/gdtf_1_2/file-format-definition/index.html).

Les trous internes au profil, par exemple 3.511, sont réservés. Les adresses avant le premier pixel et les espaces entre deux profils, comme 3.500 et 3.505, sont disponibles pour un autre appareil, comme en M2. Les intervalles allant de la base au dernier octet de deux départs du **même appareil** doivent être disjoints. Le moteur ne reporte jamais un débordement sur l’univers suivant.

## Modifier le patch et conserver l’identité

Dans le [plan de lots](patch-lots.md), choisir un pixel puis **Prendre les lignes** sélectionne tous les départs de l’appareil. La saisie manuelle peut aussi désigner la plage complète des ID. Vérifier les deux bases de destination avant de confirmer.

Le moteur impose un unique `MOVESET` contenant tous les ID, y compris ceux qui restent en place. Les adresses de la commande sont celles des **pixels**. Par exemple, `MOVESET 41:6:11 42:6:3 43:6:14 44:6:18` place les deux départs en 6.1 et 6.14. Un changement d’univers isolé, une base incohérente sur un départ ou une modification partielle est refusé. L’ajout et chaque déplacement forment chacun un pas d’annulation.

L’export MVR 1.6 regroupe les ID en une Fixture et restitue les adresses de départ déduites du patch actuel. Les noms des pixels, leur ordre dans chaque départ, le montage du corps, ses groupes MVR et les poses de chaque pixel sont conservés. Le type GDTF généré utilise des références par pixel et une géométrie générique par profil. Toute position modifiée est recalculée relativement au corps. Si ce calcul ne peut pas être représenté assez précisément, l’export est refusé. Un fichier GDTF seul conserve les offsets et poses relatives, sans adresses physiques ni ID.

Conserver le GDTF d’origine pour les ressources et le détail des fonctions constructeur. Le journal Lanterne reste nécessaire pour les cues, groupes de sélection et valeurs programmées. Une réimportation MVR rétablit le patch. Pour comparer les trames, les tests réappliquent les mêmes valeurs aux mêmes ID. Les sorties observées sont celles du simulateur.

Pour des canaux communs pilotant tous les pixels, vérifier les conditions du [format M5 avec tête commune](gdtf-tete-pixels.md). Les anciens lecteurs ne reconnaissent pas ce format.

## Contrat et limites

- GDTF 1.2 avec références directes uniquement, canaux `Overwrite`, un enfant Break explicite par référence, avec DMXBreak et DMXOffset. Les géométries réutilisées ont une racine de pose neutre. Une seule pose de canal par modèle de pixel. Gradateur physique ou au moins une couleur additive par pixel.
- Série de 2 à 32 breaks GDTF consécutifs à partir de 1. MVR 1.6 exige ici la [convention Lanterne](gdtf-breaks.md) avec numéros explicites de 0 à N − 1 et adresses indépendantes. La spécification décrit la clé unique du départ dans [MVR 1.6, Addresses et Address](https://gdtf-share.com/help/developers/mvr_1_6/file-format-definition/index.html).
- Les références sont triées par numéro de break puis selon leur ordre XML au sein du break. Le rang global donne l’ID par `ancre + rang − 1`, quelle que soit la disposition des canaux. Les noms de pixels doivent être uniques. Chaque ligne porte sa pose monde. La première seule porte le mode, l’UUID et les parents de l’appareil.
- Au plus 512 pixels et 512 canaux DMX après expansion, 65 536 plages sur l’ensemble des types, 1 024 ID par lot et 16 Mio par transfert. Les fichiers ambigus, les références imbriquées hors du [cas des panneaux statiques](gdtf-panneaux.md), les canaux directs hors du [cas de la tête commune](gdtf-tete-pixels.md), les profils entrelacés et les substitutions MVR restent refusés. Le catalogue accepte les [têtes répétées M4](gdtf-tetes-departs.md) en v3 et les [pixels conditionnels sans tête](gdtf-pixels-conditionnels.md) en v4. La [grille des cellules](grille-repatch.md) regroupe les départs d’une matrice sous une seule ancre. Aucun lien de gradateur entre pixels n’est déduit.
- Les données de placement commencent par `M4,ancre,rang,total_pixels,break,total_breaks,offset,nom_hex,matrice_hex`. Le reste du placement suit M3. Les numéros et offsets sont en base 1, en décimal sans signe ni zéro initial. M1, M2 et M3 restent lisibles sans conversion. Un ancien moteur ou pupitre qui ignore M4 ne peut pas relire ce placement. Garder une copie du journal avant le premier ajout M4, notamment si la sauvegarde automatique est active.
