# Repérer une géométrie ou une visée dans un groupe vidéo MVR

Dans **Importer un patch GDTF ou MVR → Objets MVR**, sélectionne un écran ou un vidéoprojecteur. Le plan se recadre pour montrer les repères de cet objet avec les autres origines visibles. Le filtre accepte aussi le nom du modèle, le nom du point et son UUID.

- **G1, G2…** désignent les origines des entrées `Geometry3D` de l’objet dans l’ordre du fichier. La matrice absente place une origine au même endroit que l’objet. Le lecteur utilise le nom du fichier comme libellé sans l’ouvrir. La position du centre, des coins et de la surface active reste inconnue.
- **F1, F2…** désignent les `FocusPoint` contenus dans la liste d’enfants, directement ou sous des groupes. Le parcours s’arrête à tout autre objet. Un vidéoprojecteur sous un écran conserve ses propres repères. La présence du point ne lui affecte aucune projection. Seul un lien `Focus` explicite d’une `Fixture` est utilisé dans le [bilan de pointage](pointage-mvr.md).
- Dans la vue de dessus, les croix représentent des positions XY. **G1 +2** signale deux autres repères au même XY. Le détail donne toutes les coordonnées XYZ en mètres. Deux repères voisins peuvent avoir des légendes superposées. En cas de doute, relève les coordonnées du détail.
- Une [source vidéo](video-mvr.md) nomme sa géométrie GDTF par `linkedGeometry`. Ce libellé ne rattache la source ni à une entrée G ni à une entrée F. Lanterne ne calcule aucune liaison entre surfaces et ne commande aucun appareil.

## Vérifier les unités et les rotations

Les matrices MVR décrivent les vecteurs U, V, W puis l’origine, avec Z vers le haut. Les translations sont en millimètres. Une matrice locale de `Geometry3D` s’applique dans le repère de son conteneur. [Spécification officielle MVR, tableaux 32 à 35 et 41 à 45](https://github.com/mvrdevelopment/spec/blob/main/mvr-spec.md#node-definition-matrix)

Dans le cas synthétique du test, le calque est à 750 mm. Un groupe tourne de 90° autour de Z puis décale de (1 000, 2 000, 0) mm. Dans ce groupe, l’écran tourne de 90° autour de X puis décale de (2 000, 1 000, 3 000) mm. Un point (x, y, z) de l’écran se retrouve donc en (z, 4 000 + x, 3 750 + y) mm. Un groupe enfant tourné autour de Y transforme au préalable les coordonnées de ses enfants en (300 + z, −400 + y, 2 100 − x) mm. Les axes ne reçoivent aucune translation. Seule l’origine finale est divisée par 1 000.

| Repère | Coordonnées locales en mm | XYZ scène en m |
|---|---|---|
| Écran | (0, 0, 0) | X 0 · Y 4 · Z 3,75 |
| G1 du cadre | (100, 200, −300) | X −0,3 · Y 4,1 · Z 3,95 |
| F1 sous le groupe enfant | (−100, 500, −300) | X 2,2 · Y 4 · Z 3,85 |
| Appareil 37 sous ce groupe | (1 000, 2 000, 5 000) | X 1,1 · Y 9,3 · Z 5,35 |

## Ce qui reste à l’export

Le relevé est temporaire. Garde la scène d’origine pour les modèles, les sources, les projections, les visées, les connexions et les commandes vidéo. L’export générique de Lanterne ne contient que le patch et ses placements avec profils génériques. Un parent vidéo portant une `Fixture` devient un groupe avec son repère. Un objet vidéo indépendant n’est pas réexporté. Le journal conserve les placements du patch sans nouveau format.

Les 32 premières entrées de géométrie et les 32 premiers points sont examinés par objet vidéo, dans la limite des 1 024 objets du plan. Une liste tronquée est signalée. Un axe nul ou un déterminant de valeur absolue inférieure à 10⁻¹² après normalisation des axes rend la pose indisponible, y compris dans le bilan de visée. Sur un objet sans symbole, une géométrie locale invalide ne retire pas la position de son conteneur. Les [symboles instanciés](symboles-mvr.md) ont leur propre ligne. Leur liste de géométries doit être entièrement vérifiable, y compris les fichiers déclarés à côté d’un symbole. Les limites du [lecteur de scène](objets-mvr.md) restent applicables.

Depuis une copie avec moteur privé dans `target/release`, lancer `TMPDIR="$PWD/.tmp" python3 -B tests/mvr_video_marks.py -v`. Le banc vérifie les coordonnées, le filtrage sous Tk masqué, le passage par le journal, puis la relecture du MVR générique. Il utilise des archives synthétiques et ne qualifie ni média, ni logiciel tiers, ni installation physique.
