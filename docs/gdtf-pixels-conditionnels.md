# Lire et programmer une paire de canaux du même pixel GDTF

Deux pixels identiques peuvent afficher des fonctions différentes. Lorsque le canal maître et son dépendant appartiennent au même pixel, Lanterne lit les deux codes sur **le même ID et la même trame**. Une tête ou un pixel voisin peut employer les mêmes noms de canaux sans commander cette lecture.

## Vérifier au pupitre

1. Dans **Importer un patch GDTF ou MVR**, choisis le mode et vérifie les départs, le nombre de pixels et les ID. Dans **Voir les plages DMX**, choisis le canal dépendant. Pour tester une branche, saisis par exemple `32768:128` dans **Valeur DMX** et utilise **Localiser**. Le premier nombre est le code du maître.
2. Associe les plages au patch et confirme l’association pour conserver les fonctions dans le catalogue local.
3. Dans **Plages GDTF**, sélectionne le pixel puis l’attribut dépendant. Vérifie l’univers, les adresses et la valeur du maître sur la capture locale. Change d’ID pour comparer les branches. La capture décrit la sortie du moteur. Elle ne mesure pas le signal sur un câble.

La recherche de branche et la capture restent sans effet sur les niveaux. Un autre canal indépendant conserve ses réglages habituels.

## Préparer la paire sur les pixels

1. Sélectionne dans le programmeur les ID des pixels à modifier. Dans **Plages GDTF**, clique sur **Relire le patch** et choisis un de ces ID. La ligne consultée détermine la capture. La sélection du programmeur détermine les pixels modifiés.
2. Choisis le canal dépendant, par exemple **G**. Saisis son code dans **DMX** et celui du maître **R** dans le champ du bas. Les deux champs sont vides à la première saisie. Vérifie la branche avec **Localiser**.
3. Clique sur **Préparer la paire…**. Vérifie **Direct** ou **Aveugle**, la mention **Pixels M2**, **M3**, **M4** ou **M5**, les ID et les deux codes. **Annuler** permet de revenir à la saisie. **Confirmer** dans les 15 secondes applique les deux valeurs absolues à chaque pixel sélectionné en une opération, annulable en une fois.
4. Attends **Deux valeurs saisies** après la relecture. En cas de réponse absente ou tardive, relis le patch et les niveaux avant de décider si tu dois recommencer. Il n’y a aucun renvoi automatique. En aveugle, la capture affiche toujours le direct.

La paire exige un maître indépendant qui commande un seul canal sur le même pixel. Le dépendant ne doit rien commander à son tour. Le sélecteur refuse les saisies isolées de ces deux canaux. Si le maître commande plusieurs canaux ou si le dépendant en commande un autre, ouvre [Canaux liés…](gdtf-ensemble.md#pixels-m2-à-m5) pour saisir tout l’ensemble. Les voisins non sélectionnés, les têtes et le commun restent hors du geste.

Les ID doivent avoir le même mode complet et le même profil local, y compris l’ordre des octets, les autres attributs, les références et les plages. Les univers et les adresses peuvent différer. Lanterne vérifie le placement de chaque appareil entier. Un départ déplacé, même non sélectionné, impose de refaire son association. Après un changement de sélection ou de spectacle, relis le patch avant de préparer une nouvelle paire.

Les codes règlent le programmeur avant corrections et mélange. Sur un pixel purement additif, vérifie aussi son gradateur virtuel. Un fondu entre deux paires peut traverser d’autres branches. Les réglages ordinaires du programmeur restent disponibles.

## Exemple de seuil

Sur le profil fictif du banc, le maître rouge utilise les offsets `3,1`, dans l’ordre fort puis faible, et le vert dépendant occupe l’offset 2. Les noms de fonctions sont propres à cet exemple.

| Trois octets en hexadécimal, par adresse croissante | Maître reconstitué | Vert | Fonction |
| --- | ---: | ---: | --- |
| `FF 80 7F` | 32 767 | 128 | Fixe |
| `00 80 80` | 32 768 | 128 | Mobile |

La valeur 128 du vert seule ne permet pas de choisir la branche. En relisant le premier pixel après le second, on doit retrouver **Fixe**, même si les deux appartiennent à la même tête.

## Montages reconnus

| Montage statique GDTF 1.2 | Résolution | Catalogue |
| --- | --- | --- |
| M2, un départ | Un modèle de pixel, avec ou sans commun, en référence directe ou sous un niveau de [modules passifs](gdtf-modules-conditionnels.md). Les [têtes répétées](gdtf-tetes-repetees.md) peuvent aussi avoir leurs propres conditions. | v1 |
| [M5 avec commun](gdtf-commun-departs.md) | Références directes à un seul modèle de pixel sur plusieurs départs. L’aperçu donne les noms et offsets physiques de chaque copie. | v2 |
| [M4 ou M5 avec têtes répétées](gdtf-tetes-departs.md) | Chaque tête et ses pixels sont sur le même départ. Les pixels peuvent être des enfants `Beam` directs ou des références locales. Chaque maître reçoit le chemin de son instance, par exemple `Nord / B1_Color1`. | v3 |
| [M3](gdtf-references-breaks.md) ou [M4](gdtf-pixels-multibreak.md) sans tête | Un modèle de pixel conditionnel, en références directes sur 2 à 32 départs. M3 utilise un pixel par départ. En M4, au moins un départ en partage plusieurs. | v4 |

Les fiches compactes v1, v2 et v4 conservent le nom du modèle. Le bloc associé à l’ID détermine ses adresses physiques. Les attributs du commun, des éventuelles têtes et du modèle de pixel y restent distincts. En v3, deux blocs peuvent réutiliser un même couple d’attributs car le chemin, le départ et les offsets sont contrôlés par bloc. L’ordre du patch reste celui des références, regroupées par numéro de départ lorsque le montage en possède plusieurs.

## Conditions et limites

Les [tables 48, 49, 58 et 60 de GDTF 1.2](https://gdtf-share.com/help/developers/gdtf_1_2/file-format-definition/index.html) décrivent la référence de géométrie, le départ, le canal et le lien `ModeMaster`. Les restrictions suivantes définissent le sous-ensemble interprété par Lanterne.

- Un pixel porte un gradateur ou une couleur additive. Les canaux référencés utilisent `Overwrite`. Chaque maître appartient à la même géométrie que son dépendant. Le maître racine possède une seule fonction. Le lien peut viser son canal ou le chemin exact de cette fonction. Dans une [cascade](gdtf-conditions.md#lire-les-canaux-en-cascade), le lien vers un maître intermédiaire doit viser le canal entier. Si ce maître possède plusieurs fonctions, chacune doit déclarer sa valeur par défaut.
- Les [plages du maître](gdtf-conditions.md) couvrent dans l’ordre tous les codes sur 8 ou 16 bits, bornes incluses. La fonction initiale doit correspondre à la valeur par défaut du maître.
- Le lecteur refuse les liens vers le commun, une autre tête ou un autre pixel, les cycles et les noms ambigus. Les relations, les macros et les rattachements par proximité restent hors périmètre.
- Les limites de placement du montage restent applicables, dont les 512 adresses par univers. Pour les départs multiples, les copies physiques comptent dans le budget cumulé de 65 536 plages de l’archive. Le contrôle précède la copie des plages conditionnelles.
- Le spectacle conserve le patch et les valeurs des cues. Les exports génériques GDTF et MVR conservent les placements et les canaux physiques, sans embarquer les fonctions du catalogue. Garde le GDTF d’origine et le catalogue local pour les retrouver.

## Plusieurs départs sans tête ni commun

**Le lecteur minimal pour ces fiches est Lanterne avec catalogue local v4.** Vérifie les postes de secours avant de confirmer une association et garde une copie du catalogue précédent. Le spectacle conserve ses placements M3 ou M4 habituels.

1. Dans **Départs DMX…**, vérifie chaque adresse de base. Un GDTF seul demande une saisie par départ. Dans un MVR, les adresses viennent de la scène. Le numéro GDTF 1 correspond au numéro MVR 0 dans la [convention Lanterne](gdtf-breaks.md). Le numéro identifie un départ, sans entrer dans le calcul de l’adresse. La [table 50 de MVR 1.6](https://gdtf-share.com/help/developers/mvr_1_6/file-format-definition/index.html) définit la clé de chaque adresse.
2. Vérifie la mention **catalogue local v4**. Coche la proposition après ajout ou choisis **Associer au patch existant…**. Compare les ID et les adresses avant de confirmer. Seule cette dernière confirmation enregistre les plages.
3. Dans **Plages GDTF**, sélectionne le pixel. La ligne de détail distingue le départ et le rang global du pixel. En M4, le premier ID de chaque départ peut avoir une adresse différente de sa base. Un changement portant sur un seul pixel impose de relire tout l’appareil.

Pour un maître aux offsets locaux `3,1`, les deux premières lignes ci-dessous atteignent les mêmes octets. Le point de départ du profil est différent.

| Placement | Base | DMXOffset | Début du profil de l’ID | Offsets dans ce profil | Octets fort, faible |
| --- | --- | ---: | --- | --- | --- |
| M3, un pixel par départ | 3.506 | 4 | 3.506 | 6, 4 | 3.511, 3.509 |
| M4, plusieurs pixels sur ce départ | 3.500 | 10 | 3.509 | 3, 1 | 3.511, 3.509 |
| M4, autre pixel du même départ | 3.500 | 4 | 3.503 | 3, 1 | 3.505, 3.503 |

- **M3Pixels** conserve le début du bloc à 1. Le profil inclut déjà le décalage de la référence. Tous les offsets sources doivent subir la même translation positive ou nulle, y compris les octets fins. Les trous précédant le premier canal appartiennent au profil.
- **M4Pixels** conserve les offsets du modèle à l’identique et applique le décalage une seule fois au bloc. Les ID suivent le numéro de départ puis l’ordre XML des références sur ce départ. L’ordre des adresses physiques peut être différent.
- Le modèle GDTF 1.2 doit être statique, sans référence imbriquée, avec un seul ensemble de canaux `Overwrite` sur la même géométrie. Les noms de référence doivent être distincts. Chaque référence indique un départ et son décalage. Le lecteur vérifie les poses, les intervalles, les octets, les conditions et les origines. Au plus 512 canaux physiques après développement. D’autres modes restent importables sans association de plages.

## Compatibilité du catalogue

Le fichier `lanterne-catalogue-gdtf-v1.json` garde son nom. Le [catalogue](catalogue-gdtf.md) enregistre la version minimale nécessaire à toutes les fiches restantes. Une seule association M3Pixels ou M4Pixels exige la v4 pour l’ensemble. Retirer la dernière de ces associations rétablit la v3, v2 ou v1 selon les fiches conservées. Un retrait concerne l’appareil entier et laisse le patch en place. Le numéro de sauvegarde du catalogue continue d’augmenter.

Les représentations v1 à v3 restent identiques. Pour lire une fiche dont un pixel porte une condition, le poste doit aussi prendre en charge ce type de condition. Un lecteur antérieur peut refuser tout le catalogue en présence d’une cascade, même à version identique. Conserve une copie compatible avant de partager des fiches entre postes.

## Reproduire le contrôle

Avec le moteur privé dans `target/release` et un dossier temporaire local `.tmp`, exécute `python3 -B tests/gdtf_pixel_conditions.py -v` puis `python3 -B tests/gdtf_break_heads.py -v`. Pour les placements sans tête, complète avec `python3 -B tests/gdtf_pure_pixels.py -v`. Lance `python3 -B tests/gdtf_pair_pixels.py -v` pour les paires et `python3 -B tests/gdtf_linked_pixels.py -v` pour les ensembles. Ce parcours utilise aussi des profils où le poids fort du maître ou du dépendant est à l’adresse 512. Les archives sont synthétiques. Le banc compare les trames de deux univers après annulation, rétablissement, sauvegarde, reprise et réimport MVR. Il teste aussi la consultation en fenêtre masquée, les références croisées et la limite cumulée. Aucun projecteur ni logiciel tiers ne participe à ces essais.
