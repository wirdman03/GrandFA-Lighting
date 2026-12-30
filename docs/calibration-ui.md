# Étalonner un projecteur et ses cellules

Ouvrir **Projecteurs → Calibration et cellules…**. Saisir un ID patché, choisir un attribut et cliquer sur **Lire les réglages**. La touche Entrée dans le champ ID lance aussi cette lecture. L’ouverture et le rappel d’un espace laissent le spectacle intact.

Le bouton **Copier…** donne accès à la [copie vers 32 appareils](calibration-lots-ui.md). Une confirmation applique les réglages à la prochaine trame, y compris en mode aveugle. Un changement du spectacle depuis une autre fiche impose un nouvel aperçu.

## Préparer une courbe

Les deux axes vont de 0 à 65 535. L’entrée est en abscisse et la sortie en ordonnée. Le trait doré suit les points de la courbe. Le trait vert intègre aussi les deux bornes préparées à droite.

1. Saisir une entrée et une sortie puis choisir **Ajouter**. Les flèches au-dessus du graphe permettent de parcourir même les points très rapprochés.
2. Faire glisser un point ou saisir ses nouvelles coordonnées et choisir **Modifier**. Échap annule le glissement en cours ou la saisie des coordonnées. **Retirer** supprime le point intermédiaire sélectionné.
3. Cliquer ailleurs dans le graphe ou saisir le niveau dans **Sonde**. La sonde indique la sortie de courbe, la sortie avec bornes et ses encodages possibles sur un octet ou sur deux octets de poids fort et fin.
4. Choisir **Appliquer la courbe**. Pour revenir à une réponse linéaire, choisir **Préparer une droite** puis appliquer. Les bornes se règlent séparément avec leur propre bouton **Appliquer**.

La ligne **En préparation** indique les sections modifiées localement. La sonde combine la courbe et les bornes préparées. Le spectacle ne reçoit que la section appliquée. Pour vérifier la trame du moteur, consulter le moniteur DMX. La sonde suppose une entrée déjà mélangée et pondérée par les masters. Le réglage d’un DIM virtuel intervient sur les couleurs avant leur encodage.

Exemple sur DIM avec les points intermédiaires `100 → 0` et `300 → 1000`, les extrémités d’origine et les bornes 0 et 32 768. Pour une entrée de 200, la courbe donne 500 et les bornes ramènent le résultat à 250. On obtient 1 sur un canal 8 bits, ou un octet fort de 0 et un octet fin de 250.

La courbe accepte 2 à 32 points, extrémités incluses. Les entrées vont strictement de 0 à 65 535. Pour DIM, la courbe commence au noir, elle ne redescend jamais et la première borne reste à zéro. Les autres attributs permettent aussi une inversion des bornes.

## Repos, cellules et groupes

**Repos** définit la valeur avant correction quand aucune source ne détient l’attribut. **Réinitialiser** rétablit le repos par défaut. Le moteur réserve le réglage du DIM et des couleurs additives. Un DIM virtuel est au maximum par défaut.

**Rattacher** fait du projecteur lu une cellule de l’ID saisi dans **Parent**. **Détacher** retire son parent actuel. Les deux appareils doivent disposer d’un DIM. Le moteur empêche les cycles et limite une branche à huit liens. Les enfants directs sont consultables dans le champ voisin.

**Inhibition de groupe** agit sur **tout le groupe choisi**. Les limites des groupes de l’appareil sont disponibles dans le menu. La plus basse intervient dans le calcul d’intensité. Régler une limite à 65 535 pour la libérer.

## Grand master

**Un projecteur exempté peut rester allumé avec le grand master à zéro.** L’exemption peut augmenter immédiatement son intensité. Il faut confirmer l’avertissement puis retaper l’ID exact du projecteur. Les liens de parenté et les limites de groupe continuent de s’appliquer. **Rétablir le grand master** retire l’exemption. Contrôler aussi ce réglage après une annulation ou un chargement qui rétablit un ancien état.

## Synchronisation et contrôles

Chaque lecture `INSPECT` porte un numéro. Seule la réponse attendue pour l’ID et l’attribut choisis actualise la vue. Chaque modification utilise `CALIBEDIT` avec la révision lue, puis relit le résultat. Si le spectacle a changé, relire avant de décider quoi appliquer. La relecture de la même cible propose de conserver ou d’abandonner les saisies locales. Aucune écriture refusée ou sans réponse n’est renvoyée automatiquement. Les saisies en préparation restent en mémoire de la fenêtre. Seuls les réglages appliqués entrent dans l’historique et les sauvegardes.

Le parcours masqué vérifie les 65 536 entrées de la courbe de référence des essais Rust, les octets DMX du moteur isolé, la protection des brouillons, les conflits de révision, l’annulation et le rechargement. Aucun appareil physique n’est sollicité. Voir aussi les [personnalités et règles de correction](personnalites.md).
