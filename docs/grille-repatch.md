# Replacer une sélection de pixels après un changement de patch

Dans **Programmeur → Grille de sélection et groupes… → Cellules…**, le parcours **Sélection** conserve les ID actifs et leur ordre. Les positions viennent des cellules du patch. Cette opération sert par exemple à replacer sur le plan d’un mur un groupe programmé dans un ordre particulier. Elle remet la répartition sur **Ordre**, en une seule édition annulable. Elle garde les niveaux programmés, les cues et le groupe d’origine.

## Retrouver une sélection partielle

1. Dans la grille, rappeler le groupe ou préparer les ID du programmeur choisi, direct ou aveugle. Une simple consultation du groupe ne suffit pas.
2. Ouvrir **Cellules…**. **Sélection en cours** reprend les ancres dans leur ordre de première apparition. L’ordre des ancres détermine la disposition des appareils côte à côte ou par rangées.
3. Choisir **Parcours → Sélection**, puis un filtre accepté par tous les ID actifs. **Tous** inclut aussi les blocs individuels de mouvement. Régler le plan et les pas en millimètres, ou choisir **Ordre du fichier** comme plan.
4. Dans **Aperçu**, vérifier la position des trous et la colonne **Ordre**. Cliquer sur un pixel pour lire son ID, son départ et son adresse. Contrôler aussi les inversions et le programmeur indiqué en haut.
5. Cliquer sur **Sélectionner…** et confirmer. Pour retrouver ensuite cette implantation, enregistrer un nouveau groupe ou remplacer volontairement le groupe concerné.

Le parcours **Sélection** calcule d’abord les emplacements de tous les blocs compatibles des ancres choisies, puis garde uniquement les ID actifs. Une cellule omise laisse sa case vide, même en bordure ou dans le plan par ordre du fichier. L’inversion utilise le rectangle complet. Le filtre d’attribut intervient avant la projection. Changer ce filtre peut donc changer le rectangle.

Le moteur reçoit les coordonnées des seuls ID retenus. Il enregistre les trous entre eux et leurs positions absolues dans la grille. Le rectangle d’aperçu ne fait pas partie du groupe. Une future répartition sur X, Y ou Z prend pour bornes ses coordonnées occupées extrêmes, conformément aux [règles de grille](grille.md).

Les parcours **Lignes**, **Serpentin** et **Fichier** continuent de prendre tous les enfants compatibles des ancres. **Fichier** utilise le rang logique. Pour une matrice M4, les pixels sont rangés par numéro de départ, puis dans leur ordre XML à l’intérieur de ce départ.

## Lire les adresses

- Une matrice M2 possède une base. Un éventuel bloc commun porte le rang zéro et reste exclu. Sans commun, l’ancre est le premier enfant.
- Une [matrice M4](gdtf-pixels-multibreak.md) possède de 2 à 32 départs et davantage de pixels que de départs. Elle occupe une ligne par appareil. **Base 1** désigne la base du premier départ, même si un autre départ utilise un univers plus petit. L’ancre reste le premier pixel. Pour connaître l’adresse réelle de chaque pixel, sélectionner sa ligne dans **Cellules retenues**. Par exemple, **D2 U9.007** signifie que ce pixel du deuxième départ commence au canal 7 de l’univers 9. Le premier octet de poids fort peut se trouver plus loin.
- Le décalage local d’un pixel part de sa propre base, à partir de 1. Chaque octet d’un attribut se place ensuite à son offset dans ce pixel. L’ordre de sélection et le sens des octets fins sont indépendants des adresses physiques.
- Les départs M3 peuvent représenter des fonctions indépendantes. Leur placement individuel se fait dans le parcours [Mixte avec départs M3 isolés](grille-departs.md). Les [liens de gradateur CELL](fixtures.md) sont des choix de programmation. La grille ne les déduit pas des noms, des coordonnées ou du numéro d’ancre. Elle ne lit pas de coordonnées sur un lien manuel.

Le cas vérifié associe un bloc commun M2 et une matrice M4 déjà patchés. Il relie le gradateur de la tête aux cinq enfants par cinq commandes `CELL` explicites. Il n’ajoute pas de mode GDTF mêlant canaux directs et références sur plusieurs départs. Les fichiers d’échange décrivent le patch. Garder une copie du journal Lanterne pour les liens, les groupes, les calibrations et les cues.

## Exemple contrôlé sur trois univers

La tête 7 pilote son enfant 8 et les pixels 41 à 44. Le groupe 17 contient les ID 44, 8, 41, 43. Le groupe 18 contient les mêmes ID en sens inverse. Le pixel 42 garde sa programmation indépendante. Les ancres sont 41 puis 7, le plan est XY, les pas valent 500 et 250 mm et l’écart entre les deux appareils vaut une case.

| ID | Ordre du groupe 17 | Case XY | Adresse initiale | Après déplacement | Profil |
| --- | --- | --- | --- | --- | --- |
| 7 | Hors grille | — | 11.501 | 9.001 | DIM=1+5,PAN=7+3 |
| 8 | 2 | 5, 0 | 11.510 | 9.010 | DIM=3+1 |
| 41 | 3 | 1, 1 | 3.510 | 11.510 | DIM=3+1 |
| 42 | Hors sélection | 0, 1 libre | 3.502 | 11.502 | DIM=3+1 |
| 43 | 4 | 2, 0 | 9.003 | 3.506 | PIXEL |
| 44 | 1 | 3, 0 | 9.007 | 3.510 | PIXEL |

La proposition obtenue sur le groupe 17 s’écrit ainsi.

```text
GRID MAP 44:3:0:0 8:5:0:0 41:1:1:0 43:2:0:0
```

Le groupe 27 enregistre ensuite cette implantation avec `DISTRIBUTE ORDER GROUPS 4 OFFSET -1`. Les rangs sont 3, 0, 1, 2. Le dégradé de 4 001 à 58 001 produit donc 58 001, 4 001, 22 001 et 40 001 dans l’ordre du groupe. Avec `DISTRIBUTE X`, le minimum occupé est 1 et le maximum 5. Les rangs deviennent 2, 4, 0 et 1. Le trou à X = 4 est conservé.

Pour le [déplacement physique](patch-lots.md), fournir tous les ID des deux appareils, y compris l’ID 42 hors de la sélection. Le test permute les trois univers en une transaction, pendant la lecture.

```text
MOVESET 44:3:510 8:9:10 41:11:510 7:9:1 43:3:506 42:11:502
```

**Témoin de niveaux.** La tête reçoit 51 413 en intensité. Sa limite de sortie à 44 000 produit 34 519, soit `86 D7`. Les enfants utilisent le niveau brut de 51 413. Chaque multiplication sur 65 535 est arrondie séparément au plus proche. Le groupe 27 applique un facteur de 42 111. Les plafonds des ID 8, 41 et 43 valent respectivement 55 555, 33 200 et 43 690. Le pixel 42 reçoit 45 729 sans cette inhibition. Pour le panoramique, la courbe fait passer 4 660 à 12 215 puis la calibration inverse donne 53 320, soit `D0 48`. Les pixels virtuels multiplient les couleurs 65 535, 17 152 et 32 997 par leur intensité finale avant conversion sur 8 bits.

| Bloc après déplacement | Octets hexadécimaux attendus, trous inclus |
| --- | --- |
| U3, canaux 506 à 512 | `34 0E 1A 00 72 1E 39` |
| U9, canaux 1 à 12 | `86 00 48 00 D7 00 D0 00 00 AE 00 06` |
| U11, canaux 502 à 512 | `23 00 8C 00 00 00 00 00 F3 00 15` |

Le reste des trois trames vaut zéro. La comparaison porte sur les 1 536 octets à une même date du témoin local, ainsi que sur les trois aperçus de la cue. Le banc vérifie aussi les positions initiales, l’annulation, le rétablissement et la réouverture du spectacle. Il relance explicitement la cue après chargement.

## Refus et limites

La lecture paginée de `SCENEGET` conserve une révision unique. Le contrôle du patch complet précède la projection. Les limites restent de 1 024 blocs compatibles avant restriction et de 1 024 ID actifs pour **Sélection**. Un ID répété, absent du filtre ou des ancres, un commun, une ancre sans ID actif ou une sélection vide bloquent ce parcours. Une collision géométrique sur le support complet le bloque aussi, même si une cellule concernée est hors sélection. Vérifier le plan ou les pas. Le plan **Ordre du fichier** reste utilisable sans coordonnées distinctes.

La confirmation recontrôle le programmeur, le processus, la sélection, la projection et la commande ordonnée. Elle envoie au plus un `GRIDEDIT révision GRID MAP …`. Si la sélection ou le patch a changé, la proposition est retirée ou le moteur refuse la révision périmée. Attendre la grille actualisée, puis **Relire les matrices**. Le réadressage suit ses propres contrôles `PATCHCHECK` puis `PATCHEDIT`. La grille n’envoie aucune commande de changement d’adresse.

## Reproduire sans matériel

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=2
cargo test --offline --locked -j2 --test grille_repatch
cargo build --release --offline --locked -j2
python3 -B tests/grille_repatch.py
```

Les tests utilisent des données synthétiques, un moteur privé et quatre scénarios sur fenêtres Tk masquées. La géométrie et le patch sont aussi vérifiables sans fenêtre avec `python3 -B tests/grille_repatch.py Projection`. Le témoin local ne qualifie ni le câblage ni une réponse d’appareil physique.
