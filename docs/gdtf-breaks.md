# Un appareil GDTF, plusieurs départs DMX

Un mode GDTF 1.2 à **2 à 32 breaks directs** peut occuper plusieurs parties d’un univers ou plusieurs univers. Lanterne lui attribue un ID consécutif par départ. Le premier ID porte l’identité et le montage de l’appareil. À l’export MVR 1.6, l’ensemble redevient **une seule Fixture**, avec une adresse par départ et un type GDTF générique.

## Préparer le patch

Dans l’import de patch, sélectionner la ligne du mode puis ouvrir **Départs DMX…**. La table indique le rang GDTF, l’ID prévu, le départ, la dernière adresse incluse, la largeur, les trous réservés, le bloc et le profil. Sélectionner une ligne pour lire les offsets et les adresses physiques de chaque canal, poids fort avant poids faible. Le volet **Voir les plages DMX…** rappelle aussi le numéro de break du canal.

- **Scène MVR** — Les adresses viennent du fichier et sont en lecture seule. Choisir le premier ID du lot ou cocher **Conserver les ID numériques du MVR**. Chaque appareil occupe autant d’ID que de départs. Si un ID source tombe sur un de ces ID, corriger le fichier ou demander une nouvelle numérotation.
- **Fichier GDTF seul** — Renseigner le premier ID, l’univers et l’adresse du break 1 dans l’import. Dans **Départs DMX…**, choisir chaque autre ligne et renseigner son univers et son adresse. **Suivant** passe à la ligne suivante. **Retenir les départs** valide ce brouillon local. **Annuler** ou Échap garde le dernier plan retenu. Un changement de mode vide la proposition.

**Ajouter le patch** est la seule action qui transmet le lot. Lanterne vérifie les empreintes entre elles avant l’envoi. Le moteur vérifie aussi le spectacle au moment de l’ajout. Une adresse indisponible, une révision changée entre deux pages, un lot incomplet ou une autre erreur de validation entraînent le refus de l’ensemble. Une seule annulation retire tout l’ajout.

### Exemple à trois départs

L’appareil de démonstration porte le numéro 65 533. Les rangs MVR arrivent dans l’ordre 0, 2, 1. Le numéro de chaque break détermine son affectation.

| Break GDTF | Break MVR | ID | Départ | Profil | Adresses actives |
|---:|---:|---:|---|---|---|
| 1 | 0 | 65 533 | 1.510 | `DIM=3` | 512 |
| 2 | 1 | 65 534 | 7.509 | `PAN=4+2` | 512 puis 510 |
| 3 | 2 | 65 535 | 32768.508 | `R=1,G=3,B=5` | 508, 510, 512 |

Le premier départ réserve aussi 510 et 511. Dans l’univers 7, la valeur Pan `0x1234` produit les octets `00 34 00 12` de 509 à 512. Aucun octet ne se reporte sur l’univers suivant. Les trous avant le premier canal et entre deux canaux sont réservés jusqu’au plus grand offset. Les espaces entre les empreintes restent libres.

## Règles de traduction

Le break GDTF vaut 1 par défaut. Chaque canal utilise ses propres offsets relatifs en ordre de poids décroissant. L’association géométrie et attribut doit être unique. Le cas spécial `Overwrite` renvoie aux références de géométrie. Voir [GDTF 1.2, canal DMX et table 58](https://github.com/mvrdevelopment/spec/blob/main/gdtf-spec.md#dmx-channel) et [GDTF, attributs des références et des breaks](https://gdtf-share.com/help/developers/gdtf_1_2/file-format-definition/index.html).

Dans MVR, `Address@break` vaut 0 par défaut et doit être unique dans l’appareil. Une adresse peut être un entier absolu ou un couple `univers.adresse`. Voir [MVR 1.6, tables 49 à 51](https://github.com/mvrdevelopment/spec/blob/main/mvr-spec.md#node-definition-addresses) et [le format de fichier MVR](https://gdtf-share.com/help/developers/mvr_1_6/file-format-definition/index.html).

**La correspondance est une convention de Lanterne.** Ces tables donnent deux valeurs par défaut, sans définir de règle générale de rapprochement. Pour plusieurs départs, Lanterne accepte uniquement les séries complètes de 1 à N en GDTF et de 0 à N − 1 en MVR. Au break GDTF `b` correspond l’unique adresse MVR de break `b − 1`. Chaque numéro MVR doit être écrit explicitement. Les numéros de break sont en décimal sans signe ni zéro initial. Le mode à un seul départ garde ses règles antérieures. Une série MVR de 1 à N, une absence, un doublon ou un ordre de départ déduit uniquement de l’ordre XML sont refusés.

Pour une adresse absolue `a`, la division entière de `a − 1` par 512 donne le numéro d’univers moins un et le reste donne l’adresse moins un. L’adresse physique de l’offset local `k` vaut `départ + k − 1`. Sur un tour complet export puis réimport, aucun arrondi n’intervient dans ce calcul d’adresse.

## Limites du modèle

- De 1 à 32 768 univers adressables, de 1 à 512 par univers. De 1 à 65 535 pour les ID et 1 024 lignes physiques au maximum par import ou export de scène. Au plus 512 canaux DMX par mode, chaque canal sur un ou deux octets. Les limites des [archives](formats.md) et des [profils](echange-profils.md) s’appliquent toujours.
- Le mode doit déclarer sa géométrie racine et chaque canal une géométrie directe de cet arbre. Tous les canaux d’un même départ doivent partager une pose statique. Le même attribut sur deux géométries distinctes peut revenir sur deux départs différents. Un doublon dans le même départ ou sur la même géométrie est ambigu.
- Les [références à un pixel par départ](gdtf-references-breaks.md) et [les matrices à plusieurs départs](gdtf-pixels-multibreak.md) suivent un traitement distinct. Les autres combinaisons de références et de breaks multiples, les canaux sans offset, les relations, le multipatch, les substitutions d’adresse et les entrées réseau dans la liste des adresses sont refusés. Les [matrices de cellules à un seul break](gdtf-cells.md) gardent leurs règles. Un départ ne devient pas une cellule M2. Aucun lien de gradateur `CELL` n’est créé. Chaque profil garde ses propres règles de gradateur virtuel.
- La pose MVR du corps résulte des transformations des parents puis du corps en millimètres. La translation est divisée par 1 000 avant de composer la pose locale GDTF en mètres. Le réexport écrit une géométrie directe par départ, avec sa pose locale cumulée. Une géométrie unique conserve son nom. Une racine partagée ou plusieurs géométries de même pose reçoivent un nom de bloc distinct. Si l’opérateur déplace une ligne sur le plateau, la nouvelle pose est exprimée par rapport au corps. Un repère impossible à inverser ou une précision insuffisante fait refuser cet export.
- Pour le pointage MVR, le départ qui porte les axes fournit sa propre base d’adresse et sa pose. Des axes répartis sur plusieurs départs restent indéterminés. Les plages sont consultables dans l’import. Le catalogue local ne propose aucune association partielle sur un lot à breaks multiples. Ses autres appareils restent consultables. La [grille des cellules](grille-repatch.md) propose les matrices M2 et M4. Les blocs indépendants M3 peuvent être placés dans la grille mixte en cochant [Départs M3 isolés](grille-departs.md). Ils conservent des fonctions distinctes.
- Lors du réadressage, présenter tous les ID de l’appareil dans **un seul** `MOVESET`, y compris ceux qui gardent leur adresse. Les départs sont indépendants dans le plan de patch. Le contrôle du moteur refuse un déplacement partiel. Par exemple, `MOVESET 65533:77:510 65534:77:506 65535:77:501` regroupe l’appareil de l’exemple dans le même univers. Le remplacement de personnalité reste verrouillé pour les métadonnées de scène importées.
- Le réexport MVR garde l’UUID de l’appareil lorsqu’il existe, le montage du corps et les transformations. `FixtureIDNumeric` donne l’ID actuel de l’ancre. En cas de renumérotation, le libellé `FixtureID` prend le nouvel ID et le numéro d’unité entier `UnitNumber` reste inchangé. Une unité renseignée mais non entière reste refusée sur plusieurs départs. Voir les [règles de numérotation](mvr-type-generique.md#retrouver-le-libellé-et-le-numéro-dunité). Au retour, cocher l’option de conservation des ID. Un GDTF seul décrit les offsets et les géométries, sans les univers ou les numéros de projecteur. Garder le fichier d’origine pour les ressources, les roues, les courbes, le détail de la hiérarchie géométrique et les informations constructeur. Les types générés sont génériques.

## Transfert, versions et API

Le marqueur de placement `M3,ancre,rang,nombre,nom_hex,matrice_hex` complète M1 et M2. Le rang commence à 1. Le nom de bloc est obligatoire, encodé en UTF-8 puis en hexadécimal. La pose locale utilise douze doubles big-endian en hexadécimal ou un tiret pour l’identité. L’ancre porte le nom de mode et les données MVR. Chaque ligne porte sa propre adresse et sa pose monde. Le transfert par `SCENEPART` forme une seule édition `PATCHSET`. Le contrôle du groupe a aussi lieu en relecture du journal.

La nouvelle version relit les journaux antérieurs. Une version qui ignore M3 refuse le chargement d’un journal contenant M3. Garder une copie du spectacle antérieur pour revenir à un ancien moteur. Le format d’enveloppe du journal reste inchangé. Utiliser le pupitre et le moteur de la même version.

```python
from ui.exchange import gdtf_fixtures, mvr_fixtures
from ui.exchange_out import mvr_bytes
from ui.sceneio import pages

rows = gdtf_fixtures("direct.gdtf", 65533, 1, 510, "Direct",
                     breaks={2: (7, 509), 3: (32768, 508)})
parts = pages(rows)
copy = mvr_fixtures(mvr_bytes(rows), preserve_ids=True)
```

`Inspection.fixtures(..., index=i, breaks=...)` accepte le même dictionnaire pour un GDTF. Le premier départ vient des champs habituels. La scène MVR refuse les remplacements d’adresse externes. Les lignes ont `Fixture.dmx_break` et `cell=None`. `patch_commands` refuse les appareils M3 car des commandes individuelles perdraient leur regroupement.

## Vérifier sans équipement

Exécuter chaque script Tk dans son propre processus depuis la racine du projet.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_BUILD_JOBS=2
cargo test --locked --offline --test breaks --test matrices --test profile_exchange
cargo build --locked --offline --release
python3 -B tests/gdtf_breaks.py -v
python3 -B tests/gdtf_breaks_ui.py -v
python3 -B tests/gdtf_breaks_live.py -v
```

Les fichiers de démonstration sont synthétiques. Les essais comparent les 512 octets de trois univers avant et après réimport, testent les valeurs de gradation autour des seuils d’arrondi, les déplacements de pose et les invalidations de révision. L’essai du pupitre masqué passe par 32 appareils de 32 départs, une annulation, un rétablissement, une sauvegarde, un chargement et l’export paginé. Le témoin local du moteur ne qualifie ni un appareil physique ni l’interopérabilité d’un autre logiciel.
