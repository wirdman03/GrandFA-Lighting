# Une tête commune et des pixels sur plusieurs départs

**Une seule tête occupe l’ID d’ancre.** Chaque pixel reçoit son propre ID, même si plusieurs pixels partagent le départ de la tête. Il n’existe qu’un exemplaire physique de chaque canal commun.

Garder une copie du journal **avant l’ajout**, en particulier si la sauvegarde automatique est active. Les deux postes, tous les moteurs et les lecteurs de secours doivent comprendre les placements M5 pour relire un spectacle qui en contient. Les anciens placements M1 à M4 gardent leur sens et ne nécessitent aucune conversion.

Pour les [têtes M5 conditionnelles](gdtf-commun-departs.md), le catalogue local reconnaît une paire de canaux communs sur le premier départ et un seul modèle de pixel en références directes. La consultation tient compte des adresses et des univers de chaque départ. L’export générique conserve le patch sans ces conditions.

## Préparer le patch

1. Vérifier la mention « tête + … pixels M5 » dans le bilan du mode. Pour un GDTF, entrer l’ID et le départ de la tête. Pour un MVR, choisir si le numéro d’ancre fourni doit être conservé. Prévoir les ID contigus qui suivent.
2. Ouvrir **Départs DMX…**. La première ligne désigne la tête commune. Vérifier ses octets, puis les offsets des pixels. Pour chaque départ suivant d’un GDTF, saisir une seule base et valider avec **Retenir les départs**. Le MVR fournit déjà ces adresses en lecture seule.
3. Contrôler les intervalles, puis utiliser **Ajouter le patch**. Une collision, un dépassement de l’adresse 512 ou un lot incomplet bloque l’ajout. La grille de cellules propose uniquement les pixels. Pour programmer le panoramique ou le gradateur commun, sélectionner l’ID de tête.

### Exemple du banc synthétique

| ID | Bloc | Break GDTF / MVR | Base | Offset | Intervalle | Adresses dans l’ordre fort puis fin |
|---:|---|---|---|---:|---|---|
| 41 | Tête Portique | 1 / 0 | 3.500 | 1 | 3.500–503 | PAN 503 puis 500, DIM 501 |
| 42 | Ouest | 1 / 0 | 3.500 | 7 | 3.506–512 | DIM 508 puis 506, R 507, G 509 puis 510, B 512 puis 511 |
| 43 | Est 2 | 2 / 1 | 9.498 | 9 | 9.506–512 | Même profil local qu’Ouest |
| 44 | Est 1 | 2 / 1 | 9.498 | 1 | 9.498–504 | DIM 500 puis 498, R 499, G 501 puis 502, B 504 puis 503 |

Le décalage 1 garde la base. Pour l’octet local k d’un pixel, l’adresse vaut `base + DMXOffset + k − 2`. Chaque trou interne au profil reste réservé, comme 3.502. Les espaces entre profils, ici 3.504–505 et 9.505, restent disponibles pour un autre appareil. Les enveloppes de deux départs d’un même appareil, de leur base à leur dernier octet, doivent être disjointes.

Avec PAN à 4660 et DIM à 32896, les quatre octets de tête valent `34 80 00 12` en hexadécimal. Les DIM des pixels restent indépendants. Un profil purement additif garde son gradateur virtuel habituel. Lanterne ne crée aucun lien CELL et ne simule aucune relation optique ou électronique entre le commun et les pixels.

Pour déplacer l’ensemble, sélectionner toutes les lignes dans le [plan de lots](patch-lots.md). Par exemple, `MOVESET 41:6:1 42:6:7 43:6:22 44:6:14` place les départs en 6.1 et 6.14. Le déplacement garde les profils et les décalages. L’ajout et le déplacement s’annulent séparément.

## Contrat de lecture

- Le mode GDTF 1.2 porte ses canaux directs sur **une seule Geometry nommée** contenant toutes les références. Sa pose locale composée doit être inversible. Son break vaut 1, explicitement ou par défaut. Au moins un octet de tête occupe l’offset 1. Les fonctions dépendantes, relations et macros restent hors périmètre.
- Hors des [panneaux à modules imbriqués](gdtf-panneaux.md), chaque pixel provient d’une référence directe à une racine de pose neutre avec un seul enfant Break renseignant DMXBreak et DMXOffset. Tous les canaux du modèle portent `Overwrite`, partagent une pose et incluent un gradateur ou une couleur additive. Les règles de décalage et de remplacement du break suivent [GDTF 1.2, tables 48, 49 et 58](https://gdtf-share.com/help/developers/gdtf_1_2/file-format-definition/index.html). Le sous-ensemble exclut les références imbriquées, les canaux directs répartis sur plusieurs géométries et les profils entrelacés.
- Les 2 à 32 breaks GDTF consécutifs commencent à 1 avec au moins un pixel sur chacun. Un départ réservé à la tête seule reste hors périmètre. La clé du départ doit être unique dans [MVR 1.6, Addresses et Address](https://gdtf-share.com/help/developers/mvr_1_6/file-format-definition/index.html). La [convention Lanterne](gdtf-breaks.md) exige les indices MVR explicites de 0 à N − 1.
- La tête prend le rang 1. Les pixels suivent par numéro de break puis par ordre XML, indépendamment du classement des adresses. Chaque ID vaut `ancre + rang − 1`. Seule l’ancre porte l’identité MVR et le mode. La scène décrit une pose statique par bloc. Une correction de calibration distingue le rôle de la tête de celui d’un pixel, même à profil identique.
- Le placement commence par `M5,ancre,rang,total_blocs,break,total_breaks,offset,nom_hex,matrice_hex` puis reprend la suite du [placement M4](gdtf-pixels-multibreak.md). Aucun mélange de versions sur un appareil. Les limites incluent la tête dans les 512 blocs et les 512 canaux physiques après expansion. Au plus 511 pixels, 1 024 ID par lot et 16 Mio par transfert. Pour les modes à plusieurs départs, voir les [montages associés au catalogue de plages](gdtf-pixels-conditionnels.md).

## Échange et vérification

L’export MVR produit une Fixture et une adresse par départ. Le GDTF généré regroupe les canaux directs sur la tête et exprime les poses des références dans son repère. La conversion d’une pose éditée peut échouer si le repère ne permet pas une restitution précise. Le GDTF seul conserve le mode, les poses relatives et les offsets. Il faut redonner les bases et l’ID.

Le panneau d’ajout rappelle la limite de compatibilité, même lorsque toutes les adresses viennent du MVR. Le modèle exporté est générique. Conserver la source constructeur pour les fonctions détaillées, médias et géométries articulées, ainsi que le journal pour les valeurs, les cues et les groupes de sélection. Le test réapplique les mêmes valeurs après réimport MVR. Il vérifie les 512 octets des univers 3 et 9 dans l’aperçu et dans les trames d’un même instant du simulateur privé, après sauvegarde et rechargement. Aucune qualification sur matériel ou lecteur tiers n’en découle.

Le contrôle complémentaire fait varier 128 scènes déterministes de deux à dix départs. Il change les repères de pose, l’ordre des références et des adresses, réordonne les ID avant export, puis contrôle la correspondance du groupe entier après relecture du MVR.

Depuis la racine de la copie d’essai, avec un répertoire temporaire local disponible, exécuter les vérifications suivantes.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo build --release --offline --locked -j2
cargo test --offline --locked -j2 --test head_pixels --test matrix_breaks
python3 tests/gdtf_head.py
python3 tests/gdtf_head_ui.py
```
