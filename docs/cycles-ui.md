# Programmer un cycle

Pour composer et vérifier les deux axes d’une lyre ensemble, ouvrir [Trajectoires Pan / Tilt](trajectoires.md). Chaque axe reste ensuite consultable ici sous son propre numéro de motif.

Dans **Vues → Édition de cycle**, l’ouverture consulte le motif 1. Choisir un autre numéro de 1 à 65 535 puis **Lire le motif** ou Entrée. La fenêtre affiche le nombre d’appareils sélectionnés et la révision du spectacle. Un numéro libre propose trois pas d’exemple. L’ouverture, les modèles, les champs, le tracé et la sonde restent sans effet sur le direct.

## Préparer un chenillard à quatre rangs

1. Sélectionner quatre projecteurs avec gradateur dans le programmeur. Vérifier leur ordre et leur [répartition](grille.md).
2. Lire un numéro libre, choisir **Chenillard**, puis vérifier l’attribut DIM. Le modèle prépare un maintien de 250 ms à 65 535 suivi de 750 ms à zéro. Les deux transitions sont instantanées.
3. Observer les quatre courbes. La phase initiale vaut 0° et chaque rang **avance** de 90°. Avec une horloge nominale, la sonde à 0, 250, 500 puis 750 ms donne successivement le plein feu aux rangs 1, 4, 3 puis 2. Pour obtenir l’ordre 1, 2, 3, 4, remplacer l’écart par 270°.
4. Choisir **FREE** puis **Enregistrer et appliquer à la sélection**. Une seule annulation du spectacle retire la définition et l’affectation de ce lot.

**Enregistrer le motif seul** garde la définition sans nouvelle affectation. La modification d’un motif déjà employé peut affecter ses lectures actives. L’éditeur demande confirmation avant de remplacer une définition différente.

## Déplacer une valeur en suivant sa base

Sur un numéro libre, choisir **Relatif**. Le réglage par défaut propose une sinusoïde entre −16 384 et +16 384. Pour conserver une base au centre du mouvement, programmer d’abord une valeur absolue sur le même attribut. Une séquence peut modifier cette base pendant que le cycle tourne. Le [guide des cycles relatifs](cycles-relatifs.md) présente deux séquences indépendantes, une pour la position et l’autre pour la modulation.

Les pas relatifs acceptent les décalages entiers de −65 535 à +65 535. Le tracé montre le décalage avec zéro au milieu. La sonde l’indique avec son signe. Les niveaux de sortie sont écrêtés après l’addition à la base. Les priorités, fondus, masters et calibrations restent applicables. Dans **Valeurs et presets**, une ligne « ± Cycle » indique ce type d’effet. Cliquer dessus pour lire la phase et l’horloge.

Un numéro enregistré garde son type. Pour enregistrer un brouillon d’un autre type, utiliser un numéro libre. Le bouton d’annulation locale retrouve le mode et les pas du geste précédent. Une modification de la définition d’un motif partagé peut toucher le direct, même depuis le programmeur aveugle. La fenêtre demande confirmation avant ce remplacement.

## Ajuster la durée totale

**Durée et largeurs…** permet de [répartir les durées](largeurs.md) en gardant les niveaux, les courbes et les segments instantanés. La comparaison précède l’application au brouillon.

## Régler les pas

Le tableau accepte de 2 à 64 pas. Chaque ligne indique son début dans le motif à vitesse nominale. En mode absolu, régler le niveau de 0 à 65 535 puis les durées entières de maintien et de fondu en millisecondes. La durée de chaque pas doit être positive. Le tour complet est limité à 4 294 967 295 ms.

Le fondu part du niveau de la ligne et rejoint le niveau suivant. Le dernier pas rejoint le premier. Avec un fondu nul, le tracé dessine la coupure à la fin du maintien.

| Courbe | Progression du fondu pour une fraction t entre 0 et 1 |
| --- | --- |
| LIN | Linéaire, t |
| IN | Accélérée, t² |
| OUT | Décélérée, 1 − (1 − t)² |
| EASE | Départ et arrivée adoucis, 3t² − 2t³ |
| SINE | Demi-cosinus, (1 − cos(πt)) / 2 |

**Modifier** remplace la ligne et **Ajouter** insère après elle. Échap abandonne les champs en cours. Dans le tableau, Ctrl+D duplique la ligne et Ctrl+↑ ou Ctrl+↓ la déplacent. **Annuler le dernier geste** remonte les 32 derniers gestes locaux sur les pas et les modèles. L’annulation du pupitre concerne les commandes déjà acceptées par le moteur.

## Lire le tracé

Choisir de un à six rangs, une phase et un écart de 0 à 359°. Pour parcourir le tour, cliquer ou glisser la sonde sur le tracé. Une saisie en millisecondes peut dépasser la durée du tour. La légende affiche l’angle et le niveau entier par rang. Les modèles Triangle, Sinus, Impulsion et Chenillard sont modifiables.

L’aperçu représente les rangs consécutifs d’un motif isolé depuis une origine locale. La grille peut attribuer le même rang à plusieurs appareils. Les autres lectures, les masters, la calibration et l’encodage DMX peuvent modifier la sortie finale. Un pas de moins de 25 ms à la vitesse choisie peut passer entièrement entre deux trames à 40 Hz. Un avertissement apparaît alors au-dessus du tracé.

## Choisir l’horloge

| Horloge | Comportement dans le moteur |
| --- | --- |
| FREE | Départ à la programmation ou au départ de l’attribut dans une cue. |
| TC | Suit la position du [timecode](timecode.md), y compris ses recherches et ses pauses. L’aperçu emploie la vitesse nominale. |
| SYNC1 à SYNC16 | Origine commune au groupe dès sa première affectation ou son premier réglage de vitesse. Les cycles de durées différentes gardent leurs périodes propres. |

La vitesse d’un groupe accepte les pourcentages entiers de 0 à 1 600. À 100 % le temps est nominal, à 200 % le tour dure deux fois moins longtemps. À 0 % le moteur conserve la position atteinte et repart de là au prochain changement. L’aperçu gelé indique les niveaux à son origine locale. Il ne relève pas la phase courante du moteur.

La fenêtre conserve une saisie distincte par groupe. **Appliquer la vitesse** demande confirmation et agit sur tous les cycles du groupe. Cette action est indépendante de l’enregistrement du motif. Le champ peut donc afficher une vitesse en préparation tandis que le texte en dessous indique la dernière vitesse lue.

Avec un groupe SYNC sélectionné, **[Tempo par frappes…](frappe.md)** mesure un temps au clic ou avec la barre d’espace. Frapper au moins quatre fois, choisir le nombre de temps par tour et contrôler la stabilité ainsi que la dérive d’arrondi. **Reporter dans SYNC…** remplit uniquement le champ du groupe choisi. La confirmation par **Appliquer la vitesse** reste nécessaire.

## Relecture et vérification

Une relecture numérotée fournit les pas, la sélection, les seize vitesses et la révision. Une réponse ancienne ou pour un autre motif ne peut pas autoriser une écriture. Si le spectacle change pendant une modification, relire et choisir de conserver les pas locaux ou de les remplacer. Une modification de connexion ou une absence de réponse impose aussi une nouvelle lecture. Aucune commande d’écriture n’est répétée automatiquement.

Le banc tests/pattern_ui.py utilise un spectacle temporaire et des fenêtres masquées. Il vérifie les cinq lois de fondu sur 65 537 positions chacune et compare la sonde aux trames du moteur sur quatre gradateurs 16 bits à seize positions de timecode. Il couvre aussi le gel et la reprise, les seize groupes, 64 pas, les réponses périmées, les brouillons, l’annulation, le rétablissement et le rechargement. Les mesures restent internes au banc, sans projecteur physique.
