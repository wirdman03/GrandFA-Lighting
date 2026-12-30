# Examiner les objets de scène avant import

Dans **Projecteurs → Importer un patch GDTF ou MVR…**, sélectionner la scène. Si le lecteur détecte des décors, ponts, supports, écrans, vidéoprojecteurs ou symboles, l’en-tête montre le nombre examiné, le nombre trouvé et les poses disponibles. **Objets MVR…** ouvre le plan hors ligne. Il exploite le relevé déjà en mémoire. Pour lire une modification sur disque, rouvrir le fichier.

## Lire le plan

- Le dessin représente les **origines** des objets. Dans la vue de dessus **XY**, X augmente vers la droite et Y vers le haut. **XZ** affiche les hauteurs. **3D** donne une vue isométrique, avec rotation par quarts de tour. Le détail donne X, Y et l’altitude Z en mètres. Un clic répété parcourt les origines voisines ou superposées. La taille des repères à l’écran est fixe.
- Filtrer par type, nom, UUID, calque, classe, source vidéo ou anomalie. Pour préparer la vidéo, saisir **vidéo** puis consulter le [détail des sources et projections](video-mvr.md). La case **À vérifier** isole les lignes en alerte. Le plan recadre les points visibles et les [repères de l’objet vidéo sélectionné](reperes-video-mvr.md). En XY et XZ, une barre graduée en mètres ou millimètres donne l’échelle si la largeur le permet.
- **Calculée** indique une pose issue des matrices. **Alerte** indique une pose calculable avec une anomalie documentaire, par exemple un UUID ambigu. **Absente** indique que le point ne peut pas être tracé. Le détail en donne la raison.
- Le nombre d’appareils du patch compte uniquement les éléments `Fixture`. Les vidéoprojecteurs `Projector` font partie des objets examinés. Le tableau présente les **1 024 premiers objets** en parcourant chaque branche prise en charge, même si les filtres masquent des lignes. Les [symboles insérés](symboles-mvr.md) prennent chacun une ligne après leur parent, avant la liste d’enfants de celui-ci. Le bilan affiche aussi le total avant cette limite. Les contrôles d’unicité des UUID portent sur toute la scène.

**Les objets ne sont pas ajoutés au patch.** Pour un parent de `Fixture`, les métadonnées de placement peuvent accompagner l’appareil importé. L’export générique représente ces parents par des groupes, sans géométrie. Les objets indépendants ne sont pas réexportés. Le plan ne charge aucun maillage, modèle ou média. Il ne permet pas de déduire les encombrements ou les points d’accroche.

## Périmètre technique

L’[import de patch](formats.md) existant doit accepter la structure de la scène. Une scène doit contenir au moins une `Fixture`. Les [symboles de calque](symboles-mvr.md) exigent MVR 1.6. Le parcours suit les listes d’enfants des calques, groupes et conteneurs reconnus. Il distingue `SceneObject`, `Truss`, `Support`, `VideoScreen` et `Projector`. Une définition de bibliothèque n’entre dans le relevé que par ses instances. Un symbole sous un parent inconnu bloque la lecture. Les autres objets sous un parent inconnu restent hors du relevé. Le lecteur vérifie Classing contre les Class d’AUXData, sans choisir entre identités multiples. Il ne résout ni multipatch ni connexions.

Le calcul compose les matrices locales dans l’ordre des parents, avec une identité implicite si la matrice manque. Seule l’origine finale passe des millimètres aux mètres. Les positions liées à une géométrie par ChildPosition ou Alignment ne sont pas estimées. Le plan masque une pose si son repère ou celui d’un parent est invalide. Par prudence, il écarte les axes nuls et les repères dont la valeur absolue du déterminant descend sous 10⁻¹² après normalisation de chaque axe par son plus grand coefficient absolu. Cette limite est propre à l’aperçu. Les anomalies des objets ordinaires ne modifient pas le patch. Les branches comportant un symbole doivent être intégralement résolues avant tout import.

La [spécification primaire MVR](https://github.com/mvrdevelopment/spec/blob/main/mvr-spec.md) décrit les classes aux tables 7 et 14, les objets et leurs enfants aux tables 19 à 22 et 27 à 34, et les matrices à la table 35. Le relevé ne constitue pas une validation intégrale de conformité.

## Vérification

Depuis la racine du dépôt, lancer les contrôles sur archives synthétiques et fenêtres Tk masquées.

```sh
export TMPDIR="$PWD/.tmp"
python3 -B tests/mvr_objects.py
python3 -B tests/mvr_symbols.py
python3 -B tests/mvr_video.py
python3 -B tests/mvr_focus.py
python3 -B tests/mvr_aim.py
python3 -B tests/exchange.py
```
