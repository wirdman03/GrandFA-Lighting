# Grille de sélection

Les positions de la grille sont logiques. Une position ne déplace aucun appareil dans le plan de feu. L'ordre de sélection, les coordonnées et la répartition sont propres au programmeur direct ou aveugle. STOREGROUP les mémorise et GROUP les rétablit. La commande GROUPS énumère les groupes. GRIDVIEW renvoie l'état courant et GRIDVIEW 5 celui du groupe 5, sans changer la sélection. Ajouter le suffixe SIGNED pour lire aussi les [coordonnées négatives](grille-signee.md).

```text
SELECT 7 2 9 4
GRID MAP 7:0:0 2:1:0 9:3:0 4:4:0
DISTRIBUTE X WINGS 2
STOREGROUP 5
SET DIM 0 THRU 65535
```

La ligne possède cinq positions dont une libre au centre. Les rangs sont 0, 1, 1, 0. Le sommet inoccupé conserve son rang 2. Aucune compression des trous, donc les deux appareils intérieurs reçoivent 32 768 et les deux extrémités 0. Pour ignorer les trous, utiliser DISTRIBUTE ORDER.

## Construire et parcourir

- SELECT accepte les ID, les plages THRU croissantes ou décroissantes, et ALL pour le patch complet. Le premier passage d'un ID fixe sa place. Chaque ID d'une plage doit exister. SELECT ADD et SELECT REMOVE modifient l'ordre courant. Ces opérations repartent d'une ligne sans transformation.
- GRID MAP remplace la sélection par 1 à 1 024 éléments ID:X:Y ou ID:X:Y:Z. La forme classique accepte trois coordonnées entières de 0 à 65 535. La forme `GRID MAP SIGNED` accepte aussi les valeurs négatives jusqu’à −65 535 avec un écart maximal de 65 535 par axe. Un ID et un emplacement ne peuvent être réutilisés. La liste suit l'ordre de saisie.
- GRID FIT largeur crée des lignes, GRID FIT largeur hauteur crée des plans superposés. Les commandes historiques GRID largeur SNAKE ou COLUMN construisent une grille avant de la relire.
- GRID ORDER X parcourt les rangées, Y les colonnes et Z les profondeurs. GRID ORDER SNAKE inverse les rangées impaires. GRID ORDER REVERSE renverse la liste. GRID SHUFFLE 42 mélange la liste avec une graine de 32 bits. Ces commandes conservent les positions.
- GRID FLIP X, Y ou Z inverse les coordonnées entre leurs bornes. GRID SWAP X Y permute deux axes. Une permutation d'axes et une nouvelle implantation réinitialisent la répartition.

## Déplacer des rangées et des blocs

```text
SELECT 1 THRU 11
GRID FIT 4
GRID ROTATE Z 90
GRID TRANSLATE 10 4 0
GRID TRANSLATE 0 0 1 ONLY 1 THRU 4
GRID ROTATE X -90 ONLY 1 THRU 4
```

`GRID ROTATE axe angle` accepte X, Y ou Z et les angles 90, 180, 270, −90, −180 et −270 degrés. Utiliser le signe ASCII `-` dans le pupitre. L'angle positif suit la règle de la main droite dans le plan YZ, ZX ou XY respectivement. En XY avec Y croissant vers le bas de l'écran, +90° tourne dans le sens des aiguilles d'une montre. Un quart de tour échange largeur et hauteur dans le plan choisi. Le rectangle englobant conserve ses coordonnées minimales, les trous pivotent avec les appareils et l'axe de rotation reste inchangé. Une rotation réinitialise la répartition sur l'ordre de sélection.

`GRID TRANSLATE dx dy dz` accepte trois écarts entiers de −65 535 à 65 535 et conserve la répartition. Les déplacements sont simultanés. Les deux commandes conservent l'ordre des ID. Par défaut elles agissent sur toute la sélection, y compris au-delà des 1 024 éléments de GRID MAP. Pour agir sur une partie seulement, ajouter `ONLY 7 9 12 THRU 15` ou `ONLY GROUP 5`. La rotation utilise alors le rectangle de cette partie. Un groupe fournit uniquement les ID, ses coordonnées enregistrées restent intactes. Chaque ID doit figurer une seule fois et appartenir à la sélection courante.

Pour franchir zéro ou déplacer une grille contenant des valeurs négatives, utiliser `GRID TRANSLATE SIGNED dx dy dz`. Le moteur refuse toute l'édition si une coordonnée finale ou l’étendue dépasse les [limites du mode choisi](grille-signee.md), si deux ID finissent dans la même case ou si une translation rend la répartition impossible. Les valeurs programmées et l'historique restent inchangés. Une commande acceptée forme une étape annulable, un lot BATCH entier également.

## Ordre depuis le centre ou les extrémités

`GRID ORDER CENTER` part du milieu de la liste. `GRID ORDER EDGES` part de ses extrémités. Ajouter `BLOCK n` pour permuter des blocs consécutifs de 1 à 65 535 ID. L'ordre interne reste inchangé. Un dernier bloc incomplet compte pour un bloc. En cas d'égalité, le premier bloc rencontré dans la liste d'origine passe en premier.

Avec 1 à 9 et des blocs de deux, CENTER donne **5 6 · 3 4 · 7 8 · 1 2 · 9**. EDGES sur la liste initiale donne **1 2 · 9 · 3 4 · 7 8 · 5 6**. Les deux conservent les coordonnées et la répartition. Ces commandes travaillent sur le parcours courant. Pour partir des rangées physiques de la grille, lancer d'abord `GRID ORDER X`.

## Valeurs et phases

```text
SELECT 1 THRU 12
GRID FIT 12
DISTRIBUTE X BLOCK 2 GROUPS 5 OFFSET 1 WINGS 2 REVERSE
SET DIM 0 THRU 65535
```

DISTRIBUTE accepte ORDER, X, Y ou Z. Les options sont indépendantes de leur ordre d'écriture et ne se répètent pas. Leur effet se calcule dans cet ordre.

1. `BLOCK n` regroupe de 1 à 65 535 positions successives, trous compris. La première coordonnée occupée sur l'axe donne le départ. ORDER se fonde sur la liste de sélection sans trous.
2. `GROUPS g` répète un motif de g blocs, entre 1 et le nombre de blocs disponibles, avec un maximum de 65 535. Cette option ne crée aucun groupe mémorisé. Sans elle, la longueur du motif couvre toute l'étendue, jusqu'à 65 536 positions.
3. `OFFSET k` décale le départ de −65 535 à 65 535 blocs. Le bloc d'indice b reçoit la position (b + k) modulo la longueur du motif. Avec trois groupes, −1 donne 2, 0, 1, 2, 0, 1…
4. `WINGS w` replie le motif en aller-retour avec 1 à 32 ailes. Une aile donne une progression linéaire. Pour plusieurs ailes, l'étendue E vaut la longueur du motif moins un. Pour chaque position p, on calcule t = (p × w) modulo (2 × E). Le rang est la partie entière de min(t, 2 × E − t) / w. Une étendue inférieure au nombre d'ailes est refusée sauf pour une seule aile.
5. `REVERSE` échange les extrémités en retranchant le rang du maximum théorique, partie entière de E / w. Un motif d'un bloc reçoit toujours la première valeur.

L'exemple donne les rangs **1 1 · 0 0 · 1 1 · 2 2 · 2 2 · 1 1**. Sur un gradateur 8 bits, les niveaux sont 128, 128, 0, 0, 128, 128, 255, 255, 255, 255, 128, 128.

SET et ADJUST avec THRU interpolent entre les extrémités de la répartition. PHASER et CYCLE multiplient leur incrément de phase par le même rang. La modification d'une distribution ne recalcule pas les valeurs déjà dans le programmeur. Il faut appliquer à nouveau la commande de programmation. Une recette de preset continue de suivre la liste des membres de son groupe.

## Lecture et sauvegarde

`GRIDVIEW 0 42` lit la sélection et `GRIDVIEW 5 42` lit le groupe 5. Le numéro 42 identifie la réponse. Chaque ligne contient les champs `group axis block wings reverse [cycle offset] span blind count groups`, puis les points `id@x@y@z@rang`. Le processus ajoute la révision pour l'édition protégée par GRIDEDIT. Le couple facultatif `cycle=5 offset=1` apparaît uniquement avec GROUPS ou un décalage non nul. `cycle=0` indique la longueur automatique. L'étendue d'interpolation span vaut au moins 1 même si tous les rangs sont nuls.

Les commandes sans ces options conservent l'ancien format de réponse. Les journaux de spectacles v1 et v2 existants restent lisibles. Un spectacle enregistré avec ces nouvelles commandes nécessite une version du moteur qui les connaît. L'état des groupes, du programmeur direct et du programmeur aveugle se reconstruit au chargement. Les niveaux d'une cue enregistrée restent indépendants des changements ultérieurs de grille.
