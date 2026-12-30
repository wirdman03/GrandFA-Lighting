# Reprendre une revue de recettes quand le groupe change

**Relis les membres et les liens des deux cues avant de confirmer un nouveau lot.**
Remplacer l’appareil 5 par le 3 dans le groupe 7 conserve ici tous les compteurs.
L’univers 1 donne aussi les mêmes 512 octets pour les deux propositions.
Seul l’univers 2 révèle quel appareil recevra le nouveau réglage.

## Reproduire le conflit

Le banc reprend le
[spectacle à trois séquences](recette-concurrente.md) et lui ajoute un cinquième
appareil. Lancer depuis les sources avec Python 3.10 ou plus récent, sans
optimisation. Le moteur de même version doit se trouver dans `target/release`.
L’option `--engine chemin` permet de le choisir.

```sh
python3 -X utf8 -B tests/recipe_group_race.py
```

Chaque scénario utilise un dossier temporaire sous `.tmp`, des tubes privés
et les témoins internes du moteur sur `127.0.0.1`. Aucun appareil ou serveur
de plateau n’est nécessaire. Deux opérateurs sont simulés sur le même maître.
Le test adresse une seule écriture au rédacteur, sans attendre les réponses
entre les demandes. Il impose les deux ordres d’arrivée pour la grille
(`GRIDEDIT`) puis pour le pupitre (`SURFEDIT`).

1. Les liens figés de 7:2.5 et 7:4.125 visent encore 1 et 2. L’opérateur de
   grille prépare sa sélection 2 et 3 avant la revue. Le groupe contient 2 et 5.
2. À la révision 55, l’opérateur des recettes révise les deux cues dans l’ordre
   4.125 puis 2.5. La 4.125 hérite de DIM absolu et relatif depuis 2.5 et
   porte PAN. Sur l’appareil 2, la saisie manuelle de 12 315 masque un lien
   absolu. La correction relative reste active.
3. L’autre opérateur enregistre le groupe 7 à cette même révision. Le résultat
   dépend de l’ordre de traitement.

| Première demande appliquée | Refus attendu | Reprise |
|---|---|---|
| Groupe 2 et 3 | La première simulation de l’univers 1 est lisible. La nouvelle demande sur l’univers 2 et la confirmation du lot sont périmées. | Annuler puis rétablir le changement de groupe. L’ancien ticket reste inutilisable. Relire les liens figés sur 1 et 2. |
| Fusion sur 2 et 5 | La mémorisation de groupe porte une révision dépassée. | Un GO restitue 2 et 5. Relire la sélection et le groupe puis valider la modification du groupe. Les liens figés restent sur 2 et 5. |

Dans les deux cas, la tentative de confirmation avec un ancien ticket et la
révision actuelle échoue. Ce refus consomme aussi la [revue courante](recettes-lots.md).
Il faut relire les informations et préparer un nouveau lot. Une seule
opération `BATCH` remplace alors les liens des deux cues. Les pistes déjà
lancées restent en place jusqu’au GO suivant.

## Vérifier les sorties et la reprise

Les extraits ci-dessous correspondent au mélange des trois séquences après
leur départ. La [simulation du lot](recettes-fondu.md) mesure séparément
la séquence 7 sur une copie. Les deux comparaisons portent sur les trames
entières de chaque univers.

| Liens en lecture | U1 1–2 et 509–512 | U2 1–4 | U2 505–508 | U2 512 |
|---|---|---|---|---|
| 1 et 2 | `3d33 b332f43d` | `48d400d6` | `00000000` | `27` |
| 2 et 5 | `3d33 b2d55337` | `48d400d6` | `a732f457` | `27` |
| 2 et 3 | `3d33 b2d55337` | `503300b1` | `00000000` | `27` |

La tête 5 reçoit DIM sur les adresses 508 et 505, puis PAN en 506 et 507.
Après fader et master de lecture, la base DIM de 31 791 reçoit la correction
−2 445. Le grand master donne 22 439 (`57a7`). PAN reste à 13 044 (`32f4`).
Ces attentes découlent du spectacle et d’arrondis sur fractions exactes.

Le banc contrôle les règles, les liens même masqués et leurs origines avec
`RECIPES`, `COOKCHECK`, `COOKPROOF` et `TRACKVIEW`. Il confronte les lectures
réelles à `MIXVIEW`, `PLAYTRACK`, `TRACE` et aux octets affichés. Une annulation
rétablit les deux calculs précédents. La sauvegarde manuelle est prise à ce
moment. Un rétablissement remet le nouveau lot dans la sauvegarde automatique.
Deux moteurs neufs vérifient respectivement `LOAD` et `RESUME`, les journaux
octet par octet, l’arrêt initial et le mélange après trois GO.

Le rôle invité [Édition](collaboration.md) n’autorise pas `STOREGROUP`. Le
registre `COLLAB REQUEST` refuse cet essai et accepte une proposition de
temps. Son aperçu devient périmé dès la première modification. Le transport
TLS, deux machines physiques, une coupure pendant l’écriture et les fondus en
cours restent hors de cette vérification.
