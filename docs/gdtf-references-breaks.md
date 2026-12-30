# Un pixel indépendant par départ DMX

Un appareil peut réutiliser la même géométrie de pixel sur deux départs distincts. Lanterne accepte le cas où chaque départ représente **une seule référence** et reçoit un ID. Le fichier MVR conserve un appareil, son UUID et ses groupes de montage. La sélection et les valeurs DMX de chaque ID restent indépendantes.

Pour les [conditions locales par pixel sans tête](gdtf-pixels-conditionnels.md), le catalogue v4 conserve le modèle source et vérifie le décalage de chaque référence sur le profil complet du départ.

## Lire le plan

Le canal GDTF avec `DMXBreak="Overwrite"` prend son numéro de départ dans la référence de géométrie. Son enfant `Break` indique ce numéro et le décalage. La valeur 1 du décalage laisse le canal à sa place. La notation `1.3` représente l'adresse absolue 3 dans le premier univers. Voir [GDTF 1.2, DMXAddress, référence de géométrie, table 49 et DMXChannel](https://gdtf-share.com/help/developers/gdtf_1_2/file-format-definition/index.html).

Pour chaque octet, Lanterne calcule l’offset effectif `k + DMXOffset − 1` à partir de l’offset local `k`. L’adresse physique vaut `départ + offset effectif − 1`. Le numéro du break n’entre jamais dans cette addition. Les deux octets d’un canal 16 bits gardent leur ordre de poids, même quand le poids faible précède physiquement le poids fort.

L’attribut de break MVR est unique par appareil, avec zéro par défaut. Voir [MVR 1.6, Addresses et Address](https://gdtf-share.com/help/developers/mvr_1_6/file-format-definition/index.html). Lanterne exige ici les numéros explicites et adopte la [convention de rapprochement des départs](gdtf-breaks.md) où GDTF 1 correspond à MVR 0, GDTF 2 à MVR 1 et ainsi de suite. L’ordre XML est sans incidence.

Exemple pour une source `Dimmer` à offsets locaux `3,1` et deux pixels de couleur.

| Pixel | GDTF | MVR | ID | Départ | DMXOffset | Dimmer fort puis faible |
|---|---:|---:|---:|---|---|---|
| Ouest | 1 | 0 | 41 | 3.504 | 1.3 | 508 puis 506 |
| Est | 2 | 1 | 42 | 9.100 | 1 | 102 puis 100 |

Dans **Départs DMX…**, vérifier les ID et les empreintes avant l’ajout. Pour un GDTF seul, indiquer chaque adresse. Dans **Voir les plages DMX…**, les offsets sont déjà décalés et chaque pixel porte son numéro effectif. Le départ reste la base de réservation, même lorsque plusieurs adresses précèdent le premier canal actif. Le réexport générique écrit les canaux résolus et les poses locales cumulées comme [breaks directs](gdtf-breaks.md). Les références XML, leur arbre et les fonctions constructeur nécessitent le fichier original.

## Limites vérifiées

Pour les [panneaux à modules imbriqués](gdtf-panneaux.md), un chemin de références peut aussi représenter un pixel sous des conditions supplémentaires. Les règles suivantes décrivent le cas direct.

- GDTF 1.2, MVR 1.6 le cas échéant, 2 à 32 références directes depuis le corps, chacune avec un unique Break, DMXBreak et DMXOffset explicites. Série de 1 à N, offset de 1 à 512 ou équivalent dans le premier univers. Pas de report d’adresse sur l’univers suivant.
- Tous les canaux sont en Overwrite. Chaque cible est une racine distincte du corps avec pose racine neutre, réutilisable entre départs. Chaque instance doit avoir des canaux, dont un gradateur ou une couleur additive. Une seule pose de canaux par cible, aucun attribut répété dans un même départ, au plus 512 canaux après expansion. Chaque instance compte dans le plafond global de 65 536 plages, même si les données sources sont partagées.
- Les mélanges de canaux directs et référencés, les références étrangères, les numéros ambigus et les collisions sont refusés. Les [matrices à un seul départ](gdtf-cells.md) gardent leur traitement M2, y compris l’imbrication.
- Ce mode utilise M3. Les groupes MVR appartiennent au corps. Aucun couplage automatique de gradateur ou groupe de sélection n’est déduit. Le réadressage doit garder tous les ID ensemble dans la même opération.

Pour plusieurs pixels sur un même départ et au moins un autre départ, consulter [les matrices M4](gdtf-pixels-multibreak.md).
