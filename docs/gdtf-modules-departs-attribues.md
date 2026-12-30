# Réutiliser un modèle de pixel sur plusieurs départs GDTF

Une barre de pixels peut utiliser un même modèle de diode sur deux entrées
DMX. Dans ce mode, les canaux de la diode portent `DMXBreak="Overwrite"`.
Chaque référence de diode lui attribue **un seul départ** et son propre
décalage. Une barre passive peut donc réunir des diodes de plusieurs départs.
Seules les diodes reçoivent un ID.

Dans **Départs DMX…**, vérifie les bases et les intervalles. Pour un GDTF
seul, indique une adresse de base par départ. Pour un MVR, les adresses
proviennent du fichier. Dans **Voir les plages DMX…**, vérifie le nom de
chaque pixel, son départ et ses offsets cumulés avant d'ajouter le patch.

## Un exemple de câblage

Nord et Sud réutilisent la même barre. Son rail déclare Est avant Ouest.
Les deux références pointent vers le même modèle de diode. Ouest affecte
ses canaux au départ 1 et Est au départ 2. Le gradateur prend les octets
locaux 3 puis 1 dans l'ordre de poids, le rouge prend l'octet 5. Les trous
2 et 4 restent réservés.

| ID | Pixel | Départ et base | DMXOffset de la barre, du rail, du pixel | Premier octet | Gradateur | Rouge |
|---|---|---|---|---|---|---|
| 41 | Nord / Rail / Ouest | 1 en 3.498 | 8, 3, 2 | 3.508 | 510, 508 | 512 |
| 42 | Sud / Rail / Ouest | 1 en 3.498 | 1, 3, 2 | 3.501 | 503, 501 | 505 |
| 43 | Nord / Rail / Est | 2 en 9.495 | 1, 2, 4 | 9.499 | 501, 499 | 503 |
| 44 | Sud / Rail / Est | 2 en 9.495 | 10, 2, 4 | 9.508 | 510, 508 | 512 |

Pour le rouge du premier ID, le calcul donne
`498 + (8 − 1) + (3 − 1) + (2 − 1) + (5 − 1) = 512`. Les ID suivent les
départs croissants, puis l'ordre XML des instances sur chaque départ.

Avec ces quatre pixels, le [placement M4](gdtf-pixels-multibreak.md)
conserve le début de chaque pixel. Pour déplacer tout l'appareil vers les
bases 17.1 et 17.16, les quatre adresses à saisir sont celles des pixels.

```text
MOVESET 41:17:11 42:17:4 43:17:20 44:17:29
```

Une base de 17.15 pour le second départ ferait chevaucher les deux
intervalles. Le moteur refuse le lot entier. Avec Nord seul et un pixel
par départ, le [placement M3](gdtf-references-breaks.md) garde directement
les deux bases et intègre les décalages aux profils.

## Origine des règles et limites

- Les tables 48, 49 et 58 de la [spécification GDTF 1.2](https://gdtf-share.com/help/developers/gdtf_1_2/file-format-definition/index.html)
  traitent des références à une géométrie racine, des décalages par départ
  et du remplacement de `Overwrite`. Le décalage 1 est neutre. Les offsets
  d'un canal vont du poids fort au poids faible.
- La norme ne détaille pas toutes les compositions de références imbriquées.
  Lanterne applique la [même addition que pour les barres à départs fixes](gdtf-modules-departs-fixes.md).
  Une fois le numéro attribué par la référence du pixel, chaque parent
  contribue uniquement au décalage de ce numéro. Une branche peut couvrir
  par exemple le 1 et le 3 si une autre couvre le 2. Un numéro absent,
  contradictoire ou inutilisé est refusé. L'ordre des enfants ne provoque
  aucune substitution d'un départ fixe.
- Les tables 50 et 51 de la [spécification MVR 1.6](https://gdtf-share.com/help/developers/mvr_1_6/file-format-definition/index.html)
  prévoient une clé `break` unique par appareil, à zéro par défaut, et
  une adresse absolue ou au format univers.adresse. La correspondance
  entre le départ GDTF `n` et la clé MVR `n − 1` est une
  [convention de Lanterne](gdtf-breaks.md). Tous les numéros sont exigés
  explicitement pour ces appareils. L'ordre des adresses MVR est libre.
- Dans cette extension, toutes les références ont des éléments `Break`
  explicites et en ordre croissant, avec `DMXBreak` et `DMXOffset`.
  Chaque module énumère exactement les départs utilisés par ses descendants.
  Tous les canaux d'un mode de ce type sont en `Overwrite`. Le mélange
  de canaux fixes et réaffectés reste refusé. Les [panneaux à une seule
  entrée par branche](gdtf-panneaux.md) et les barres à départs fixes
  gardent leurs règles.
- Seules les géométries statiques avec gradateur ou couleurs additives
  simples sur 8 ou 16 bits entrent dans ce cas. Pas de tête commune, de
  canal intermédiaire, de condition, d'axe mobile ou de relation implicite.
  Vérifie le résultat avec le plan du fabricant.
- De 2 à 32 départs consécutifs à partir de 1, au plus 16 niveaux de
  références, 512 blocs et 512 canaux après développement par mode.
  Les noms composés sont limités à 256 caractères. Chaque élément `Break`
  de chaque instance compte dans la limite de 131 072 visites. Le lecteur
  limite aussi l'ensemble des modes à 32 768 blocs et 65 536 plages.
  Aucun dépassement dans l'univers suivant.
- L'export générique regroupe l'appareil et conserve adresses, profils et
  poses. Il aplatit la hiérarchie de la barre. Garde le GDTF d'origine
  pour les ressources et le détail du montage, ainsi que le journal du
  spectacle pour les cues. Le catalogue local des modes bruts à plusieurs
  départs reste indisponible.

Le banc synthétique compare les adresses
du fichier source à celles de l'export avec un lecteur XML indépendant.
Il vérifie aussi les trames intégrales du moteur privé après déplacement,
annulation, rétablissement et rechargement. Après réimport MVR, il
reprogramme les mêmes valeurs sur les mêmes ID. Ces essais se déroulent
sans matériel et ne qualifient aucun lecteur tiers.

```sh
export TMPDIR="$PWD/.tmp"
python3 -B tests/gdtf_port_overwrite.py -v
```
