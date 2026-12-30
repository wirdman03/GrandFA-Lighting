# Franchir zéro dans la grille de sélection

Dans [Selection Grid](grille-setup.md), active **Setup**, marque les appareils puis décale la vue vers la gauche ou le haut. Une case située avant zéro porte un signe moins. **ΔZ−** permet de passer du plan 0 au plan −1. Vérifie le bloc en cyan puis touche **Appliquer**. Un seul **Undo** rétablit les positions de départ.

Dans [l’éditeur détaillé](grille-ui.md), **Aller** centre la vue sur les coordonnées saisies. **Déplacer** prépare le tracé local. **Valider les positions** l’enregistre en repartant d’une répartition par ordre. Pour conserver la répartition en déplaçant le bloc, utilise **Translater**. Le repère reste propre à la sélection directe ou aveugle. Les positions scéniques MVR, les adresses DMX, les numéros de projecteur et les profils ne changent pas.

## Exemple sur trois projecteurs déjà patchés

```text
GRID MAP SIGNED 7:-2:0:-1 2:0:0:-1 9:2:0:-1
DISTRIBUTE X
STOREGROUP 5
GRID TRANSLATE SIGNED 2 0 1
GRIDVIEW
GROUP 5
GRIDVIEW 0 42 SIGNED
```

Le groupe 5 retrouve les abscisses −2, 0 et 2 sur le plan −1. Les rangs X sont 0, 2 et 4, y compris après la translation. Les deux cases vides participent au calcul. Un dégradé de 0 à 40 000 donne donc 0, 20 000 et 40 000. L’ordre **SNAKE** parcourt à l’envers les rangées Y impaires, y compris −1 et −3.

## Règles de saisie

- Chaque coordonnée appartient à l’intervalle −65 535 à 65 535 inclus. Sur un même axe, le maximum moins le minimum ne peut dépasser 65 535. Les extrêmes −32 768 et 32 767 peuvent coexister. Les extrêmes −1 et 65 535 sont trop éloignés.
- La forme `GRID MAP SIGNED` accepte de 1 à 1 024 points `id:x:y` ou `id:x:y:z`. L’absence de Z vaut zéro. Utiliser des entiers décimaux sans zéro de tête. Écrire `-1` avec le signe ASCII et `0` pour zéro. Les formes `+1` et `-0` sont refusées.
- `GRID TRANSLATE SIGNED dx dy dz` déplace jusqu’à 65 535 appareils, avec un déplacement maximal de 65 535 cases par axe et par commande. Les cibles `ONLY 2 7 THRU 9` et `ONLY GROUP 5` suivent les règles [des transformations](grille.md). Seul l’état final simultané compte. Une collision, une étendue excessive ou une répartition devenue impossible annule toute l’opération.
- Le pupitre choisit les formes classiques de `GRID MAP` et `GRID TRANSLATE` lorsque les coordonnées concernées le permettent. Les anciennes commandes gardent leurs limites. Pour translater une grille déjà négative, ajouter `SIGNED` même si la destination est positive.
- `STOREGROUP` conserve la sélection, les positions et la répartition. `GROUP` les rappelle. `SELECT INDIVIDUAL` garde les coordonnées réelles du sous-ensemble et restaure la sélection principale au retour. Une nouvelle sélection par ID, `GRID FIT` ou des groupes automatiques par `CREATEGROUPS` conservent leur implantation initiale habituelle.

## Relecture et sauvegarde

Le moteur garde les coordonnées locales sur 16 bits. Chaque axe utilise comme origine le plus petit nombre entre zéro et la coordonnée minimale. La valeur affichée est la somme de l’origine et de la coordonnée locale. Les groupes conservent cette origine avec leurs points. Les lectures et les comparaisons du périmètre aveugle utilisent les coordonnées affichées. La répartition utilise les écarts au minimum de l’axe, sans arrondi.

Pour lire la sélection, demander `GRIDVIEW SIGNED` ou `GRIDVIEW 0 42 SIGNED` avec ticket. Pour un groupe, utiliser `GRIDVIEW 5 SIGNED` ou `GRIDVIEW 5 42 SIGNED`. Les champs restent `id@x@y@z@rang` et seul XYZ admet un signe. Le ticket reste un entier positif de 1 à 4 294 967 295. Sur le canal du pupitre, la réponse identifiée inclut la révision à reprendre dans `GRIDEDIT <révision> GRID …`. Une révision périmée empêche l’écriture.

Dans la couche `GRIDPOS`, placer `SIGNED` après le numéro de page et avant l’éventuel `CUES3`. Les autres couches refusent ce suffixe. Sans `SIGNED`, une lecture qui devrait renvoyer une coordonnée négative est refusée explicitement. Les pages entièrement positives restent lisibles. Une lecture ne déclenche aucune cue et ne consomme aucun départ en attente.

Les anciens journaux conservent leurs valeurs, notamment 0 et 65 535. Les commandes signées sont rejouées en entier lors du chargement, d’Undo ou de Redo. Pour rouvrir un spectacle contenant une commande `SIGNED`, utiliser une version de Lanterne qui comprend cette commande. Avant de revenir à une version antérieure, conserver une copie du spectacle d’origine.
