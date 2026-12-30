# Choisir et vérifier un projecteur dans GrandFA

L’adresse, le **mode sélectionné sur l’appareil** et l’ordre des canaux doivent correspondre. Deux modes de même longueur peuvent commander des fonctions différentes. Garde les sorties de terrain désarmées pour préparer ton patch.

## Trouver le bon mode

1. Ouvre **Menu → Patch → Insert New Fixtures → Library**. Saisis un nom, une partie de référence ou une largeur dans **Filter**. Par exemple, `Zenith W300 15ch` retrouve le **ZENIT W300** de Cameo. Le filtre de largeur distingue 4 et 14 canaux. Vérifie la variante exacte sur l’étiquette.
2. Active **Available** pour afficher les modes sélectionnables. Désactive-le pour consulter les motifs de refus des autres modes répertoriés. Un appareil absent du catalogue ne peut pas y figurer comme refusé.
3. Sélectionne une ligne et touche **Détails** ou **F1**. Vérifie la source, l’ordre des attributs, les octets fins, les positions réservées et les notes de service. La position 1 est l’adresse de départ. **Retour** retrouve ta sélection sans appliquer de changement.
4. Touche **Select** et vérifie **Name**, **Quantity**, **FID** et **Patch 1**. Lis toutes les lignes proposées avant **Apply**. Un changement du spectacle peut invalider la proposition. Dans ce cas, **Relire** permet de repartir du patch courant.
5. Contrôle les adresses dans la feuille de patch et enregistre le spectacle. Un profil n’identifie pas automatiquement l’appareil raccordé. La [découverte RDM](rdm-protocole.md) exige une liaison et un appareil qui la prennent en charge.

### Trois points de repère

| Recherche | Choix et contrôle | Empreinte sur un univers |
| --- | --- | --- |
| `ZENIT W300 15ch` | Cameo, Full Access 16 bit. Le gradateur prend les positions 1 et 2. Le dernier canal sert à la configuration. | De 1.498 à 1.512, un seul FID |
| `SHEHDS 60W 11ch` | LED Spot 60W. Vérifie les octets fins des mouvements et le mode à 11 canaux. | De 1.050 à 1.060, un seul FID |
| `Infinity iW-720 RDM 29ch` | Quatre cellules RGBW, un bloc de mouvement et un bloc final de commandes. | De 1.484 à 1.512, six FID |

Le dernier canal se calcule en ajoutant la longueur du mode moins un à l’adresse de départ. Une empreinte de 15 canaux à 499 dépasse 512. **Quantity** compte les appareils physiques. Un mode à cellules peut consommer plusieurs FID par appareil. GrandFA réserve ensemble les cellules et leurs éventuels blocs communs, sans couper un appareil en deux entre deux univers. Les FID doivent être disponibles et consécutifs. Une cellule A et une cellule B peuvent représenter les deux parties d’un même élément. Lis les notes du mode avant de programmer un groupe.

## Importer un profil fourni par le fabricant

**Library → Fiches… → Importer** ouvre un aperçu local. Un seul fichier peut contenir plusieurs modes. Coche ceux à conserver. **Nouvelles** permet d’écarter les identités déjà présentes. Vérifie les canaux puis choisis **Ajouter**. Une confirmation ne remplace aucune fiche existante. Si le fichier change après l’aperçu, rouvre-le.

| Format | Usage dans Fiches… | Éléments à conserver à part |
| --- | --- | --- |
| JSON de GrandFA | Transport de profils utilisateur entre postes. Seul format d’export de cette fenêtre. | Les spectacles et les préférences du poste |
| QXF de QLC+ | Modes simples avec positions continues et couples identifiés. L’aperçu signale les modes écartés. | Les macros, médias, valeurs de démarrage et les modes nécessitant plusieurs FID |
| GDTF 1.0 à 1.2 | Plusieurs modes simples d’un même type avec fabricant et modèle renseignés. Fichier de 16 Mio maximum dans cette fenêtre. | L’original pour les plages, roues, images, géométries, conditions et blocs liés |

Pour un GDTF complexe, passe par **Import GDTF…** et conserve l’original. L’[import du patch](echange-profils.md) peut exploiter des structures qui ne tiennent pas dans une fiche simple. Il propose aussi la copie d’un mode individuel vers la bibliothèque. Pour une scène MVR, utilise directement l’import du patch.

Les données d’un fichier ne sont jamais des instructions à exécuter. Les listes du pupitre sont disponibles hors ligne. L’[actualisation OFL](catalogue-actualise.md) concerne seulement le complément public correspondant. Elle ne transforme pas les dossiers constructeur de ton ordinateur en catalogue connecté.

## Comprendre la couverture

- Le catalogue distingue les **modèles**, les **modes DMX** et les **positions occupées**. Plusieurs révisions d’un modèle peuvent partager leur nombre de canaux.
- Un mode sélectionnable permet de préparer une insertion. Ce statut ne certifie ni la version du micrologiciel, ni l’orientation, les limites mécaniques, les filtres ou les gobos physiques.
- Un tiret désigne une position réservée. Un auxiliaire conserve un canal brut dont le sens est précisé dans les notes. N’utilise pas le même réglage brut pour plusieurs modèles sans comparer les tableaux.
- Les bibliothèques personnelles et les spectacles gardent leurs propres plans. Le remplacement d’une fiche livrée ne réécrit aucune adresse déjà enregistrée.
- La sélection RDM, la copie d’une fiche personnelle et le changement d’un FID isolé utilisent des modes simples. Les groupes de plusieurs FID se créent depuis **Insert New Fixtures**.

## Sources et attribution

Le code de GrandFA est disponible sous la licence du projet. Les données d’autres projets gardent leurs propres mentions.

- [Open Fixture Library, révision f1219888](https://github.com/OpenLightingProject/open-fixture-library/tree/f121988824781e02558f40157708415aef7c4cce). Empreintes simples et adaptation des cellules répétées. Les crédits et la licence MIT se trouvent dans `ui/fixture_ofl.py`. Voir la [description du premier jeu d’empreintes](fixture-ofl.md).
- [QLC+, révision b31d589d](https://github.com/mcallegari/qlcplus/tree/b31d589dc2315e2f403fb70417a170fe4d214310/resources/fixtures). GrandFA adapte les noms, affectations et auxiliaires à partir des définitions QXF. La [licence Apache 2.0](https://github.com/mcallegari/qlcplus/blob/b31d589dc2315e2f403fb70417a170fe4d214310/COPYING), les auteurs renseignés, les fichiers source et leurs empreintes se trouvent dans `ui/fixture_qxf_data.py`.
- Les autres cartes reprennent des affectations techniques des fabricants. Les références précises accompagnent les entrées de `ui/fixture_supplement.py`, dont les [tables Aputure STORM](https://docs.aputure.com/hubfs/Knowledge%20Base/Aputure/STORM%2080c/manuals/STORM%201000c%20%26%2080c%20DMX%20Profile%20Specification%20V1.3.pdf), le [ZENIT W300](https://portal.adamhall.com/api/downloadcenter/article/download/01a1f340-9eb9-7977-be1f-e149dd697d21#page=198) et les [groupes de l’iW-720 RDM](https://assets.highlite.com/media/attachments/MANUAL/41521_MANUAL_GB_V4.pdf#page=20). Les archives constructeur, les documents d’origine et les bibliothèques MA ne sont pas inclus.

Les contributeurs disposent des contrôles hors ligne `tests/fixture_full.py`, `tests/fixture_supplement.py`, `tests/fixture_cells.py`, `tests/fixture_qxf.py` et `tests/fixture_details.py`. Les générateurs `tools/build_fixture_qxf.py` et `tools/build_fixture_pixels.py` comparent les données fournies en argument à la révision attendue avant toute génération. Utilise l’option `--check` pour vérifier un résultat existant et `--public-tree` pour lire une arborescence source QLC+ déjà disponible.
