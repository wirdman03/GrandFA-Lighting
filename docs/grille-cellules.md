# Sélectionner les cellules de plusieurs appareils

## Au clavier du pupitre

Une adresse de la forme `1.2` désigne la deuxième cellule de la matrice dont le premier identifiant est 1. Le point sépare les deux numéros entiers. `1.10` désigne la dixième cellule, distincte de `1.1`. Les identifiants entiers restent utilisables. L’ordre des cellules provient des données de la matrice et peut différer de celui des adresses DMX.

- `Fixture 1.2` sélectionne une cellule. `Fixture 1.1 Thru 1.4 At 0 Thru 100` étale le niveau sur quatre cellules en une seule opération annulable.
- `1.4 Thru 1.1 - 1.2` garde les rangs 4, 3 et 1 dans cet ordre. `AutoCreate Selection At Group 5 /All` conserve cet ordre dans un nouveau groupe.
- Les deux bornes de la plage doivent indiquer la même matrice. Pour passer d’une matrice à l’autre, utiliser `+`. Les doublons entre un alias et son identifiant physique sont éliminés en gardant le premier.
- Les modes matriciels M2, M4 et M5 sont reconnus. Un bloc commun ou une tête garde son identifiant entier. La première cellule peut être l’ancre si elle porte aussi le premier pixel. Les départs indépendants M3, un lien manuel de gradateur et une simple suite d’identifiants ne suffisent pas à définir les rangs. Les hiérarchies à plusieurs points restent à développer.

Ce parcours reprend la [sélection de sous-appareils](https://help.malighting.com/grandMA3/2.5/HTML/operate_select_fixtures.html). Les essais du moteur et du pupitre couvrent les adresses permutées, les changements d’univers, l’annulation, le rétablissement et le rechargement.

## Avec la grille

**Programmeur → Grille de sélection et groupes… → Cellules…** prépare une grille de pixels à partir des [matrices GDTF ou MVR](gdtf-cells.md) déjà importées. On peut par exemple construire un seul mur logique à partir de barres appartenant à plusieurs univers.

**Sélectionner…** remplace la sélection du programmeur indiqué en haut, direct ou aveugle. Cette opération remet la répartition sur **Ordre** et s’annule en une fois. Elle laisse les niveaux, la lecture, les groupes mémorisés, le patch et les poses de la scène intacts. Pour travailler ensuite sur les niveaux, retourner dans la [grille de sélection](grille-ui.md).

## Construire une grille

1. Revenir à **Ma sélection** si un groupe est en consultation. Terminer ou annuler les déplacements locaux de la grille. Cliquer sur **Cellules…** et attendre la fin de la lecture du patch.
2. Dans **Appareils**, choisir une ou plusieurs lignes, puis **Prendre**. **Ajouter** complète la liste sans répéter les ancres déjà présentes. Les flèches changent de page par lots de 96 appareils. On peut aussi saisir les ID d’ancre dans l’ordre voulu, par exemple `301, 101, 201`. **Toutes** reprend l’ensemble par ID croissant.
3. Choisir le **Filtre**. Le réglage initial reprend l’attribut de dégradé de la grille. **DIM** admet les gradateurs physiques et les gradateurs virtuels des profils additifs. **RVB** exige rouge, vert et bleu sur chaque bloc et **RVBW** exige aussi le blanc. **Tous** inclut même les blocs de mouvement d’un panneau. Un appareil sans aucun bloc compatible bloque la proposition et son ancre est signalée.
4. Choisir le **Plan** et saisir les deux pas et la tolérance en millimètres. **Estimer** propose des pas à contrôler. Si la géométrie ne permet pas de séparer les cellules, essayer un autre plan ou **Ordre du fichier**.
5. Régler les inversions, le nombre d’appareils par rangée, l’écart en cases et le parcours. Cliquer sur **Aperçu**. Entrée dans le champ **Ancres** prépare aussi l’aperçu.
6. Dans **Cellules retenues**, vérifier les ID, les rangs et les coordonnées. Un clic sur la grille ou la liste relie les deux vues. Le bandeau du bas indique le bloc, son adresse de départ, son rang XML, sa position locale en mm et les attributs disponibles. **Gros plan** et les barres de défilement aident à examiner un mur dense ou très étendu. **Ensemble** revient au cadrage global.
7. Cliquer sur **Sélectionner…** puis confirmer après avoir vérifié les ancres, le nombre d’ID et le programmeur visé. **Non** est le choix par défaut. Avant validation, **Annuler**, Échap ou la fermeture de la fenêtre abandonnent la proposition sans édition.

### Exemple de deux barres de trois pixels

Les ID 101 et 201 portent les commandes communes. Les pixels des deux barres sont déclarés de gauche à droite, aux abscisses locales 0, 100 et 200 mm. Prendre les ancres `101, 201`, le plan **XY**, des pas de 100 mm, une tolérance de 1 mm, un appareil par rangée, un écart de 0 et le parcours **Serpentin**.

| Y | X = 0 | X = 1 | X = 2 | Ordre de sélection |
|---|---:|---:|---:|---|
| 0 | 102 | 103 | 104 | 102 → 103 → 104 |
| 1 | 202 | 203 | 204 | 204 → 203 → 202 |

Le parcours inverse le sens de sélection de la seconde rangée. Les positions des cellules restent identiques. Cocher **Inverser H** retournerait la position des pixels de chaque barre.

## Repères et adresses

L’ancre est le premier ID de l’appareil. Le tableau donne son univers et le début physique de la matrice, qui peut différer de l’adresse du commun. Si le bloc commun existe, son rang XML vaut 0 et il est toujours exclu. Sans commun, le premier enfant porte lui-même l’ID d’ancre et peut être retenu.

**Sélection en cours** retrouve les ancres des ID matriciels du programmeur dans leur ordre de première apparition, même si un seul enfant de chaque appareil est sélectionné. Ces ancres sont proposées dès la fin de la lecture. Les parcours Lignes, Serpentin et Fichier considèrent **tous les enfants** compatibles. Choisir le [parcours Sélection](grille-repatch.md) pour conserver uniquement les ID actifs, dans leur ordre initial, sans rapprocher les cases. Les appareils simples et les liens `CELL` créés manuellement ne fournissent pas les coordonnées des matrices M2 ou M4.

La position provient de l’origine du bloc dans le repère interne de l’appareil, après composition des transformations statiques de ses modules GDTF. La vue ignore la pose mondiale du MVR ainsi que les déplacements de projecteurs dans le plan de feu. Aucun angle mobile n’est simulé. L’adresse d’un bloc vaut la base de son propre départ plus son décalage d’origine moins un. La grille regroupe tous les départs d’une matrice M4 sous une ancre commune. Une ligne de détail indique le départ du pixel et son adresse. L’ordre des adresses peut donc différer de celui du fichier.

## Projections et parcours

La proposition doit contenir entre 1 et 1 024 ID après filtrage, chacun sur une case distincte de coordonnées 0 à 65 535. L’aperçu dessine uniquement les cases occupées et les rectangles des appareils. Une sélection, des positions et un ordre déjà identiques avec répartition par défaut ne nécessitent aucune édition.

## Lecture et protection des changements

La fenêtre utilise les lectures paginées `SCENEGET` du patch. Chaque page doit avoir le numéro de sa demande et la même révision que la grille. Un bloc manquant, un décalage incohérent, un chevauchement de canaux ou une pose locale non finie interrompent la lecture. Chaque page a un délai de sept secondes. En cas de changement du spectacle ou de reconnexion, utiliser **Actualiser** dans la grille puis **Relire les matrices** dans les cellules.

Un changement des réglages retire l’aperçu. La confirmation vérifie à nouveau la session, la grille, la proposition et l’intégralité de la commande avant l’envoi unique de `GRIDEDIT révision GRID MAP id:x:y:0 …` par la grille. Le moteur contrôle la révision à l’application. Une réponse tardive, un rappel d’espace ou une déconnexion ne déclenchent aucune sélection. Une fois la commande envoyée, vérifier la grille après relecture en cas de doute sur sa réponse. Le pupitre ne réexpédie jamais l’écriture de lui-même.

## Vérification sans appareil

Depuis les sources, exécuter `TMPDIR="$PWD/.tmp" python3 -B tests/grid_cells.py -v`. Les essais utilisent des archives synthétiques en mémoire, des fenêtres Tk masquées et des réponses de moteur simulées. Ils couvrent notamment l’aller-retour des matrices imbriquées, les projections, les filtres, le lot de 1 024 cellules, les réponses décalées entre pages, le remplacement du moteur et les interruptions pendant la confirmation.

Après `cargo build --offline --locked --release`, lancer aussi `TMPDIR="$PWD/.tmp" python3 -B tests/grid_cells_live.py -v`. Les quatre scénarios raccordent le pupitre masqué au moteur en dossier temporaire. Deux blocs de quatre pixels donnent dans l’ordre du parcours les codes d’intensité 0, 36, 73, 109, 146, 182, 219 et 255. Les deux lignes communes restent à 255. Le banc vérifie l’historique, le rappel du groupe après chargement, la concurrence d’une autre sélection, la fermeture pendant une lecture et l’indépendance du mode aveugle.
