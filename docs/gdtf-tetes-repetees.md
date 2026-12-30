# Têtes répétées avec leurs propres commandes GDTF

Une rampe à deux têtes peut changer de fonction à gauche sans modifier la tête de droite. Chaque tête porte ses propres canaux et reçoit un ID avant ses pixels. Un bloc commun éventuel conserve un ID distinct. Les conditions se lisent dans le catalogue local, à partir des valeurs de la tête choisie.

## Contrôler une tête

1. Ouvre **Importer un patch GDTF ou MVR**. Vérifie le nombre de **têtes répétées M2**, de pixels et d’ID. Compare l’empreinte avec le plan DMX du constructeur avant de confirmer.
2. Demande la préparation des plages du catalogue. Dans **Plages GDTF**, relis les noms de blocs et les adresses, puis confirme **Lier…**. Un nom seul désigne ici la tête. Le chemin **Nord / B** désigne son pixel B.
3. Sélectionne **Nord** et son canal dépendant, par exemple GOBO. Saisis le code du maître et celui du canal, puis utilise **Localiser**. Compare avec **Capture**. Les deux codes viennent d’une seule trame locale. Refais la lecture sur **Sud** pour consulter son propre maître.
4. Le sélecteur interdit de modifier le maître ou le dépendant isolément. Une recherche ne prépare aucune valeur. Les attributs indépendants restent accessibles selon les règles habituelles du programmeur. **Retirer…** depuis un bloc dissocie, après confirmation, la fiche de tout l’appareil et conserve le patch.

## Préparer une paire locale

Après association, sélectionne la tête dans le programmeur. Dans l’exemple ci-dessous, choisis `41.1` pour Nord ou `41.4` pour Sud. Sélectionne les deux pour leur appliquer les mêmes codes. Dans **Plages GDTF**, choisis l’un des ID sélectionnés et le canal **GOBO**, puis saisis les deux codes. Les champs partent vides. Utilise **Localiser**, puis **Préparer la paire…**. Vérifie **Têtes répétées M2**, les ID et le mode direct ou aveugle avant de confirmer. Une annulation restaure les deux valeurs sur toute la sélection.

Le maître doit être indépendant et commander ce seul dépendant sur la même tête. Pour un maître partagé ou une cascade sur cette tête, ouvre [Canaux liés…](gdtf-ensemble.md#têtes-répétées-m2-m4-et-m5). Le commun placé au-dessus des têtes reste en lecture seule pour ces opérations. Pour une [paire locale à un pixel](gdtf-pixels-conditionnels.md#préparer-la-paire-sur-les-pixels), sélectionne les pixels séparément, même s’ils portent les mêmes noms de canaux. Les têtes sélectionnées doivent partager le même mode et le même profil local complet. Le sélecteur contrôle aussi les emplacements des pixels. Après un changement de sélection, de patch, de catalogue ou de dossier, relis le patch dans le bon spectacle avant de préparer à nouveau la paire.

## Exemple de câblage vérifié

L’appareil commence à l’adresse 485. Le mode déclare Nord avant Sud et B avant A. Les décalages des têtes sont 15 et 1. Ceux des pixels valent 7 et 1. Le canal COLOR de chaque tête utilise ses octets locaux 14 puis 12, GOBO occupe le 13. Les numéros des octets doubles suivent l’ordre grossier puis fin.

| ID | Sélection | Bloc | COLOR ou rouge | GOBO ou vert | Bleu |
|---:|---|---|---|---:|---:|
| 41 | `41.1` | Nord | 512 puis 510 | 511 | — |
| 42 | `41.2` | Nord / B | 507 puis 505 | 506 | 509 |
| 43 | `41.3` | Nord / A | 501 puis 499 | 500 | 503 |
| 44 | `41.4` | Sud | 498 puis 496 | 497 | — |
| 45 | `41.5` | Sud / B | 493 puis 491 | 492 | 495 |
| 46 | `41.6` | Sud / A | 487 puis 485 | 486 | 489 |

Pour COLOR de Nord, le premier octet vaut 485 + (15 − 1) + (14 − 1) = 512. Pour le rouge de Nord / B, le calcul donne 485 + (15 − 1) + (7 − 1) + (3 − 1) = 507. L’octet 508 reste réservé dans le profil. L’adresse du premier ID peut donc être supérieure à l’adresse de base.

Avec les deux GOBO à 128, COLOR à 32 767 sur Nord et à 32 768 sur Sud donne **Fixe** au nord et **Mobile** au sud. Inverser les deux codes inverse les fonctions. Le rang suit le parcours du fichier. Sans commun, les sélections `41` et `41.1` visent ici la même tête. Avec un commun, l’ancre seule vise le commun et son premier enfant reste au rang 1.

## Périmètre de lecture

Les références visent les racines du type GDTF. Leurs breaks fournissent les décalages et remplacent la valeur `Overwrite`. Les fonctions peuvent désigner un canal ou une fonction comme maître. [GDTF 1.2, tables 48, 49, 58 et 60](https://gdtf-share.com/help/developers/gdtf_1_2/file-format-definition/index.html)

La spécification ne détaille pas toutes les combinaisons imbriquées. Lanterne applique sa [convention M2](gdtf-cells.md) en cumulant les décalages diminués de un à chaque niveau. Cette lecture des conditions s’applique au sous-ensemble suivant.

- Un départ DMX. La racine `Geometry` contient des références vers un même modèle de tête `Geometry`, répété au moins deux fois. Chaque tête contient une ou plusieurs références vers une seule feuille `Beam` ou `Geometry`. Chaque référence précise `DMXBreak="1"` et son `DMXOffset`.
- Les éventuels canaux communs appartiennent à la racine sur le break 1. Les commandes de tête et les canaux de pixel portent `Overwrite`. Le pixel possède un gradateur ou une couleur additive. Les attributs physiques du commun, de la tête et du pixel sont distincts. Les deux copies d’un même modèle reprennent les mêmes attributs.
- Au moins une fonction conditionnelle. Le maître et le canal dépendant appartiennent au même modèle de tête, au [même pixel](gdtf-pixels-conditionnels.md) ou tous deux au commun. Les [règles de couverture des plages](gdtf-conditions.md) s’appliquent à chaque modèle séparément. Le lecteur refuse les maîtres croisés, les relations, les macros et les noms de chemins ambigus.
- Les modèles réutilisés et la racine porteuse d’un commun ont une pose neutre. Les poses statiques des références se composent jusqu’aux pixels. PAN et TILT peuvent porter des codes bruts. Aucune articulation animée, liaison optique ou atténuation entre une tête et ses pixels n’est déduite.
- La totalité du patch tient dans 512 octets, sans superposition des intervalles. Les trous internes sont réservés. Le catalogue revérifie les profils, les noms et l’ordre des pixels ainsi que leurs décalages par rapport à chaque tête.
- Pour les branches sans commandes locales, voir les [modules passifs](gdtf-modules-conditionnels.md). Pour les têtes communes à plusieurs départs, voir [M5](gdtf-commun-departs.md). Pour les [têtes répétées sur plusieurs départs](gdtf-tetes-departs.md), le catalogue v3 est nécessaire.

## Échange et compatibilité

Le journal conserve les placements M2 et les valeurs des cues. Les exports génériques GDTF et MVR conservent les blocs, les adresses relatives et les poses en aplatissant l’arbre. Ils ne transportent pas les conditions du catalogue. Garde le GDTF constructeur et le catalogue pour retrouver les fonctions.

Le format du catalogue reste inchangé. Un lecteur antérieur à la prise en charge des têtes répétées conditionnelles peut refuser le catalogue entier dès qu’il contient une telle fiche. Vérifie la version des autres postes avant de partager ce catalogue.

Le banc synthétique contrôle les 512 octets de deux cues dans le moteur privé, puis la restitution après réimport MVR. Il vérifie aussi une matrice de 508 pixels, les refus, les annulations et la capture en fenêtre masquée. Il ne qualifie aucun appareil ni lecteur tiers. Le parcours `python3 -B tests/gdtf_pair_repeated.py -v` vérifie aussi les paires M2, M4 et M5, la conservation des pixels, les refus, l’aveugle et le rechargement du spectacle.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo build --release --offline --locked -j 2
python3 -B tests/gdtf_repeated_heads.py -v
```
