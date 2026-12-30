# Personnalités et adressage

Contrat P1 et P2. Les adresses affichées vont de 1 à 512. Une personnalité fixe le sens et l’ordre des octets avant la programmation. Les niveaux du moteur restent sur 16 bits jusqu’au dernier calcul.

```text
PATCH 11 1 503 DIM=1,PAN=2+5,TILT=3+6,R=4,G=7,B=8,ZOOM=9,FOCUS=10
PATCH 12 2 1 WASH
REPATCH 12 2 32
MOVESET 11:2:32 12:1:1
RIG 2
PERSONALITY 11
UNIVERSES
```

Un attribut est associé à un offset de poids fort, puis éventuellement à un offset fin séparé par un signe plus. Les offsets se comptent à partir de 1 dans le mode. Ils peuvent être inversés ou éloignés. L’empreinte réserve tous les canaux de 1 au plus grand offset, trous compris. Un attribut et un offset ne peuvent apparaître qu’une fois. Pas de chevauchement, de saut d’univers, d’adresse d’entrée vidéo partagée avec une sortie ou de troncature implicite. Les trous restent à zéro.

Le changement d’adresse conserve l’ID et les références des groupes, des cues, des cellules et des liaisons vidéo. MOVESET vérifie le résultat de toutes les permutations avant de valider en une seule édition. Une erreur laisse aussi les lectures intactes. Le [remplacement de modes](remplacement.md) vérifie en plus les anciens attributs et les largeurs des entrées vidéo.

Sur un mode additif sans DIM physique, le moteur ajoute un DIM virtuel. Il est à plein par défaut. Sa valeur après master et étalonnage multiplie les composantes additives avant encodage. Les couleurs du mode avec gradateur physique restent indépendantes du master. Un mode sans gradateur ni composante additive, par exemple deux axes seuls, ne dispose pas de DIM. Un tel mode ne participe pas aux liens CELL. Les sources vidéo transportent les valeurs fines sur deux octets consécutifs à partir du canal d’entrée indiqué. La sortie les redistribue aux offsets de la personnalité.

Les noms des modes intégrés désignent des configurations originales de Lanterne. Vérifier le plan de canaux du constructeur avant d’entreprendre un travail de terrain. Les paramètres de roue et d’obturateur sont des valeurs brutes. Ils ne sélectionnent aucun symbole ou plage de fonctionnement par nom.

## Modes intégrés

| Mode | Canaux dans l’ordre d’émission |
|---|---|
| DIM, DIM16 | Intensité sur un ou deux octets |
| RGB, RGBW, RGBAW | Intensité puis composantes dans l’ordre du nom |
| PIXEL, PIXELW | RGB ou RGBW sans gradateur physique |
| PAN16 | DIM, PAN sur deux octets |
| WASH | DIM, PAN et TILT sur deux octets chacun, R, G, B, W, ZOOM, STROBE |
| SPOT | DIM, PAN et TILT sur deux octets chacun, C, M, Y, CTO, ZOOM, FOCUS, IRIS, GOBO, GOBOROT, PRISM, SHUTTER |

Les 52 noms utilisables figurent dans la liste des attributs du programmeur et dans [profiles.rs](../src/profiles.rs). AUX1 à AUX16 servent de canaux libres. Une définition occupe au maximum 1 024 caractères ASCII. Une seule ligne PATCHSET ou MOVESET peut contenir jusqu’à 1 024 appareils. Depuis la console, chaque lot occupe au maximum 60 000 octets, commande comprise.

## Prévalidation et lecture

```text
PATCHVIEW 1 100
PATCHCHECK 101 PATCHSET 51:1:1:PIXEL 52:1:4:PIXEL
PATCHCHECK 102 MOVESET 11:2:32 12:1:1
```

Le numéro est repris dans la réponse avec le préfixe #. L’éditeur essaie la proposition sur une copie du journal. READY signifie que la proposition a réussi sur cette copie. INVALID donne la première erreur. Le moteur contrôle de nouveau le patch au moment de l’écriture. Aucune réservation d’adresse entre les deux actions. La vue de patch ignore les réponses qu’elle n’attend plus.

Les aperçus 2D et 3D décodent les offsets réels. Le plan 3D représente PAN sur 270°, TILT sur ±35° autour du montage, limité à ±55° vers le sol, et ZOOM par un coefficient de rayon de 0,45 à 1,8. Le mélange additif et les filtres CMY sont illustratifs. La [vue 3D](scene3d.md) propose des gobos fictifs sur deux roues, selon une convention d’essai facultative. Elle n’interprète pas les plages des roues physiques, le stroboscope ou les canaux constructeur.

## Preuves

Les tests de personnalités vérifient adressage à 512, retours vidéo, étalonnage, détection des octets modifiés, références pendant permutation et rejeu. Le parcours Python compare les dix modes d’affichage au binaire, décode les images de l’aperçu et contrôle l’invariance du journal et des lectures pendant la prévalidation.

## Repos et étalonnage

```text
HOME 11 PAN 32768
CURVE 11 PAN 0:0 15000:10000 50000:53000 65535:65535
CALIBRATE 11 PAN 65000 500
CALIBRATION 11 PAN
CURVE 11 PAN RESET
HOME 11 PAN RESET
```

La valeur HOME s’applique quand aucune source ne détient l’attribut. Un fondu de libération se dirige vers la nouvelle source ou vers HOME. Le repos implicite est zéro, sauf DIM virtuel à plein. La modification de HOME est interdite pour DIM et les composantes additives. La requête CALIBRATION donne le repos, les bornes et les points de la courbe sans ajouter d’édition.

Le calcul de sortie applique, dans cet ordre, le mélange et les corrections du programmeur, les facteurs des intensités, la courbe et enfin le changement d’échelle entre les deux bornes CALIBRATE. Le DIM virtuel corrigé multiplie les couleurs corrigées avant quantification. Une courbe accepte 2 à 32 couples entrée et sortie sur 16 bits. Ses abscisses strictement croissantes vont de 0 à 65 535. Les valeurs intermédiaires sont interpolées linéairement avec arrondi au plus proche et les demis vers le haut. Pour DIM, la première ordonnée doit être 0 et l’ordre des ordonnées est non décroissant. La borne basse doit rester à zéro. Pour les autres paramètres, une courbe descendante est possible et les bornes peuvent être inversées. La libération d’une courbe laisse les bornes intactes. Pour retrouver les bornes initiales, utiliser CALIBRATE avec 0 et 65535.
