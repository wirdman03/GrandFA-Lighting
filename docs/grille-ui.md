# Grille de sélection du pupitre

Ouvrir **Programmeur → Grille de sélection et groupes** ou le bouton **Grille**. Cette fenêtre organise les appareils dans le programmeur direct ou aveugle indiqué en haut. Elle utilise des coordonnées logiques. Le plan de feu et les positions MVR restent indépendants.

## Sélectionner et implanter

1. Saisir des ID séparés par des espaces, par exemple `7 2 12-16`. Une plage peut être descendante. **Choisir**, **Ajouter**, **Retirer**, **Tout** et **Vider** changent la sélection du programmeur et la replacent sur une ligne. **Vider** retire la sélection en conservant les niveaux déjà programmés.
2. Pour une mise en grille immédiate, saisir la largeur **L**, puis éventuellement la hauteur **H**, et choisir **Ranger**. La hauteur définit le nombre de rangées par plan Z. Laisser cette case vide pour rester sur un plan.
3. Les cases indiquent l’ID, puis le numéro d’ordre et la valeur prévue du dégradé. À petite échelle, la valeur seule reste sous l’ID. Une case libre porte un point. Les coordonnées X progressent vers la droite et Y vers le bas.
4. Marquer un appareil puis cliquer sur une case libre ou le glisser. Pour déplacer plusieurs appareils ensemble, utiliser **Multi** ou Maj. Le dernier ID marqué sert d’ancre. Les écarts entre appareils sont conservés. Deux marques permettent aussi de permuter les positions. **Effacer les marques** ne change pas la sélection du programmeur.
5. Utiliser les boutons de plan Z, les barres de défilement et **A− / A+** pour naviguer. **Z occupé** rejoint le prochain plan contenant des appareils. Les champs X, Y, Z acceptent de −65 535 à 65 535 avec un écart maximal de 65 535 sur chaque axe. Voir [Franchir zéro](grille-signee.md). **Aller** montre cette zone. **Déplacer** y place l’ancre. En **Vue 3D**, **Vue ↻** tourne la représentation. Cliquer sur un appareil pour revenir à son plan. Au-delà de 100 appareils, les repères 3D perdent leur étiquette pour alléger la vue.
6. Les déplacements et permutations de deux marques restent locaux. **Annuler le tracé** les abandonne. **Valider les positions** transmet une seule opération `GRID MAP` qui réinitialise la répartition sur Ordre. Les collisions sont refusées. Le tracé local et la vue 3D acceptent au plus 1 024 ID. Pour un parc plus grand, utiliser **Pivoter** ou **Translater**. La vue XY dessine seulement les cases visibles.

## Pivoter et translater

Les deux dernières lignes sous la grille s’appliquent directement au programmeur. Après un tracé local, le valider ou l’annuler avant d’utiliser ces commandes.

1. Choisir **Cible**. **Toute la grille** agit sur tous les ID sélectionnés, même si certains sont marqués. **Marques** exige au moins une marque. **Groupe choisi** reprend les ID du numéro saisi en haut dans **Groupe**. Rester sur la grille courante, sans cliquer sur **Voir** ni sur **Rappeler**. Tous les membres de ce groupe doivent être sélectionnés.
2. Pour une rotation, choisir l’axe et l’angle puis **Pivoter**. Le rectangle qui contient les appareils ciblés garde ses coordonnées minimales. Un quart de tour échange ses deux dimensions perpendiculaires à l’axe. En vue XY, **Z +90°** tourne dans le sens des aiguilles d’une montre. La rotation remet la répartition sur Ordre.
3. Pour une translation, saisir les déplacements signés **ΔX**, **ΔY**, **ΔZ** puis **Translater**. Par exemple, 0, 0, 1 déplace les appareils d’un plan vers le haut en Z. Les écarts vont de −65 535 à 65 535. La translation conserve la répartition.

La cible concerne uniquement ces deux boutons. Tous les appareils ciblés changent simultanément de position, en conservant leur ordre. Un dépassement de la grille, une collision finale ou une répartition devenue impossible annule toute l’opération. La commande reste courte pour une grille entière ou un groupe, jusqu’à 65 535 appareils. Les suites de marques sont comprimées en plages. Si la liste de marques reste trop longue pour une édition de 60 000 octets, utiliser un groupe mémorisé.

**Pivoter** et **Translater** conservent les marques après confirmation du moteur et suivent la position de l’ancre. Une modification de géométrie concurrente, un changement de programmeur ou un rechargement invalide les marques. Ces actions laissent les groupes mémorisés et les valeurs déjà programmées en place.

## Parcourir par blocs

**Parcourir** change immédiatement l’ordre des appareils par rangée, colonne, profondeur, serpentin ou inversion. Avec **Du centre** ou **Des bords**, le champ **Bloc** placé à côté devient actif. Il donne le nombre d’ID qui restent ensemble dans le parcours. Un dernier bloc incomplet conserve ses membres. Par exemple, avec les ID de 1 à 8 et des blocs de deux, **Du centre** donne 3 4 · 5 6 · 1 2 · 7 8. Repartir du parcours de départ pour comparer avec **Des bords**.

**Mélanger** utilise une graine entière de 0 à 4 294 967 295 pour rendre le résultat reproductible. **Transformer** applique directement un miroir ou une permutation d’axes. L’échange de deux axes remet la répartition sur Ordre.

## Groupes

Les boutons G affichent le numéro et l’effectif des deux premiers groupes. Les autres numéros sont disponibles dans la liste **Groupe**. Un bouton G ou **Voir** ouvre une consultation seule. **Ma sélection** quitte la consultation sans rappel. **Rappeler** remplace la sélection active par le groupe, avec ses positions, son ordre et sa répartition.

**Mémoriser** enregistre la sélection courante. Pour un numéro déjà pris, la commande attend un second appui sur **Remplacer**. Un groupe peut être référencé par des recettes ou des inhibiteurs. Vérifier l’effet du remplacement sur ces usages.

## Préparer un dégradé

Choisir l’ordre ou un axe. Dans **Répartition**, **Bloc** regroupe les positions qui partagent une valeur. Il est indépendant du bloc de parcours.

- Laisser **Groupes** vide pour utiliser toute la largeur. Saisir un nombre de blocs pour répéter un motif. Le nombre de groupes ne peut pas dépasser le nombre de blocs disponibles. Cette option ne crée aucun groupe mémorisé.
- **Décalage** indique le départ du motif en blocs, entre −65 535 et 65 535. Avec trois groupes et un décalage de −1, les rangs se répètent dans l’ordre 2, 0, 1.
- **Ailes** replie le motif en aller-retour. **Inverser** permute les extrémités.

La bande colorée affiche les niveaux prévus dans l’ordre de sélection, avec échantillonnage si la liste dépasse la largeur disponible. Les valeurs sont calculées sur 16 bits avant master et calibration. Les trous gardent leur rang sur un axe. Le mode Ordre les ignore. [Règles de répartition et de phase](grille.md).

**Répartir** enregistre la répartition sans réécrire les niveaux. Choisir l’attribut puis les deux valeurs de 0 à 65 535. **Appliquer le dégradé** transmet `SET … THRU …` au programmeur affiché. En direct, cette dernière opération peut modifier la lumière. Une répartition en attente, une saisie incorrecte ou une consultation de groupe verrouille l’application.

Par exemple, quatre ID à X = 0, 1, 3 et 4, avec deux ailes sur X et un bloc de 1, donnent les valeurs 0, 32 768, 32 768 et 0 pour un dégradé de 0 à 65 535. La place centrale libre conserve le maximum.

## Contrôle du dialogue

L’ouverture envoie uniquement `GRIDVIEW 0 <numéro>`. La consultation envoie `GRIDVIEW <groupe> <numéro>`. Chaque réponse doit porter le numéro de sa demande. La vue vérifie aussi la révision, les comptes, les ID, les positions, l’étendue et les rangs avant de permettre l’édition. Une réponse manquante après trois secondes ou une déconnexion invalide la vue. **Actualiser** relit l’état sans répéter une écriture.

Les modifications passent par `GRIDEDIT <révision> <commande>`. La fenêtre reconstruit les commandes à partir de champs typés. Le moteur refuse une édition si le spectacle a changé depuis la lecture. Les notifications successives sont regroupées avant relecture. Une modification externe invalide un déplacement local non confirmé. La fermeture abandonne le tracé local et annule les rappels de la fenêtre. Les commandes de lecture et les préfixes d’interface ne figurent pas dans le journal.

## Vérification

Après compilation optimisée, `python3 -B tests/gridview.py` utilise un spectacle fictif sur le volume de travail et des fenêtres Tk masquées. La variable `LANTERNE_GRID_EXE` permet de viser un exécutable de test distinct.

Le scénario avec le moteur couvre 1 026 appareils, dont un tracé de 1 024 ID. Il vérifie les rotations sur trois axes, les translations par marques et par groupe, les parcours, les niveaux DMX du témoin privé, l’aveugle, la sauvegarde, les annulations et une course entre éditions. Les doubles simulent une perte de liaison et des réponses incomplètes ou périmées. Ils vérifient aussi la lecture de 65 535 ID, le défilement et la compression des marques. Définir `LANTERNE_GRID_TIMINGS=1` pour afficher le temps de traitement de cette réponse synthétique.

Les dimensions demandées par Tk sont contrôlées à 920 × 610 et 920 × 720 pixels, y compris avec des coordonnées à cinq chiffres et un avertissement. La manipulation sur écran tactile physique reste à vérifier.
