# Têtes répétées sur plusieurs départs DMX

Une rampe peut avoir un gradateur par tête, un réglage commun et des pixels sur plusieurs univers. Lanterne réserve un ID à chaque bloc commandé. Une tête et ses pixels partagent le même départ. Chaque tête lit ses propres fonctions, même si un autre exemplaire du même modèle reçoit des valeurs différentes.

**Pour lier les plages, le lecteur minimal est Lanterne avec catalogue local v3.** Vérifie la mention **catalogue local v3** dans le bilan d’import sur chaque poste, secours compris. Garde une copie du spectacle et de son catalogue avant l’association.

## Vérifier le patch et les fonctions

1. Ouvre **Importer un patch GDTF ou MVR**. Vérifie le nombre de têtes répétées, de pixels et d’ID. **M4** désigne ici le montage sans commun. En **M5**, le premier ID commande le commun.
2. Ouvre **Départs DMX…**. Avec un GDTF, saisis les bases de tous les départs. Le MVR les fournit. Compare les intervalles avec le plan du constructeur. Le premier ID peut commencer après la première adresse utilisée.
3. Coche la proposition de catalogue avant l’ajout ou choisis **Associer au patch existant…**. Relis les adresses et confirme **Lier…**. Un appareillage incomplet ou une base modifiée empêche l’association.
4. Dans **Plages GDTF**, sélectionne une tête et un canal dépendant. Compare **Localiser** et **Capture**. Le maître et le canal dépendent de la même trame locale. Changer d’ID peut changer l’univers observé. Deux captures successives ne garantissent pas le même instant.
5. Pour modifier deux canaux liés uniquement entre eux sur la même tête, [prépare une paire locale](gdtf-tetes-repetees.md#préparer-une-paire-locale). Pour trois canaux liés ou plus, [prépare l’ensemble](gdtf-ensemble.md#têtes-répétées-m2-m4-et-m5). Vérifie la mention **Têtes répétées M4** ou **Têtes répétées M5** avant de confirmer. Les autres commandes du programmeur restent disponibles. Déplace l’appareil entier si nécessaire. Un changement de base rend la fiche périmée. **Retirer…** sur un seul ID dissocie toute la fiche après confirmation et conserve le patch.

Deux têtes du même mode peuvent partager une commande sur des départs distincts. Le sélecteur compare les canaux de chaque tête en tenant compte de son nom et de son implantation sur le départ. Les décalages locaux, l’ordre des octets, les références de fonctions et toutes les plages doivent coïncider, y compris sur les autres attributs. Si les profils locaux diffèrent, essaie chaque tête séparément. Une référence vers le maître d’une autre tête est refusée dès la lecture.

## Exemple vérifié

Sans commun, le premier départ commence en 3.497 et le second en 9.499. Les décalages des deux références valent 3 et 1. L’ordre suit les départs croissants puis le parcours du fichier. Dans cet exemple, B précède A.

| ID | Sélection | Bloc | DIM | COLOR | GOBO |
|---:|---|---|---|---|---|
| 41 | `41.1` | Nord | 3.509 | 3.512 puis 510 | 3.511 |
| 42 | `41.2` | Nord / B1 | 3.507 puis 505 | — | — |
| 43 | `41.3` | Nord / A1 | 3.501 puis 499 | — | — |
| 44 | `41.4` | Sud | 9.509 | 9.512 puis 510 | 9.511 |
| 45 | `41.5` | Sud / B2 | 9.507 puis 505 | — | — |
| 46 | `41.6` | Sud / A2 | 9.501 puis 499 | — | — |

COLOR utilise ses octets locaux 14 puis 12. Au nord, le premier tombe en `497 + (3 − 1) + (14 − 1) = 512`. Les octets doubles sont indiqués dans l’ordre grossier puis fin. Pour GOBO à 128, la fonction passe de **Fixe** à **Mobile** lorsque COLOR passe de 32 767 à 32 768. Le changement ne concerne que la tête dont COLOR franchit ce seuil.

Dans la variante avec commun, le PAN commun prend l’ID 41 et les octets 3.498 puis 497. Les six ID du tableau avancent d’un rang. Les sélections `41.1` à `41.6` et les adresses des six blocs restent identiques.

## Ce que le lecteur accepte

Les [tables 48, 49, 58 et 60 de GDTF 1.2](https://gdtf-share.com/help/developers/gdtf_1_2/file-format-definition/index.html) décrivent les références, les départs, les canaux et les fonctions. Lanterne limite la composition des décalages imbriqués à la [convention des panneaux statiques](gdtf-panneaux.md). Un décalage de 1 est neutre.

- La racine `Geometry` contient des références de tête directes. Chaque référence déclare un seul `Break` explicite. Les départs forment la série 1 à N, de 2 à 32. Le commun éventuel occupe le premier octet du premier départ.
- La tête référencée est une `Geometry` de pose neutre. Elle commande ses propres canaux et présente soit des enfants `Beam` directement adressés, soit une couche de références vers des feuilles `Geometry` ou `Beam` de pose neutre. Chaque sous-référence doit conserver le numéro du départ de sa tête. Un modèle avec sous-références fixées à un départ ne peut donc pas être réemployé tel quel sur un autre.
- Les canaux des modèles référencés portent `Overwrite`. Chaque tête et chaque pixel doivent déjà piloter un gradateur ou une couleur additive. Aucun gradateur fictif, mouvement mécanique ou rapport de gradation entre les ID n’est déduit.
- Un maître local doit résider sur le même ID que le canal dépendant. Les [conditions](gdtf-conditions.md) doivent couvrir les valeurs sans trou ni chevauchement. Les [conditions sur un pixel](gdtf-pixels-conditionnels.md) doivent rester locales. Chaque tête et chaque pixel peuvent avoir leur propre chaîne de maîtres. Le lecteur refuse les cascades sur le commun placé au-dessus des têtes, les relations et les macros.
- Les poses restent statiques. Un chemin ambigu, une matrice singulière, un intervalle en collision ou hors univers bloque le mode. Après développement, le mode admet 512 blocs et 512 canaux physiques au maximum. La lecture limite les types à 65 536 plages au total.

## Sauvegarde et échange

Le journal garde les placements M4 ou M5 et les valeurs des cues. Le fichier séparé `lanterne-catalogue-gdtf-v1.json` contient les plages. En version 3, la fiche enregistre le départ, le chemin du bloc, les décalages effectifs et les noms des maîtres de chaque instance. Une relecture vérifie à nouveau ces correspondances. Les lecteurs plus anciens refusent le catalogue entier. Le retrait de la dernière fiche v3 rétablit la v2 ou la v1, sauf s’il reste des [fiches v4](gdtf-pixels-conditionnels.md).

L’export MVR générique conserve les profils, l’ordre des octets, les poses, les ID et les départs. Il aplatit la hiérarchie et laisse les conditions au catalogue. Conserve l’original pour retrouver les fonctions. Les [têtes sur un seul départ](gdtf-tetes-repetees.md) et la [tête commune conditionnelle seule](gdtf-commun-departs.md) gardent leurs règles.

Le banc synthétique utilise le moteur privé sur tubes. Il compare les 512 octets des deux univers au même instant, après sauvegarde et rechargement, puis sur le MVR réimporté et reprogrammé. Il couvre aussi l’interface masquée, le catalogue et les refus. Il ne qualifie aucun appareil ni logiciel tiers.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo build --release --offline --locked -j 2
python3 -B tests/gdtf_break_heads.py -v
```
