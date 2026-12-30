# R7 · Modulation à deux pas

Le module Rust `Phaser` produit la valeur absolue d'un attribut sur 16 bits à un instant donné. L'appelant fournit le temps écoulé depuis l'origine choisie, en millisecondes. Le module ne lit aucune horloge et ne possède aucun état de lecture.

`Phaser::new(low, high, period, phase, width, smooth)` accepte deux niveaux de 0 à 65 535, y compris égaux ou inversés. La période complète vaut de 2 à 4 294 967 295 ms. La phase de 0 à 359 degrés avance le cycle. La largeur de 1 à 99 % détermine la fraction du premier pas. Une configuration hors plage renvoie une erreur.

- En chenillard (`smooth = false`), le premier pas tient le premier niveau. Dès la limite du second pas, le deuxième niveau prend le relais.
- En fondu (`smooth = true`), le premier pas relie linéairement le premier niveau au deuxième. Le suivant revient au premier niveau. L'arrondi au plus proche favorise l'entier supérieur en cas d'égalité.

Avec une période de 1 000 ms, une largeur de 25 %, une phase nulle et des niveaux de 0 et 65 535, les valeurs attendues sont les suivantes.

| Temps en ms | Chenillard | Fondu |
|---:|---:|---:|
| 0 | 0 | 0 |
| 125 | 0 | 32 768 |
| 250 | 65 535 | 65 535 |
| 625 | 65 535 | 32 768 |
| 1 000 | 0 | 0 |

Une phase de 90° fait commencer ce même effet à la position 250 ms. La période est divisée selon les degrés et les pourcentages sans arrondir les frontières à la milliseconde. Le calcul direct par modulo accepte les sauts d'horloge et les retours en arrière sans dérive cumulée. À 40 Hz, un pas inférieur à 25 ms peut être entièrement manqué à la sortie. Le calcul temporel seul ne garantit donc aucune visibilité physique.

## Vérification isolée

```sh
mkdir -p .tmp
TMPDIR="$PWD/.tmp" rustc --edition 2021 --test src/phaser.rs -o .tmp/phaser
.tmp/phaser
```

Quatre tests couvrent les bornes, la répartition en quatre phases, les pas asymétriques, les périodes impaires, les arrondis et les sauts jusqu'à la durée maximale sur 64 bits. Ce générateur élémentaire est conservé pour la compatibilité. Les cycles ci-dessous prennent en charge des durées et des vitesses distinctes.

## Cycles de 2 à 64 pas

Dans **Vues → Édition de cycle**, chaque ligne d’un cycle absolu contient un niveau entre 0 et 65 535, un maintien puis un fondu vers la ligne suivante en millisecondes. Le dernier fondu retourne au premier pas. Choisir une ligne, saisir les valeurs puis utiliser Ajouter ou Modifier. Les flèches réordonnent les pas. Le graphique reflète chaque modification du tableau. **Lire le motif** recharge la définition conservée dans le spectacle. **Enregistrer et appliquer** regroupe définition et application dans un seul lot annulable. La modification d’un motif partagé affecte les lectures actives.

```text
PATTERN 9 0:100:200 65535:300:0 257:0:400
STEPS 9
CYCLE DIM 9 0 45 TC
```

Ce motif dure une seconde. Chaque appareil suivant avance de 45° sur le précédent. FREE utilise le temps depuis la programmation ou le départ individuel de l’attribut en lecture. TC utilise la position globale du [timecode](timecode.md) et suit le [tempo](tempo.md), les recherches, pauses et pertes de référence. TC STOP ramène la phase temporelle à zéro. La durée de fondu de la cue demeure indépendante. Le motif exige une durée positive à chaque pas et au plus 4 294 967 295 ms au total. Les effets historiques PHASER restent autonomes.

Pour animer le décalage ajouté à une base, choisir un [cycle relatif](cycles-relatifs.md). Le type est conservé par numéro. Une même cible peut porter simultanément un niveau absolu animé et une modulation relative.

## Courbes et vitesse partagée

```text
PATTERN 12 0:0:500:SINE 65535:0:500:EASE
CYCLE DIM 12 0 90 SYNC3
SPEED 3 150
```

Le quatrième champ du pas est facultatif. LIN, IN, OUT, EASE et SINE s’appliquent au trajet vers le pas suivant. Les seize horloges SYNC acceptent une vitesse entière de 0 à 1 600 %. Chaque changement conserve la position accumulée au centième de milliseconde. Un rechargement à froid remet l’origine au premier rendu, une modification à chaud conserve la continuité des groupes existants. Les cycles de fréquences différentes partagent l’origine, chacun conserve sa période. Voir le [guide de l’éditeur et de la sonde](cycles-ui.md) et les vérifications du moteur.
