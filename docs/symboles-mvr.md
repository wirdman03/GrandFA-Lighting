# Retrouver les symboles insérés dans une scène MVR 1.6

Dans **Projecteurs → Importer un patch GDTF ou MVR… → Objets MVR…**, un triangle orange marque l’origine de chaque symbole. Une même pièce peut être insérée plusieurs fois, à des positions et dans des orientations différentes. Lanterne affiche ces insertions avant l’import, y compris les symboles imbriqués dans d’autres symboles.

## Lire les positions

1. Filtre par nom du symbole, du parent ou du fichier de modèle. Le champ accepte aussi un UUID ou un repère du tableau. Dans l’exemple, **S1.1** désigne la première pièce insérée dans **S1**. **S2.1** provient de la même définition sous **S2**. Les repères sont propres au relevé et restent stables pendant le filtrage.
2. Sélectionne le triangle ou sa ligne. Le détail indique les coordonnées XYZ en mètres, l’UUID du nœud `Symbol`, la définition `Symdef`, la chaîne de parents et les axes U, V, W. Deux occurrences d’un nœud imbriqué peuvent partager son UUID. La chaîne des parents distingue les occurrences.
3. **P** indique l’origine du parent immédiat. **G1, G2…** indiquent les origines des modèles directs, numérotés selon leur rang dans la liste de la définition. Les traits pointillés relient ces repères à la sélection. Si des points coïncident, clique plusieurs fois pour parcourir les lignes. Les coordonnées du détail restent disponibles quand une légende manque de place.
4. **XY** montre le plan. **XZ** montre la face. En **3D**, utilise **Tourner 90°** pour regarder la scène depuis chacun des quatre angles. La projection isométrique raccourcit les segments selon leur orientation. Utilise les coordonnées pour lire les distances.

**Le dessin montre des origines.** Aucun modèle, maillage, média ni texture n’est ouvert. Les dimensions, l’encombrement réel et les points d’accroche restent inconnus. Une [source vidéo](video-mvr.md) ou un [point de visée](pointage-mvr.md) conserve son propre lien, indépendamment des symboles.

## Cas de contrôle

Dans le banc synthétique, un calque à 250 mm contient un groupe tourné de 90° et une ferme avec deux facteurs d’échelle différents. Un point local de la ferme `(x, y, z)` en millimètres se retrouve en `(−3y, 5 000 + 2x, z)`. Chaque porte contient un pied tourné de 90°. Le calcul compose chaque repère avant de convertir la translation finale en mètres.

| Repère | Origine de l’instance en m | Origine du modèle en m |
|---|---|---|
| S1 · Porte | −6 / 7 / 0,5 | −6,9 / 8 / 0,7 |
| S1.1 · Pied | −12 / 9 / 0,5 | −12,75 / 8 / 1,5 |
| S2 · Porte | 3 / 9 / 0 | 2,1 / 10 / 0,2 |
| S2.1 · Pied | −3 / 11 / 0 | −3,75 / 10 / 1 |

Le projecteur 37 attaché à la même ferme reste à (−6 / 7 / 5) m. L’ajout, le déplacement ou la suppression d’un symbole graphique ne déplace pas ce projecteur et ne réserve aucune adresse DMX.

## Périmètre et refus

La [spécification MVR 1.6, tables 8 à 10, 18, 35 et 41 à 46](https://github.com/mvrdevelopment/spec/blob/main/mvr-spec.md) distingue les insertions, les définitions, les matrices et les modèles. Les limites suivantes décrivent le lecteur de Lanterne.

- La scène contient de 1 à 1 024 `Fixture`. Un symbole de calque se place dans `Geometries` d’un `SceneObject`, `Truss`, `Support`, `VideoScreen`, `Projector` ou `FocusPoint`. Un `Symbol` directement sous le `ChildList` d’un calque est refusé.
- Chaque symbole désigne une unique définition de `Scene/AUXData`. Sa liste `ChildList` contient des `Geometry3D` et éventuellement des `Symbol`, directement ou par imbrication. Les définitions inutilisées ne produisent aucun objet. Le lecteur vérifie les UUID des branches actives à l’échelle de la scène.
- Une matrice absente vaut l’identité. Les références manquantes, doubles ou cycliques, les poses liées à une géométrie, les substitutions, les multipatchs et les transformations non finies ou dégénérées sur ces branches bloquent la lecture avant le patch.
- Le nom d’un modèle doit désigner un fichier non vide à la racine du ZIP, avec la casse déclarée, en `.3ds`, `.glb` ou `.gltf`. Sans extension, le lecteur cherche `.3ds`. Dans une liste contenant un symbole, il contrôle aussi les modèles placés à côté de celui-ci. La vérification se limite aux métadonnées du ZIP. Le contenu des modèles et leurs ressources internes restent hors contrôle.
- Le lecteur compte les branches avant expansion. Il accepte au plus 16 niveaux, 1 024 instances et 4 096 origines de modèle au total dans les listes contrôlées. Le tableau conserve les 1 024 premières lignes tous types confondus et indique le total. Les branches hors tableau sont également validées. Le dessin marque au plus 32 origines de modèle par symbole sélectionné.

Le relevé reste temporaire. Les symboles et modèles ne sont conservés ni dans le journal ni dans l’export MVR générique. Les parents des appareils conservent leur [rôle de placement](objets-mvr.md). Garde l’archive source pour retrouver tous les éléments graphiques.

Depuis une copie avec un dossier `.tmp`, lance `TMPDIR="$PWD/.tmp" python3 -B tests/mvr_symbols.py -v`. Le banc utilise des archives synthétiques et des fenêtres Tk masquées. Il ne qualifie aucun modèle constructeur ni logiciel tiers.
