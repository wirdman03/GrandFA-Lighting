# Vérifier les points de visée avant un import MVR

Dans **Projecteurs → Importer un patch GDTF ou MVR…**, choisis une scène MVR. La fenêtre indique combien d’appareils ont une cible localisée. Sélectionne une ligne pour vérifier l’appareil et son point de visée dans les coordonnées de la scène.

**Ces visées restent dans l’aperçu.** Ajouter le patch transfère les appareils, leurs adresses et les métadonnées de placement habituelles. Le point, son nom, son UUID et les angles affichés ne sont ni transmis au moteur, ni mémorisés dans le spectacle, ni reproduits dans l’export générique. Garde le MVR original si tu en as besoin. Cette lecture ne règle aucun PAN, TILT ou FOCUS.

## Lire une ligne

- **ID prévu** affiche l’identifiant Lanterne calculé depuis le premier ID. Pour un [appareil multicellule](gdtf-cells.md), la ligne couvre la plage entière d’ID nécessaires. Les coordonnées d’origine restent celles du corps de l’appareil, même si le premier ID physique désigne une cellule décalée.
- **ID source** reprend le libellé MVR et, si nécessaire, son numéro distinct. **Conserver les ID numériques du MVR** recalcule les plages. Une collision entre ces numéros, une valeur inexploitable ou un dépassement de 65 535 empêche l’ajout. Les conflits avec le spectacle chargé sont contrôlés par le moteur lors de l’ajout.
- **Appareil** et **Cible** indiquent X, Y et Z en mètres. Le disque vert représente l’appareil et l’anneau jaune la cible. Le plan représente X vers la droite et Y vers le haut. Dans le profil, H est la distance horizontale positive et Z la hauteur. Les deux schémas ont la même échelle pour cet appareil. L’échelle s’adapte à chaque nouvelle ligne.
- **Distance** donne la longueur du segment. L’azimut vaut 0° vers +X, 90° vers +Y, 180° vers −X et 270° vers −Y. L’élévation vaut 0° à l’horizontale et +90° au zénith. À la verticale, l’azimut reste indéfini. Si le projecteur et le point coïncident, la position est connue et la direction est indéterminée.
- Le nom de la cible et son UUID permettent de distinguer des points homonymes. Une barre horizontale donne accès aux noms et messages longs.

Ces angles sont géométriques. La position des axes d’une lyre, la pose de sa tête, ses butées et sa conversion DMX ne peuvent pas être déduites du seul point de visée. La simulation de la [scène 3D](scene3d.md) reste indépendante.

## Comprendre les avertissements

**Sans visée** indique qu’aucun lien n’est fourni. **À vérifier** signale une difficulté sur un lien présent. **Avertissement suivant** parcourt ces deux cas. La sélection change uniquement dans l’aperçu. Les autres appareils de la scène restent inclus dans le même lot.

| Indication | Décision |
| --- | --- |
| Aucun lien, lien vide, invalide ou multiple | L’appareil reste importable. Aucune cible supposée. |
| UUID introuvable, mauvais type d’objet ou point hors des calques | Le lecteur n’utilise ni le nom du point ni sa proximité pour deviner un lien. |
| Matrice ou structure du point invalide, parent lié à une géométrie non résolue | La visée est indisponible. Les autres visées valides restent affichées. |
| Même position | L’aperçu conserve les coordonnées, sans proposer d’angles. |
| UUID d’un point réutilisé par un autre objet de la scène | Lecture refusée pour éviter une identité ambiguë. |
| Erreur de patch, d’identité ou de placement de l’appareil | L’import complet reste bloqué. Choisir une autre ligne ne contourne pas cette protection. |

Le bouton **Ajouter le patch** reprend le contenu déjà inspecté. Si la scène a changé sur disque, ferme l’aperçu et rouvre le fichier. Les [conditions et limites de lecture des archives](echange-profils.md) restent applicables.

## Interprétation du format

Dans MVR 1.6, l’élément facultatif `Fixture/Focus` contient l’UUID d’un objet `FocusPoint` appartenant à une `ChildList`. Un même point peut servir à plusieurs projecteurs. L’ordre de déclaration et le calque de l’appareil ne limitent pas la recherche. Le point porte un nom facultatif, une matrice facultative et un conteneur `Geometries` requis. L’aperçu prend son origine comme cible, sans charger de modèle. [Définition officielle MVR 1.6, tables 18 et 23 à 26](https://gdtf-share.com/help/developers/mvr_1_6/file-format-definition/index.html).

Le format retenu est l’UUID textuel non nul à cinq groupes hexadécimaux de longueurs 8, 4, 4, 4 et 12. Lettres majuscules et minuscules sont équivalentes. La table des types l’exige, bien qu’un exemple de la section Fixture montre des octets séparés par des espaces. Le schéma publié admet la forme à tirets ainsi qu’une valeur vide. Lanterne signale les deux formes inutilisables, vide et octets séparés, sans tenter de les convertir. [Types génériques MVR 1.6, table 1](https://gdtf-share.com/help/developers/mvr_1_6/generic-value-types/index.html) et [schéma MVR 1.6, types FocusPoint, Fixture et guidtype](https://github.com/mvrdevelopment/tools/blob/main/mvr.xsd).

Le repère est direct, Z vers le haut. L’unité de distance MVR est le millimètre. Une matrice absente vaut l’identité. Le lecteur compose les repères de chaque branche séparément, en incluant l’élévation du calque et les transformations des groupes ou conteneurs. Le dernier triplet du résultat donne l’origine mondiale, convertie ensuite en mètres. [MVR 1.6, tables 17, 22 et 35](https://gdtf-share.com/help/developers/mvr_1_6/file-format-definition/index.html).

Lanterne accepte les versions 1.4 et 1.5 pour la structure commune déjà lue par l’importateur. La lecture porte sur ce sous-ensemble du format. Elle ne prétend pas valider l’intégralité du schéma ni traiter les symboles instanciés.

## Vérification locale

`inspect_archive(...).items[i].focus` donne un `FocusPoint` immuable ou `None`. Sa propriété `position_m` expose l’origine mondiale. Le champ `focus_warning` du rapport décrit l’éventuelle indisponibilité ou la coïncidence. `scene_ids(first_id=1, preserve_ids=False)` renvoie les couples d’ID inclusifs proposés avant contrôle du patch.

Depuis la racine du projet, `TMPDIR="$PWD/.tmp" python3 -B tests/mvr_focus.py -v` vérifie des archives originales créées en mémoire, les transformations de calques et de groupes, les références partagées ou erronées, les cellules et le comportement de la fenêtre Tk masquée. Le banc compare les données de transfert de deux scènes identiques avec et sans lien de visée. Il n’utilise ni projecteur ni application tierce.
