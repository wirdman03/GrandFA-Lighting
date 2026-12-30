# Matrices de pixels GDTF dans un spectacle Lanterne

L’import conserve le plan DMX d’un appareil composé de cellules, leur ordre dans le fichier et leurs poses statiques. Chaque intervalle physique reçoit un ID sélectionnable. À l’export MVR, ces intervalles forment de nouveau **un seul appareil** accompagné d’une personnalité GDTF générique Lanterne. Aucun modèle de constructeur n’est recopié.

## Utiliser le pupitre

Ouvrir l’import de patch dans le menu Projecteurs. Pour un GDTF, choisir le mode exact et saisir le premier ID, l’univers et l’adresse de départ de l’appareil. L’aperçu indique le nombre de cellules, la présence d’une section commune, le nombre total d’ID nécessaires et le dernier décalage par rapport au départ.

Pour une scène MVR, les adresses proviennent du fichier. Par défaut, les ID se suivent à partir du **Premier ID**, dans l’ordre des appareils du document. L’appareil suivant commence après la dernière cellule du précédent. L’option **Conserver les ID numériques du MVR** prend `FixtureIDNumeric` pour chaque appareil. À défaut, elle accepte un `FixtureID` numérique si le premier champ est vide ou vaut zéro. Un numéro absent, ambigu ou déjà occupé fait refuser le lot. Décocher l’option pour attribuer une plage neuve. Le moteur vérifie ensuite que les ID et les adresses sont libres dans le spectacle. L’ajout constitue une seule édition annulable.

### Exemple d’adressage

Un appareil commence à 494 dans l’univers 2. Les trois références de pixels sont déclarées dans l’ordre Droite, Gauche, Point. La section commune se trouve physiquement en fin de matrice. Le premier ID demandé est 101.

| ID | Partie | Offset sur l’appareil | Adresse de patch | Profil local |
|---|---|---:|---|---|
| 101 | Commun | 16 | 2.509 | `DIM=1,PAN=4+3` |
| 102 | Droite | 8 | 2.501 | `R=3+1,G=2,B=4,W=5` |
| 103 | Gauche | 1 | 2.494 | `R=3+1,G=2,B=4,W=5` |
| 104 | Point | 14 | 2.507 | `DIM16` |

Le Pan utilise 512 pour le poids fort et 511 pour le poids faible. Le trou interne à 510 reste réservé. Une adresse entre deux intervalles, par exemple 499, est libre. Un second appareil du MVR portant le numéro 102 entrerait en conflit avec Droite si les ID d’origine étaient conservés.

En présence de commandes communes, le premier ID contrôle cette section. Pour un ruban sans commande commune, le premier ID contrôle le premier bloc physique dans l’ordre d’import. Aucun canal supplémentaire n’est réservé pour un parent fictif. L’import ne crée pas de lien logique `CELL` qui multiplierait une nouvelle fois l’intensité si le gradateur physique de l’appareil agit déjà sur toutes les cellules. Les profils additifs sans gradateur physique bénéficient du gradateur virtuel habituel. Voir [la hiérarchie logique](fixtures.md) et [les personnalités](personnalites.md).

Pour changer d’adresse, déplacer ensemble toutes les lignes de la matrice, dans un seul univers, en conservant les écarts. Déplacer une cellule dans la vue 3D modifie sa pose et laisse son adresse intacte. Les poses hors du volume illustré par la vue restent disponibles à l’export.

## Ce qui est traduit

- Le nom de la géométrie du mode désigne une racine. Une `GeometryReference` désigne une autre racine. Une référence instancie une cellule ou un sous-ensemble à la position indiquée. Des géométries statiques intermédiaires peuvent porter la référence ou les canaux. Les noms sont explicites et uniques. La racine réutilisée doit avoir une pose neutre. Ses canaux doivent correspondre à une pose unique. Voir les [tables 34, 35, 48 et 49 de GDTF 1.2](https://gdtf-share.com/help/developers/gdtf_1_2/file-format-definition/index.html).
- Un seul `Break` par référence avec `DMXBreak=1` et `DMXOffset` de 1 à 512. Les deux valeurs valent 1 par défaut. La notation `1.8` est également acceptée pour 8. Les canaux d’une même géométrie réutilisée ont tous le break 1 ou tous la valeur `Overwrite`. Dans les deux cas, le décalage d’instance s’ajoute aux offsets locaux en base 1. Les canaux communs utilisent exclusivement le break 1. Voir les [tables 48, 49 et 56 à 60](https://gdtf-share.com/help/developers/gdtf_1_2/file-format-definition/index.html).
- Un canal utilise un ou deux octets. L’offset du premier octet désigne le poids fort, même s’il est supérieur au second. Avec une seule référence, l’adresse de chaque octet vaut `départ + DMXOffset + offset_local − 2`. Les canaux communs sont ramenés à un profil commençant au premier octet utilisé. L’export restitue leurs offsets globaux.
- Un mode qui répète ses canaux directement sur plusieurs géométries `Beam` distinctes peut aussi être décomposé. Chaque source doit avoir une intensité ou une couleur additive. Au moins deux sources doivent avoir un de ces attributs en commun. L’ordre est celui des géométries, indépendamment de l’ordre des canaux. Les anciens modes simples déjà compatibles gardent leur interprétation.
- Les poses GDTF sont lues en quatre lignes de quatre nombres, avec la translation dans la dernière colonne. Lanterne utilise les trois vecteurs de base et l’origine en mètres. Chaque transformation est composée depuis la racine. La translation du MVR est convertie de millimètres en mètres avant d’appliquer les poses de cellules. Les valeurs de matrice sont des doubles finis. Voir les [types GDTF Matrix et DMXAddress](https://gdtf-share.com/help/developers/gdtf_1_2/file-format-definition/index.html) et [les repères et adresses MVR](https://gdtf-share.com/help/developers/mvr_1_6/file-format-definition/index.html).

Les références cycliques, les références vers un enfant, les géométries ambiguës, les intervalles entremêlés, les breaks multiples et le franchissement de l’univers sont refusés en M2. Les appareils à plusieurs départs relèvent de [M3 pour un pixel par départ](gdtf-references-breaks.md) ou de [M4 pour plusieurs pixels sur un même départ](gdtf-pixels-multibreak.md). Les restrictions des [profils simples](echange-profils.md) restent valables sur les fonctions DMX. Les relations explicites entre canaux, les canaux sans offset, les macros et les changements d’attribut restent hors du périmètre. Les conditions de mode sont disponibles sur les [canaux communs](gdtf-commun-conditionnel.md), les [têtes répétées](gdtf-tetes-repetees.md) et [chaque pixel](gdtf-pixels-conditionnels.md) des montages reconnus. Les [plages de même attribut](gdtf-plages.md) sont consultables par canal source. Le lecteur ne déduit aucun rôle du nom commercial d’un appareil.

## Panneaux, barres et points imbriqués

Un module réutilisable peut contenir des références à d’autres racines. Chaque instance hérite du repère du parent. Lanterne compose les translations et rotations des géométries statiques, de chaque référence puis de la géométrie porteuse des canaux. Une fois le montage local calculé en mètres, la pose de l’appareil MVR transforme l’ensemble dans le repère de la scène. Voir les [repères des parents et enfants du GDTF Builder](https://gdtf-share.com/help/users/gdtf_builder/geometry/top_level_child_geometries/index.html).

Pour des modules sur plusieurs départs, consulter le [guide des panneaux](gdtf-panneaux.md).

Sur un break unique, Lanterne applique la règle de la [table 49 de GDTF 1.2](https://gdtf-share.com/help/developers/gdtf_1_2/file-format-definition/index.html) à chaque instance. Un `DMXOffset` de 1 laisse l’adresse inchangée. Pour un octet de numéro local `k`, l’adresse physique vaut `départ + (k − 1) + somme(DMXOffset − 1)`. Cette composition est le choix d’interprétation de Lanterne pour les montages imbriqués à un seul break. Le guide ne spécifie pas tous les cas d’imbrication.

Dans le montage de test, l’appareil commence à 469, le panneau Est à l’offset 21, sa barre à 3 et le pixel G à 8. Le bloc Est / Barre / G commence donc à `469 + 20 + 2 + 7 = 498`. Les deux octets de son rouge, en ordre `3,1`, se trouvent à 500 puis 498.

| ID | Bloc | Première adresse | Profil |
|---|---|---:|---|
| 65528 | Commun | 507 | `DIM` |
| 65529 | Est | 503 | `PAN=2+1` |
| 65530 | Est / Barre / G | 498 | `R=3+1,G=2,B=5` |
| 65531 | Est / Barre / D | 491 | `DIM16` |
| 65532 | Ouest | 483 | `PAN=2+1` |
| 65533 | Ouest / Barre / G | 478 | `R=3+1,G=2,B=5` |
| 65534 | Ouest / Barre / D | 471 | `DIM16` |
| 65535 | Libre | 508 | `R=3+1,G=2,B=5` |

Le commun de l’appareil reçoit l’index 0 s’il existe. Pour chaque référence dans l’ordre du XML, les canaux propres du module reçoivent un ID avant ses descendants. Le panneau Est place son Pan aux offsets locaux 16 et 15. Son profil commence donc à 15 pour laisser les premières adresses aux pixels. Les trous entre deux octets de cette section restent réservés. Un module sans canal propre, comme Barre, ne consomme aucun ID. Une cellule terminale garde ses offsets locaux, y compris les trous initiaux. Une branche entière sans canal est refusée.

Les noms de références du chemin sont joints par ` / `. Le séparateur fait partie du nom exporté. Une référence simple s’appelant déjà `Est / Barre / G` et une autre cellule aboutissant à ce même nom provoquent un refus. Les noms composés ont une limite de 256 caractères sans troncature. Les noms UTF-8 du mode et des références restent intacts. L’[annexe C](https://gdtf-share.com/help/developers/gdtf_1_2/annex/index.html) accepte les caractères au-delà de l’ASCII. Le [schéma XSD publié](https://github.com/mvrdevelopment/tools/blob/main/gdtf.xsd) restreint davantage le type `Name`. Un lecteur fondé sur ce schéma peut refuser les noms accentués. Utiliser des noms ASCII côté source si cette compatibilité est requise.

**La hiérarchie GDTF est aplatie à l’export.** Les blocs obtenus deviennent des références directes sous le corps, chacune avec sa pose et son décalage cumulés. L’export omet les géométries intermédiaires sans canal propre. Le canal physique d’un panneau reste accessible individuellement. L’import ne crée aucun groupe de sélection ni lien de gradateur supplémentaire entre un panneau et ses pixels. La hiérarchie de placement MVR reste distincte de ce montage interne.

## API et format du spectacle

`ui.exchange.gdtf_fixtures(path, first_id=1, universe=1, address=1, mode="")` et `ui.exchange.mvr_fixtures(path, first_id=1, *, preserve_ids=False)` acceptent un chemin ou des octets ZIP. Les deux renvoient des `Fixture` dans l’ordre d’import. Lorsqu’on conserve les numéros source, laisser `first_id` à 1. `patch_commands` ne restitue que les lignes physiques de patch. Pour conserver le regroupement et la pose, transmettre les objets complets à l’import de scène.

Chaque `Fixture` simple conserve `cell=None` et le format M1. Pour une matrice, `cell` contient un objet immuable `Cell(anchor, index, count, offset, name, matrix_m)`.

| Champ | Sens |
|---|---|
| `anchor` | Premier ID attribué à cet appareil |
| `index` | 0 pour le commun, de 1 à `count` pour les blocs individuels |
| `count` | Nombre de blocs, contrôles de modules inclus, hors commun |
| `offset` | Départ du bloc sur l’appareil en base 1 |
| `name` | Nom de référence simple ou composé, vide pour le commun |
| `matrix_m` | Pose locale de cellule en mètres, identité pour le commun |

Le champ initial des métadonnées devient `M2,anchor,index,count,offset,nom_hex,matrice_hex`. Le nom est encodé en UTF-8 puis en hexadécimal, la matrice en douze doubles big-endian puis en hexadécimal. Un tiret remplace un nom vide ou l’identité. Le reste du format de placement est inchangé. Seule l’ancre porte l’identité de l’appareil MVR, ses parents et la matrice source du corps. Chaque ligne a sa propre pose monde dans `Fixture.matrix_m`. Le moteur valide la cohérence du groupe entier à l’ajout et au réadressage.

`ui.exchange_out.gdtf_bytes(fixtures)` produit le type d’un seul appareil complet. `mvr_bytes(fixtures)` accepte toute la scène, avec ou sans cellules. Les références utilisent `Overwrite` et un break 1 explicite. Les canaux communs reprennent leurs offsets d’origine. Les nouveaux types utilisent un volume et des pixels génériques. Le nom exact du mode et les noms de références compatibles avec [l’annexe C de GDTF](https://gdtf-share.com/help/developers/gdtf_1_2/annex/index.html) sont conservés. L’export MVR reprend le numéro actuel de l’ancre, son UUID s’il existe et le placement de l’appareil. Une cellule déplacée est exprimée dans le repère du corps. Si le repère ne permet pas le calcul inverse, le déplacement est refusé à l’export.

L’aller-retour porte sur le plan physique, les valeurs d’adressage, l’ordre et les poses. L’export conserve aussi [le libellé et le numéro d’unité](mvr-type-generique.md#retrouver-le-libellé-et-le-numéro-dunité) de l’ancre si les valeurs restent cohérentes. Le découpage XML, les identifiants techniques des modèles, les ressources, les courbes et la photométrie d’origine ne sont pas reproduits. Le positionnement optique animé des axes n’est pas simulé. Garder l’archive source.

## Limites et vérifications

Les [limites de lecture des archives](formats.md) s’appliquent aussi aux matrices. Le plafond de 1 024 appareils compte toutes les lignes physiques après expansion. Chaque branche accepte 16 références successives. Le lecteur dénombre les blocs et les instances avant de calculer leurs poses. Il réutilise le décompte d’un sous-ensemble déjà examiné en tenant compte de la profondeur du nouveau chemin. Il refuse un mode de plus de 512 blocs, section commune incluse. Sur l’ensemble des types GDTF consultés, il autorise 32 768 blocs et 131 072 passages par une référence, y compris les modules sans canal propre. Les modes non sélectionnés et les expansions refusées après réservation consomment aussi ces budgets. La lecture décompte les références dès leur parcours, y compris quand le dernier enfant de la branche est invalide. Une position GDTF tient dans 4 096 caractères. Les chemins ambigus, absolus ou remontants et les liens symboliques ZIP sont refusés, y compris pour les ressources laissées de côté.

```sh
export TMPDIR="$PWD/.tmp"
python3 -B tests/exchange.py -v
python3 -B tests/gdtf_cells.py -v
cargo build --offline --locked --release
python3 -B tests/gdtf_nested.py -v
```

Les tests synthétiques couvrent entre autres les modes mixtes, l’ordre inverse, les octets espacés, les conflits dans les trous, les erreurs de structure, les modes à sources `Beam`, la réaffectation des ID, 30 matrices pseudo-aléatoires reproductibles et les limites de 512 cellules et 1 024 lignes. Un contrôle indépendant avec `xmllint --nonet` a validé les deux descriptions XML d’un appareil mixte avec les [schémas GDTF et MVR publiés](https://github.com/mvrdevelopment/tools). Un passage supplémentaire dans le moteur optimisé a vérifié deux matrices de 512 cellules à adresses inversées, l’import, l’annulation, le rétablissement, la sauvegarde, le rechargement et la réimportation MVR. Ces contrôles ne qualifient pas les logiciels ni les appareils d’autres fabricants.

Les essais des références imbriquées ajoutent 30 montages de profondeurs inégales, des rotations autour des trois axes, des adresses locales non contiguës et des contrôles de limites. Un cas compact de 128 références décrit `8¹⁶` cellules et déclenche le refus avant création des instances. Le cas complet à trois niveaux compare les 512 octets prévus de l’univers 32 768 avec l’aperçu et la trame reçue par le témoin interne du moteur optimisé, sur la source puis après réexport MVR. Il inclut l’annulation, le rétablissement et une sauvegarde suivie d’un rechargement. Aucun appareil réel n’intervient. Un contrôle ponctuel avec les mêmes schémas a validé le XML de l’exemple source `complete_source()` et trois couples d’exports GDTF et MVR en ASCII, dont un appareil de 512 pixels. Les variantes avec noms accentués restent couvertes en aller-retour Lanterne.
