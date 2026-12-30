# Échanger les personnalités et le placement des projecteurs

L’import transforme le plan de canaux d’un mode GDTF en [personnalité Lanterne](personnalites.md). Une scène MVR donne aussi les adresses, les noms et les repères spatiaux. Le code de lecture et d’écriture utilise la bibliothèque standard Python. Les essais portent sur des archives originales créées pour le banc.

## Import du patch

Dans **Projecteurs → Importer un patch GDTF ou MVR…**, sélectionner une ligne puis **Voir les plages DMX…** pour vérifier les bornes, les fonctions et les positions de roue. Ce [rapport de correspondances](gdtf-plages.md) reste consultatif. Le bouton **Ajouter le patch** utilise les données de l’aperçu sans rouvrir l’archive.

`inspect_file(path)` affiche chaque mode ou appareil, avec sa cause de refus éventuelle. `patch_commands(path, first_id, universe, address, mode="")` renvoie les commandes à inclure dans une seule édition `PATCHSET`. Avec un GDTF multimode, préciser le nom exact du mode, casse comprise. Avec un MVR, les modes et adresses viennent de la scène. Une seule erreur invalide tout le lot. Seul le moteur peut vérifier les conflits avec le spectacle déjà chargé.

Le premier offset est le poids fort. Le second, facultatif, est le poids faible. Ainsi un Pan d’offsets GDTF `3,2` et un gradateur à l’offset 1 donnent `DIM=1,PAN=3+2`. Un mode `PAN=6+2` réserve les six premières adresses, y compris les trous. Le canal 512 reste utilisable si l’empreinte tient dans l’univers. Dans un bloc physique, un même offset ou attribut ne peut pas être affecté deux fois. [GDTF 1.2, tables 58 à 60](https://gdtf-share.com/help/developers/gdtf_1_2/file-format-definition/index.html).

Si tous les attributs et tous leurs offsets coïncident avec une personnalité intégrée, l’import conserve son raccourci, indépendamment de l’ordre des éléments XML. Par exemple, `RGB` comporte un gradateur physique en premier. Avec trois composantes additives seules, le profil `PIXEL` reçoit son gradateur virtuel du moteur. Les autres modes ont un jeton explicite. Les attributs y sont triés selon le plus petit offset qu’ils utilisent, sans changer l’ordre des deux octets de valeur.

### Correspondances

Le tableau donne les correspondances de gauche à droite, d’après les [attributs GDTF, annexe A](https://gdtf-share.com/help/developers/gdtf_1_2/annex/index.html). Les indices font partie du nom.

| Attributs GDTF | Attributs Lanterne |
|---|---|
| Dimmer, Pan, Tilt | DIM, PAN, TILT |
| ColorAdd_R, ColorAdd_G, ColorAdd_B, ColorAdd_W | R, G, B, W |
| ColorAdd_RY, ColorAdd_GY, ColorAdd_UV | A, LIME, UV |
| ColorSub_C, ColorSub_M, ColorSub_Y | C, M, Y |
| CTO, CTB, Zoom, Focus1, Iris, Frost1 | CTO, CTB, ZOOM, FOCUS, IRIS, FROST |
| Gobo1, Gobo2, Gobo1PosRotate, Gobo2PosRotate | GOBO, GOBO2, GOBOROT, GOBOROT2 |
| Color1, Color2, Prism1, Prism1PosRotate | COLOR, COLOR2, PRISM, PRISMROT |
| Shutter1, Shutter1Strobe | SHUTTER, STROBE |
| GlobalMSpeed, Fans, Control1 | SPEED, FAN, CONTROL |

`StrobeFrequency` est aussi admis pour `STROBE`. L’export utilise `Shutter1Strobe`. Les attributs sans correspondance sont refusés dans les deux sens. Par exemple, `ColorAdd_C` et `ColorSub_C` ont des fonctions différentes. Seul le second correspond au filtre soustractif `C`.

### Conditions et limites de lecture

- GDTF 1.0 à 1.2 avec `description.xml`, break 1 ou [départs multiples en 1.2](gdtf-breaks.md), canaux à un ou deux octets et un seul canal logique. Une ou plusieurs fonctions peuvent couvrir le domaine DMX depuis zéro. Le nom de l’attribut doit être explicite et identique sur le canal logique et toutes ses fonctions. Le seul master explicite accepté en plus de `None` est `Grand` sur DIM.
- Les [plages et les roues simples](gdtf-plages.md) doivent avoir des bornes cohérentes et des liens résolus. Les [fonctions conditionnelles](gdtf-conditions.md) sont lisibles dans certains modes simples. Refus des changements d’attribut, conditions hors de ce sous-ensemble, relations, macros de mode, courbes DMX, transitions imposées, canaux virtuels GDTF et géométries référencées hors du [sous-ensemble multicellule](gdtf-cells.md). Le transfert couvre les valeurs DMX brutes. Les valeurs par défaut, unités physiques, calibrations, photométries, limites mécaniques et couleurs mesurées ne pilotent pas le moteur.
- MVR 1.4 à 1.6 avec `GeneralSceneDescription.xml` et GDTF intégrés à la racine. Le premier break porte l’indice 0. MVR 1.6 accepte aussi une série complète et explicite de 0 à N − 1 pour les modes à plusieurs départs. L’adresse absolue `513` et la notation `2.1` désignent le même canal. Les inversions de Pan ou Tilt, symboles instanciés, multipatch, commandes locales, substitutions, alignements et placements liés à une géométrie sont refusés. [MVR 1.6, tables 25–26 et 50–51](https://gdtf-share.com/help/developers/mvr_1_6/file-format-definition/index.html).
- Le lecteur traite les archives ZIP classiques sans extraction, sans chargement de ressources externes et sans exécution de commandes. Les entrées lues doivent être stockées ou compressées par Deflate. Les limites sont de 64 Mio pour l’archive, 1 Mio pour l’index, 2 048 entrées, 16 Mio par GDTF intégré, 4 Mio par XML et 48 Mio cumulés en lecture. Chaque XML est limité à 50 000 nœuds et une profondeur de 64. Les DTD et déclarations d’entités sont refusées.
- Une scène contient de 1 à 1 024 lignes physiques de patch et utilise au plus 128 fichiers GDTF. Un type propose au plus 256 modes. Les versions anciennes sont acceptées pour la structure commune comprise par le lecteur.

## Métadonnées et repères

`mvr_fixtures(path, first_id=1)` accepte un chemin MVR ou directement les octets de l’archive. La fonction renvoie une liste de `Fixture` immuables dans l’ordre XML. Avec des octets, aucun accès au système de fichiers n’est nécessaire. Les ID Lanterne sont réaffectés consécutivement depuis `first_id` par défaut. `preserve_ids=True` conserve les ID numériques des appareils et réserve les ID suivants nécessaires aux cellules. Pour conserver les métadonnées, le pupitre transfère directement les lignes de `mvr_fixtures` ou `gdtf_fixtures` via SCENEPART. Le champ `command` d’un appareil ne transporte que son ID, son univers, son adresse et son profil. La consultation des métadonnées ne les inscrit pas dans le journal du moteur.

| Champ Python | Contenu |
|---|---|
| `ident`, `universe`, `address`, `profile` | Patch validé dans le domaine du moteur |
| `original_id`, `original_numeric_id`, `unit_number` | Identifiants et numéro d’unité MVR lus en texte |
| `name`, `uuid`, `mode`, `source` | Nom, UUID normalisé, nom exact du mode, fichier GDTF intégré |
| `layer`, `groups` | Calque et noms des groupes, du parent extérieur au plus proche |
| `parents` | Suite de `Container(kind, name, uuid, matrix_source)` depuis le calque, y compris les autres conteneurs reconnus |
| `matrix_source` | Matrice locale de l’appareil, origine en mm |
| `matrix_m`, `position_m` | Matrice monde, puis son dernier triplet qui donne la position en mètres |

La norme demande des UUID. Pour les scènes anciennes, l’absence d’identifiant est représentée par une chaîne vide. Les UUID fournis pour les appareils et leurs parents parcourus doivent respecter le format canonique, être non nuls et distincts. [Types de valeurs MVR](https://gdtf-share.com/help/developers/mvr_1_6/generic-value-types/index.html).

Chaque matrice contient quatre triplets `(u, v, w, origine)` dans un repère direct, Z vers le haut. Un point local `(x, y, z)` a pour coordonnées dans le parent `origine + x·u + y·v + z·w`. Le calcul applique cette règle à chaque niveau de la hiérarchie. La translation ne s’applique jamais aux vecteurs de base. Seule l’origine finale est divisée par 1 000 pour passer en mètres. Un calque accepte uniquement une élévation. Une matrice absente vaut l’identité. Les valeurs infinies et indéfinies sont refusées. [MVR 1.6, tables 17, 22, 26 et 35](https://gdtf-share.com/help/developers/mvr_1_6/file-format-definition/index.html).

## Export d’une nouvelle scène

`ui.exchange_out.mvr_bytes(fixtures)` construit en mémoire une archive MVR 1.6 indépendante. Exemple depuis la racine du projet avec un projecteur à 4 m de haut.

```python
from ui.exchange import Fixture, IDENTITY, mvr_fixtures
from ui.exchange_out import mvr_bytes

face = Fixture(31, 2, 504, "DIM=1,PAN=3+2", name="Face cour",
               layer="Pont", matrix_m=(*IDENTITY[:3], (2.0, 0.0, 4.0)))
archive = mvr_bytes([face])
copie, = mvr_fixtures(archive, first_id=31)
assert copie.command == face.command
assert copie.position_m == (2.0, 0.0, 4.0)
```

- L’export écrit l’ID courant de l’ancre dans `FixtureIDNumeric`. Il conserve le libellé `FixtureID` si le numéro source concorde et le numéro d’unité entier `UnitNumber` même après renumérotation. Voir les [règles de repli](mvr-type-generique.md#retrouver-le-libellé-et-le-numéro-dunité). Il conserve les UUID présents et en génère pour les objets sans identifiant. Il regroupe les appareils par calque et conteneur dans l’ordre de première apparition. Pour une liste initiale qui alterne entre calques, retrouver les correspondances par UUID ou numéro source.
- La matrice locale initiale est conservée quand la pose reste inchangée. Si `matrix_m` a été modifiée, la pose est recalculée dans le repère parent. Les repères non inversibles empêchent ce déplacement. Les conteneurs Truss, SceneObject, Support, VideoScreen et Projector sont réécrits sous forme de groupes de placement, sans leur géométrie. Les groupes peuvent atteindre 28 niveaux.
- Chaque couple profil et nom de mode produit un type GDTF 1.2 générique Lanterne avec un cylindre indicatif et son plan de canaux. L’export conserve un nom de mode fourni s’il respecte les caractères GDTF, sinon il refuse l’export. Sans nom, il prend le raccourci intégré ou `Lanterne DMX`. L’export ne relit jamais le fichier indiqué par `source`. Il ne reprend aucun modèle tiers, texture, média, commande, paramètre constructeur ou élément de décor. Le résultat est une nouvelle scène de patch et de placement. Conserver l’archive d’origine pour les autres données.
- Les adresses sont écrites en entiers absolus pour être compatibles avec le schéma MVR publié. Le lecteur accepte également la notation à point prévue par le texte de la spécification.
- Les nouveaux types génériques conservent les offsets et la résolution des canaux. Les fonctions multiples, plages, roues et libellés du fichier source ne figurent ni dans le spectacle ni dans l’export.

## Vérification

`python3 -B tests/exchange.py -v` couvre les profils intégrés, les 32 attributs mappés, les offsets inversés ou espacés, les refus, les collisions dans les trous, les UUID, les rotations et échelles imbriquées, les déplacements, le contenu des archives et un aller-retour de 1 024 projecteurs. Les données sont synthétiques.

`python3 -B tests/gdtf_ranges.py -v` vérifie aussi les plages, les roues, les valeurs limites dans le moteur après relecture du spectacle et l’aperçu Tk masqué.

Un contrôle indépendant avec `xmllint --nonet` a validé le XML MVR d’une scène et les onze XML GDTF générés pour les dix modes intégrés et un mode personnalisé à l’aide des [schémas publiés par mvrdevelopment](https://github.com/mvrdevelopment/tools). Ce contrôle ponctuel et les essais en boucle locale ne qualifient ni les fichiers de tous les constructeurs, ni l’import dans un logiciel tiers.
