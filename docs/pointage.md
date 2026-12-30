# Pointer un appareil vers une cible sans commander le plateau

Dans **Vues → Scène 3D en direct**, choisis un appareil, puis **Optique… → Pointage…**. Le panneau travaille sur une copie des données déjà affichées par la scène. Aucune action du panneau ne demande une trame, ne déplace un appareil ni n’écrit dans le spectacle, le plan, le profil local ou les calibrations. Une fermeture abandonne le calcul.

## Préparer une position

1. Vérifie l’ID, l’univers et la première adresse. La pose utilisée est celle du dessin de scène. Une pose **Indicatif** ou **MVR hors plateau** signale qu’il faut vérifier l’implantation. Les champs de montage en attente dans la scène ne font pas partie du calcul.
2. Vérifie les extrémités de pan et de tilt dans la [fiche optique](optique.md). Le pointage accepte aussi la saisie optique valide encore non enregistrée. Les boutons d’essai **0**, **32 768** et **65 535** du diagramme ne changent pas les codes de référence du pointage.
3. Saisis **Z**, hauteur de la cible au-dessus du sol. Saisis ensuite **X** et **Y** ou touche le plan. La grille est métrique, avec le public en bas du dessin. X va de −8 à +8 m, Y de −5 à +5 m. Z doit être positif ou nul et strictement inférieur à la hauteur de la tête. Saisie au point ou à la virgule, jusqu’à quatre décimales.
4. La croix ambre marque le point demandé. Le carré blanc indique la projection verticale de la tête. Le bleu indique la course théorique continue, avant l’arrondi DMX. L’ellipse verte représente le cône à la hauteur de la cible. Le cercle indique l’impact de l’axe **après** arrondi des codes. Un cercle rouge en bord de dessin indique une sortie du plateau.
5. Compare les possibilités avec **‹** et **›**. La première minimise la variation des codes de pan et de tilt. La loupe affiche le décalage entre la demande et l’impact en millimètres avec un rayon adapté à l’écart. Un petit écart à l’écran ne garantit pas la précision d’un appareil réel.

**Centre** ramène X et Y à zéro. **Verticale** place la cible sous la tête. **Sol** remet seulement Z à zéro. **Axe relevé** ramène X et Y à l’intersection de l’axe de référence et du plan de cible. Cette action est indisponible si l’axe dépasse la limite de rendu, s’il manque le plateau à cette hauteur ou si Z est incorrect.

Lorsqu’un seul axe est mobile, la cible admissible suit un segment ou un arc. Une cible saisie ou cliquée en dehors de cette ligne reste refusée. **Projeter sur la course** permet de la remplacer volontairement par un des points les plus proches de la trajectoire continue à la même hauteur. Le calcul tient compte des limites du plateau. Pour ce bouton, **Verticale** et **Axe relevé**, la vue conserve le point calculé en pleine précision et signale l’arrondi des champs X et Y. Modifier X ou Y reprend les deux coordonnées affichées.

## Lire les résultats

| Indication | Sens |
|---|---|
| Réf. | Code de l’axe dans la trame figée, ramené sur 16 bits. |
| Code 16 | Code effectivement représentable par le mode. Sur 8 bits, l’octet est multiplié par 257. |
| Gros et Fin | Adresse DMX dans l’univers affiché, suivie de la valeur d’octet. Un tiret indique un canal absent. Le canal fin peut précéder le gros ou se trouver à distance. |
| Montage et optique | Angles du montage puis contributions du pan et du tilt. L’inclinaison résultante inclut les deux. |
| Écart | Distance horizontale entre l’axe calculé et la cible à sa hauteur. ΔX et ΔY donnent l’impact moins la demande. |
| Erreur | Angle entre le rayon demandé et celui que produiraient les codes calculés dans ce modèle. |
| Cible hors cône | L’arrondi a décalé la cible en dehors de la section géométrique du faisceau. |

Le panneau compare des **codes de sortie**, déjà affectés par les réglages de conduite. Un code affiché ne donne pas directement la valeur à saisir au programmeur si l’appareil comporte des corrections, des inversions ou des limites de calibration.

La trame reste figée pendant la comparaison. Une perte de signal, une nouvelle trame après absence ou une variation de pan, tilt, zoom, iris ou diffusion est signalée. **Reprendre le relevé** reprend les données actuellement disponibles dans la scène et recalcule l’ordre des solutions. En l’absence de trame, le panneau utilise le milieu représentable des courses, soit 32 768 sur 16 bits ou l’octet 128 sur 8 bits. Il suppose alors l’iris ouvert et aucune diffusion. **Axe simulé** utilise cette même hypothèse.

Un changement de pose ou d’optique retire les résultats. Après un changement d’appareil, de patch ou de moteur, vérifie la fiche **Optique** et utilise au besoin **Relire la sélection** avant **Reprendre le relevé**. Les calculs restent locaux.

## Géométrie et limites

Le modèle reprend les conventions de la [scène](scene3d.md). L’azimut zéro vise vers −Y, +90° vers +X. Pour une cible décalée de `dx` et `dy` sous la tête d’une hauteur `h`, le pointage calcule les deux angles suivants en degrés.

- L’azimut vaut `atan2(dx, −dy)`.
- L’incidence depuis la verticale descendante vaut `atan2(hypot(dx, dy), h)`.

Pour une même direction, on peut inverser le signe de l’inclinaison et tourner de 180°. Le calcul essaie les deux familles et tous les tours de pan autorisés. Il retranche l’azimut et l’inclinaison du montage pour retrouver les deux positions optiques. Une course décroissante inverse le sens de l’interpolation. Un axe absent laisse agir le montage seul. Deux extrémités identiques donnent un angle fixe et conservent le code de référence. À la verticale, tout azimut convient et le pan est conservé.

La limite absolue de l’inclinaison avec montage est **55°**, soit un rayon maximal de `h × tan(55°)`. Le calcul écarte les orientations impossibles. Il choisit les codes les plus proches des angles demandés dans chaque branche, avec un code voisin intérieur si l’arrondi du tilt franchit la limite. Pour chaque solution, il refait la projection avec les codes obtenus. Les couples distincts sont classés par la somme des carrés des variations de codes sur 16 bits, puis par l’écart à la cible. Ce classement estime une variation des commandes. Il ne prédit ni le temps de trajet, ni le chemin mécanique, ni les collisions.

La course bleue est une aide de lecture avec des arcs échantillonnés tous les 3° au maximum. La position et les erreurs sont calculées analytiquement. Le cône reprend le zoom, l’iris et la diffusion du modèle, dans la limite d’ouverture totale de 60°. Le dessin reste visible à intensité nulle et ne tient compte ni des gobos, ni des obturateurs, ni des occultations. Aucune estimation en lux. Le modèle associe les angles par addition selon la convention de Lanterne. Il ne résout pas la cinématique détaillée d’une lyre ou d’un montage incliné arbitraire.

## Vérifier sans matériel

Dans une scène d’essai avec un appareil **WASH**, saisis dans la fiche optique un pan de −360 à +360° et un tilt de −90 à +90°. Inutile d’enregistrer. Avec un montage à X et Y nuls, Z de 5 m et les deux angles de montage nuls, vise X = 0, Y = −4, Z = 1. L’incidence demandée est de 45°. Trois orientations de pan donnent une inclinaison positive, deux une inclinaison négative. Les flèches permettent de comparer ces cinq possibilités. **Verticale** doit ensuite ne garder qu’une solution. Une cible de même hauteur que la tête retire tous les codes proposés.

Le banc suivant crée uniquement des fenêtres masquées, une scène synthétique et un substitut local de pupitre.

```sh
TMPDIR="$PWD/.tmp" python3 -B tests/scene_aim.py
```

Il confronte les résultats à des vecteurs calculés indépendamment, vérifie les limites et les axes fixes ou inversés, puis exerce les changements de trame, la sélection, les fenêtres et leur fermeture.
