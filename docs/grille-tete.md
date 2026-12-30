# Programmer quelques pixels d’un appareil M5

Dans **Programmeur → Grille de sélection et groupes → Cellules…**, utiliser le parcours **Sélection** pour replacer les seuls pixels actifs, dans leur ordre actuel. La tête commune sert d’ancre. Pour régler ses propres canaux, sélectionner son ID directement dans le programmeur.

## Trois numéros à distinguer

L’exemple reprend la [tête 41 et ses trois pixels](gdtf-tete-pixels.md). La sélection du programmeur contient 44 puis 42. Dans **Cellules…**, choisir l’ancre 41, le filtre **DIM**, le plan **XY**, deux pas de 250 mm, la tolérance 0 et le parcours **Sélection**.

| ID | Rôle | Bloc M5 | Rang du pixel | Ordre actif | Case XY |
|---:|---|---:|---:|---:|---|
| 41 | Tête commune | 1 | — | — | Aucune |
| 42 | Ouest | 2 | 1 | 2 | 0, 0 |
| 43 | Est 2 | 3 | 2 | — | 5, 0 libre |
| 44 | Est 1 | 4 | 3 | 1 | 3, 0 |

- **Ordre** indique le rang dans la sélection proposée. Le dégradé par ordre commence ici par l’ID 44.
- **Rang** compte les pixels depuis 1, avant filtre et avant sélection, par numéro de départ puis dans l’ordre XML de ce départ. Il reste stable après réadressage.
- **Bloc** dans le détail compte aussi la tête au premier rang. L’ID du pixel correspond à l’ancre plus son rang de pixel. Les adresses des canaux peuvent suivre un autre ordre.

La commande préparée est `GRID MAP 44:3:0:0 42:0:0:0`. Confirmer remplace la grille active et remet la répartition sur **Ordre**. Cette édition se défait en une fois. Une case vide ne sélectionne aucun voisin. Si les cases sont plus petites qu’un pixel d’écran, employer **Gros plan** ou la liste **Cellules retenues**.

## Filtres, départs et rappels

**Sélection** calcule les positions de tous les pixels compatibles avant de retirer les absents. Les cases manquantes restent libres, y compris au bord. Avec **Inverser H**, le pixel 44 passe en X = 2 et le 42 en X = 5. Une collision sur le plan complet reste bloquante. Dans ce cas, essayer **Ordre du fichier** pour le plan.

Un ID incompatible, absent, répété ou de tête bloque le parcours **Sélection**. La commande ordinaire `SELECT 44 42 44` du moteur normalise déjà les doublons en gardant la première occurrence. La grille lira donc 44 puis 42. À la différence de **Sélection**, les parcours **Fichier**, **Lignes** et **Serpentin** reprennent tous les pixels compatibles des ancres retenues, toujours sans leur tête. Vérifier le parcours en rouvrant la fenêtre.

**RVB** exige R, G et B sur chaque pixel retenu. **DIM** admet le gradateur virtuel d’un pixel additif. **PAN** ne retient que les pixels ayant leur propre canal de panoramique. La présence de PAN sur la tête seule ne suffit pas. Un dégradé sur un attribut absent de l’un des ID est refusé en entier par le moteur. Appliquer un dégradé en direct peut changer la lumière. Le programmeur aveugle conserve ses propres valeurs et sa propre sélection.

Mémoriser la grille dans un groupe puis sauvegarder le spectacle pour la retrouver. Le [déplacement du patch](grille-repatch.md) doit inclure la tête et tous les pixels des différents départs, même ceux qui restent hors sélection. Un changement de révision pendant la confirmation impose une nouvelle lecture. Le pupitre contrôle aussi les départs non retenus de chaque matrice choisie. Un changement d’ordre à coordonnées identiques efface les marques locales. La grille ne crée aucun lien CELL et ne modifie aucune adresse.

## Témoins de la régression

Le scénario du pupitre applique les dégradés DIM de 4 660 à 48 879, R de 32 896 à 65 535, G de 9 029 à 43 981 et B de 65 244 à 291. Les valeurs de la tête et du pixel 43 avaient été programmées séparément.

| ID | Adresse initiale | Après échange | Octets hexadécimaux |
|---:|---|---|---|
| 41 | 3.500 | 9.500 | `34 80 00 12` |
| 42 | 3.506 | 9.506 | `EF FF BE AB CD 23 01` |
| 43 | 9.506 | 3.506 | `21 40 43 33 44 66 55` |
| 44 | 9.498 | 3.498 | `34 80 12 23 45 DC FE` |

Les autres canaux valent zéro. Le banc vérifie les deux univers complets au même instant sur le témoin privé pendant la lecture, puis après déplacement et après rechargement et rappel du groupe 27. Le contrôle indépendant du moteur compare aussi les aperçus des cues après annulation et rétablissement.

Depuis une copie de test avec le moteur local dans `target/release`, exécuter les commandes suivantes.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp"
python3 -B tests/grille_tete.py -v
```

Pour cibler un seul volet, ajouter `Projection`, `PrivateEngine` ou `Desktop` au nom du script. Les fenêtres Tk restent masquées et les scénarios utilisent uniquement des données synthétiques.
