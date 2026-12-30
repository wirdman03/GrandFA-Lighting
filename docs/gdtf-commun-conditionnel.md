# Lire une fonction conditionnelle sur la tête d’une matrice

**Une même tête peut changer de fonction sans changer le code de son canal dépendant.** Sur une [matrice M2](gdtf-cells.md) à un seul départ DMX, Lanterne consulte le maître et le canal dépendant sur l’ID commun. Les pixels conservent leurs propres ID, adresses et valeurs.

## Du fichier à la capture

1. Dans **Importer un patch GDTF ou MVR**, repérer « tête conditionnelle M2 en lecture seule ». Ouvrir **Voir les plages DMX** et choisir le canal dépendant. Pour tester une branche, saisir par exemple `32768:128` dans **Valeur DMX**, puis cliquer sur **Localiser**. Le premier nombre est le code du maître.
2. Lors de l’ajout, demander la préparation des plages pour le [catalogue local](catalogue-gdtf.md), puis examiner la proposition. Si le patch est déjà présent, choisir l’association au patch existant avec les mêmes ID, adresses et modes. La fiche couvre tout l’appareil. Vérifier le nombre de cellules et confirmer **Lier…**.
3. Dans **Plages GDTF**, sélectionner la ligne **Commun** et l’attribut dépendant. Saisir son code dans **DMX** et celui du maître en bas de fenêtre. **Localiser** retrouve la fonction et la sous-plage avec des bornes inclusives. Sans code maître, la recherche reste dans la branche sélectionnée. Les valeurs attendues sont des codes physiques sur 8 ou 16 bits.
4. Comparer cette recherche à **Capture**. Le pupitre lit les deux codes dans une même trame locale récente. La capture décrit la sortie calculée par Lanterne et ne vérifie aucune position mécanique. Une recherche ne modifie aucune valeur. Pour régler ces deux canaux après association, sélectionner les ID communs du même mode et [préparer la paire](gdtf-conditions.md#préparer-les-deux-valeurs). Leur saisie isolée reste interdite. Les autres attributs conservent leurs règles habituelles.
5. **Retirer…** sur la tête ou sur un pixel retire l’association de l’appareil entier, après confirmation. Le patch et les niveaux restent en place. Après un déplacement ou une réimportation, relire le patch et contrôler la fiche.

## Exemple vérifié

La base de l’appareil est en 1.504. Les deux références du modèle RGB occupent 504–506 et 507–509. Elles reçoivent les ID 43 et 44. Le bloc commun occupe les trois dernières adresses de l’univers, sous l’ID 42. Le code du maître COLOR se lit en 512 puis 510. GOBO se lit en 511.

| COLOR | GOBO | Fonction | Octets 510 à 512 |
|---:|---:|---|---|
| 32 767 | 128 | Fixe, sous-plage B | `FF 80 7F` |
| 32 768 | 128 | Mobile | `00 80 80` |

Le maître et GOBO restent sur la tête même quand celle-ci suit les pixels en DMX. Le test vérifie l’intégralité des 512 octets aux deux étapes avec les mêmes niveaux de pixels.

## Périmètre

- Le mode GDTF 1.2 possède une racine **Geometry** portant tous les canaux communs du break 1. Les références pointent vers un seul modèle de pixel sans enfant, de type **Beam** ou **Geometry**, directement ou à travers [un niveau de modules passifs](gdtf-modules-conditionnels.md). Chaque référence déclare explicitement le break 1 et son offset. Les canaux de ce modèle portent **Overwrite** et incluent au moins un gradateur ou une couleur additive.
- Les [règles de résolution du maître](gdtf-conditions.md) s’appliquent ici aux canaux communs. Des [conditions propres au pixel](gdtf-pixels-conditionnels.md) peuvent les compléter. Le maître racine appartient à la même géométrie et porte une seule fonction. Dans une [cascade sur une tête commune](gdtf-cascades-communes.md), le canal intermédiaire peut lui-même dépendre d’un autre canal. Le lien vers lui doit alors viser le canal entier. Une référence croisée, un attribut répété, une géométrie ambiguë, un trou de couverture ou un chevauchement entraîne le refus du mode.
- Les limites d’import et du catalogue restent identiques. Les blocs de la tête et des cellules doivent tenir sans collision dans les 512 adresses. Le catalogue revérifie les plages et l’affectation de tous les canaux à chaque bloc. Les lecteurs antérieurs peuvent refuser ce catalogue. Conserver les fichiers d’origine.
- Pour les modules portant leurs propres canaux, voir les [têtes répétées M2](gdtf-tetes-repetees.md). Les imbrications plus profondes restent exclues des fonctions conditionnelles. Pour plusieurs départs, consulter le [contrat M5 des plages communes](gdtf-commun-departs.md). Les modes déjà pris en charge sans conditions restent accessibles. Le journal et l’export générique conservent les profils et les placements. Ils ne transportent pas les conditions du catalogue.

## Vérification locale

Avec le moteur privé dans `target/release` et un dossier temporaire local, lancer `python3 -B tests/gdtf_common.py -v`. Les données sont synthétiques. Les contrôles incluent les maîtres 8 et 16 bits, la référence à une fonction, les ID et adresses de fin de plage, les refus, les échanges GDTF et MVR, le catalogue rechargé et le parcours en fenêtre masquée. Aucun appareil physique ni lecteur tiers ne participe à ces essais.
