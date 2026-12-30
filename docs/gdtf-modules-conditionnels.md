# Choisir un pixel sous une tête conditionnelle M2

Une tête commune peut desservir plusieurs barres identiques. Chaque barre regroupe les mêmes pixels dans le même ordre. Si elle possède ses propres commandes, consulte les [têtes répétées M2](gdtf-tetes-repetees.md). La tête conserve ses canaux et son ID, chaque pixel a son ID et une barre passive n’en consomme aucun.

1. Dans l’import GDTF ou MVR, vérifie le nombre de modules passifs, de cellules et d’ID. Demande la préparation des plages du catalogue avant de confirmer le patch.
2. Dans **Plages GDTF**, contrôle les lignes de **Mode / bloc**. Pour une matrice, cette colonne indique **Commun** ou le nom de la cellule. Le détail de la ligne montre aussi le mode, le numéro de l’appareil et le rang du pixel.
3. Choisis **Commun**, puis l’attribut dépendant. Utilise [la recherche ou la capture](gdtf-commun-conditionnel.md) pour lire le code du maître et la branche active. Après association de la tête commune, tu peux [préparer la paire](gdtf-conditions.md#préparer-les-deux-valeurs) depuis le dépendant.
4. Pour un pixel, choisis son chemin, par exemple **Nord / B**, puis vérifie l’ID et les adresses affichées dans l’ordre grossier puis fin. **Sélection…** demande confirmation avant de modifier la sélection du programmeur. Les commandes de niveau habituelles restent disponibles sur les pixels compatibles.
5. **Retirer…** depuis un pixel retire, après confirmation, la fiche de l’appareil entier. Le patch et ses ID restent en place.

## Exemple synthétique au dernier canal

La base de l’appareil est 488. L’ordre XML est Nord, Sud pour les deux références de barre, puis B, A dans chaque barre. Les décalages de barre valent 12 et 1. Les décalages de pixel valent 7 et 1. Le rouge occupe les octets locaux 3 et 1, le vert le 2 et le bleu le 5. L’octet 4 reste réservé. Les numéros d’ID suivent le parcours XML même quand les adresses diminuent.

| ID | Bloc | COLOR ou rouge, grossier puis fin | GOBO ou vert | Bleu | Trou interne |
|---:|---|---|---:|---:|---:|
| 41 | Commun | 512 puis 510 | 511 | — | — |
| 42 | Nord / B | 507 puis 505 | 506 | 509 | 508 |
| 43 | Nord / A | 501 puis 499 | 500 | 503 | 502 |
| 44 | Sud / B | 496 puis 494 | 495 | 498 | 497 |
| 45 | Sud / A | 490 puis 488 | 489 | 492 | 491 |

Pour le rouge grossier de Nord / B, on obtient 488 + (12 − 1) + (7 − 1) + (3 − 1) = 507. Le maître COLOR porte les offsets 25 puis 23 de la racine. Avec GOBO fixé à 128, les octets 510 à 512 passent de `FF 80 7F` à `00 80 80`. La fonction passe de Fixe à Mobile au seuil 32 768.

## Domaine de lecture

Les tableaux 48 et 49 définissent la référence vers une géométrie de premier niveau, les breaks et le décalage neutre 1. Les tableaux 58 à 60 décrivent les canaux et le maître des fonctions. [GDTF 1.2, définition officielle](https://gdtf-share.com/help/developers/gdtf_1_2/file-format-definition/index.html)

Le cumul des décalages reprend la [convention de Lanterne pour les références imbriquées](gdtf-cells.md). La spécification ne détaille pas toutes les combinaisons d’imbrication. Compare le tableau d’adresses avec la documentation de l’appareil avant la conduite.

- Tous les canaux communs appartiennent à la racine **Geometry**, sur le break 1. Le maître et le canal dépendant restent ensemble. Les [règles des fonctions conditionnelles](gdtf-conditions.md) restent applicables.
- Un niveau de références intermédiaires est admis. Les barres partagent un modèle **Geometry** sans canal. Leurs références visent un même modèle terminal **Beam** ou **Geometry** avec canaux **Overwrite**. Chaque barre comporte au moins deux pixels. Chaque référence déclare explicitement le break 1 et son décalage.
- Les racines réutilisées ont une position neutre. Les poses statiques des références se composent jusqu’au pixel. Les chemins ambigus, les composants comportant une barre oblique ou des espaces aux extrémités, les repères singuliers, les collisions, les débordements, les conditions sur un pixel et les départs multiples sont refusés.
- À la relecture du catalogue, Lanterne vérifie les chemins, l’ordre des pixels, les profils et les écarts d’adresses entre pixels de chaque barre. Les noms composés et les poses restent dans le journal. L’export générique aplatit l’arbre. Conserve le GDTF original et le catalogue pour les fonctions. Une version antérieure peut refuser ces fiches.

## Contrôle hors ligne

Depuis une copie du projet, lancer le banc suivant avec le moteur privé et les fenêtres Tk masquées.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp"
CARGO_INCREMENTAL=0 cargo build --release --offline --locked -j1
python3 -B tests/gdtf_common_modules.py -v
```

Le test compare les 512 octets de deux cues après sauvegarde et relecture à un plan d’adresses écrit indépendamment de l’importeur. Il couvre aussi les maîtres 8 et 16 bits, l’annulation du patch, le retour par MVR, la sélection des quatre pixels, le retrait de la fiche et une matrice de 508 gradateurs. Aucun matériel ou lecteur tiers n’a été utilisé.
