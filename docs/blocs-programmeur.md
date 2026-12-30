# Programmer plusieurs blocs en un geste

Une tête peut avoir son propre canal de couleur et commander la plage de vert de plusieurs pixels. Pour envoyer une valeur différente à chaque ID, sélectionne tous les blocs visés. L’ordre de sélection ne détermine aucune valeur. Un ID en plus ou en moins bloque la saisie.

## Exemple sur une copie vide en répétition locale

```text
PATCH 41 1 509 COLOR=4+2,GOBO=1
PATCH 42 2 1 R=3+1,G=2
PATCH 43 2 510 R=3+1,G=2
SELECT 43 41 42
SETCELLS 41 COLOR 32768 43 G 32896 42 G 257 41 GOBO 257
```

Sur le premier univers, le gobo vaut 1 à l’adresse 509. La couleur vaut 128 à la 512 et 0 à la 510. Sur le deuxième, le vert vaut 1 à l’adresse 2 et 128 à la 511. Les deux rouges conservent leur valeur. Le programmeur garde la sélection 43, 41, 42. Une seule commande `UNDO` retire les quatre modifications. `REDO` les rétablit ensemble.

## Contrat du moteur

- Après `SETCELLS`, écrire de 2 à 128 triplets **ID attribut niveau** pour au moins deux appareils ou blocs distincts. Utiliser un seul espace de séparation, un ID entre 1 et 65 535 et un niveau de 0 à 65 535 en décimal sans signe ni zéro de tête. La commande est limitée à 4 096 octets.
- Chaque couple ID et attribut ne peut apparaître qu’une fois. L’attribut doit exister sur cet ID. Tous les ID doivent être sélectionnés, et tous les ID sélectionnés doivent recevoir une valeur.
- Le moteur vérifie l’ensemble avant d’écrire le premier niveau. Les canaux prennent la même origine temporelle. Le temps du programmeur, les corrections signées, la calibration et le mélange restent applicables. En aveugle, les valeurs ne sortent pas en direct.
- Le pupitre ajoute `PROGEDIT` puis la révision lue. Une révision caduque, épuisée ou non canonique bloque l’édition. Le chemin local `PROGEDIT 4 DIRECT SETCELLS …` permet une prise à la roue sans le temps du programmeur. Le réglage du temps reste disponible pour le geste suivant.
- Seuls les ID, attributs et niveaux absolus entrent dans le journal. Une relecture et une annulation n’exigent pas le fichier de définition. Une version antérieure à cette commande ne peut pas relire un spectacle qui la contient. Conserve la copie antérieure avant un changement de version.

La ligne de commande exprime des niveaux. Elle ne connaît pas les plages GDTF et ne convertit pas les codes bruts. Pour un octet sur huit bits, multiplier le code par 257. Les canaux sur seize bits prennent leur code complet.

Les essais des valeurs par bloc comparent deux univers complets, un rechargement, le retour en arrière, une correction signée en aveugle et la limite de 128 triplets. Les [essais de temps](../src/control/time_masters.rs) observent le début, le milieu et la fin de deux fondus, ainsi que la prise directe et le refus d’un geste périmé.
