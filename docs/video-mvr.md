# Préparer la vidéo à partir d’un MVR

Dans **Projecteurs → Importer un patch GDTF ou MVR…**, choisir la scène puis **Objets MVR…**. Saisir **vidéo** pour isoler les écrans et vidéoprojecteurs. Le [plan des objets](objets-mvr.md) affiche un rectangle vide pour chaque écran et un losange pour chaque vidéoprojecteur. Cliquer plusieurs fois au même endroit pour parcourir des origines superposées. Les symboles gardent une taille fixe et ne donnent aucune indication d’orientation.

Les croix du plan marquent les [origines de géométries et les points de visée](reperes-video-mvr.md) contenus dans l’objet sélectionné. Le détail donne leurs coordonnées en mètres.

## Faire le relevé pour MadMapper

1. Sélectionner un écran et relever son nom, son calque, son UUID et sa fonction éventuelle. La position XYZ est exprimée en mètres. Les axes U, V et W donnent les trois vecteurs du repère composé avec les parents. Une pose indisponible interdit le tracé du point.
2. Lire chaque source déclarée et le nom de sa géométrie GDTF. Une recherche par nom de fichier ou de flux permet de retrouver les autres déclarations de même nom.
3. Saisir **Vidéoprojecteur** et sélectionner un appareil. Les projections sont numérotées à partir de 1 dans l’ordre du document. Plusieurs sources peuvent appartenir à une même projection. Le détail indique aussi la mise à l’échelle explicite lorsqu’elle est lisible.
4. Cocher **À vérifier** pour repérer les anomalies, puis comparer le relevé au projet vidéo. Deux noms de source identiques ne prouvent aucune liaison entre un écran et un vidéoprojecteur.

**Lecture seule.** Lanterne ne contacte ni MadMapper, ni une source réseau, ni un périphérique de capture. Le relevé n’ouvre aucun média, modèle ou profil vidéo. Il ne calcule ni optique, ni cône de projection, ni dimensions de surface et ne crée aucune sortie. Les objets vidéo restent hors patch. Leurs déclarations ne sont pas réexportées.

## Ce que le fichier permet d’établir

- Les éléments `VideoScreen` et `Projector` ont leur propre identité. Ils restent distincts des `Fixture` même si le fichier indique des identifiants ou des adresses DMX. Les champs `GDTFSpec`, `GDTFMode` et, pour les écrans, `Function` sont de simples libellés. [MVR, tables 31 à 35](https://github.com/mvrdevelopment/spec/blob/main/mvr-spec.md#node-definition-videoscreen)
- Un écran peut déclarer `Sources/Source`. Un vidéoprojecteur utilise `Projections/Projection/Source`. La valeur désigne un fichier, un flux NDI ou CITP, ou un périphérique de capture. L’attribut `linkedGeometry` nomme une géométrie GDTF de type Display ou Beam rectangulaire. Il ne désigne pas l’UUID d’un écran de la scène. Lanterne ne vérifie pas l’existence de cette géométrie. [MVR, tables 37 à 39](https://github.com/mvrdevelopment/spec/blob/main/mvr-spec.md#node-definition-source) et [tables 47 et 48](https://github.com/mvrdevelopment/spec/blob/main/mvr-spec.md#node-definition-projections)
- La [table 40](https://github.com/mvrdevelopment/spec/blob/main/mvr-spec.md#node-definition-scalehandeling) décrit une valeur de `ScaleHandeling`. Le [schéma public MVR](https://github.com/mvrdevelopment/tools/blob/main/mvr.xsd) définit un attribut `Enum`. Le lecteur accepte l’une ou l’autre écriture explicite pour `ScaleKeepRatio`, `ScaleIgnoreRatio` et `KeepSizeCenter`. Il signale les écritures simultanées, multiples ou inconnues. Il laisse le champ vide en l’absence de déclaration.
- Le texte libre directement dans `Projection` ou `Sources` ne fournit ni type ni géométrie. Il déclenche une alerte. Une projection sans source exploitable ne permet pas d’identifier le contenu vidéo.

## Limites et contrôle

Le relevé partage la limite de **1 024 objets** entre tous les types. Par objet vidéo, il examine les 32 premières entrées de la liste et au plus 32 sources, toutes projections confondues. Les libellés retenus sont imprimables et limités à 256 caractères. Une liste tronquée est signalée. Les anomalies vidéo laissent disponibles les autres données lisibles. Les contraintes du lecteur de patch restent applicables, notamment au moins une `Fixture` dans la scène et une pose valable pour tout parent servant au placement du patch.

Le test `python3 -B tests/mvr_video.py` utilise des archives synthétiques et des fenêtres Tk masquées. Il contrôle les positions, les superpositions, les filtres, les refus, les limites et l’absence de lecture des ressources vidéo.
