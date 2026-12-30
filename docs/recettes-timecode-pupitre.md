# Recettes et timecode dans les vues de conduite

Sur une [grille de fenêtres](vues-console.md), ouvrir **Add Window**, puis **Recipes** dans **Common** ou **Timecode Viewer** dans **Tools**. Les deux panneaux peuvent aussi rester visibles sur des [écrans séparés](ecrans-detaches.md) pendant la conduite. Chaque fenêtre suit la séquence consultée sur son propre écran.

## Consulter une recette depuis la feuille de séquence

1. Dans **Sequence Sheet**, activer **Show Recipes**. Sur une feuille plus étroite, ouvrir **•••** puis **Show Recipes**. Si la hauteur disponible est insuffisante, la recette prend la place de la table avec un bouton pour y revenir.
2. Toucher une cue. Quand les recettes sont affichées, ce geste choisit la cue à examiner et laisse la ligne de commande intacte. Quand les recettes sont masquées, il prépare un `Goto` qui reste à exécuter.
3. **Suivi** utilise la cue active, ou une première cue disponible si la séquence est arrêtée. **Manuel** garde la cue consultée. Toucher cette commande pour repasser en suivi. Le bandeau de cues permet aussi de changer de page sans déclencher la séquence.
4. Chaque ligne met en regard le groupe, le preset, l’attribut, la couche et le décalage signé. **Aperçu** montre le résultat du calcul. **Retour** retrouve la liste de départ.
5. **Éditer** ouvre l’[éditeur de recettes](recettes-ui.md) sur la cue vérifiée. Une saisie en cours sur une autre cue reste intacte. Terminer ou annuler cette édition avant de changer de cible.

Les panneaux d’un même écran utilisent un lecteur de recettes commun. La vue de séquence et le panneau séparé peuvent donc montrer la même cue. Les modifications du spectacle passent par l’éditeur détaillé. L’ouverture de l’aperçu n’exécute aucun calcul de mise à jour du spectacle.

| Simulation | Effet annoncé en cas d’application dans l’éditeur |
| --- | --- |
| Fusion | Figer les valeurs issues des recettes et garder les valeurs manuelles. |
| Remplacement | Figer les valeurs issues des recettes et effacer les saisies de la cue, y compris celles hors du groupe. |
| Auto | Recalculer lors du prochain départ et conserver les saisies. |

Un aperçu peut inclure des valeurs conservées, des saisies qui seraient retirées, des conflits de cible et des calculs disparus. Les pages contiennent au plus 128 lignes. Au changement de moteur ou de révision, les données périmées sont retirées. Si la lecture est refusée, utiliser **Relire** avant de demander l’édition.

## Examiner la frise

- **Timeline** affiche les pistes par séquence. Les traits bleus repèrent les cues. Les points verts représentent les niveaux. Un segment entre deux niveaux décrit les points connus sur la page.
- **Text** liste les événements par heure, séquence et valeur ou cue. **Both** place cette table à droite de la frise. En dessous de 595 pixels de largeur, les deux vues simples restent disponibles. La sélection est commune aux deux présentations.
- **Tracks** bascule entre la séquence de cet écran et toutes les pistes. **Fit** cadre la page temporelle. **−** et **+** changent le zoom. **Follow** fait défiler la frise avec la position relue. Déplacer le cadrage ne déplace pas le transport.
- **Setup** ouvre la [frise détaillée](timeline-ui.md) pour les opérations d’édition.

Les lectures portent sur 256 événements par page. Le trait de lecture indique la dernière position reçue. Il peut avancer par pas, avec au plus quatre demandes par seconde et aucune extrapolation entre deux réponses. Il s’efface après 1,25 seconde sans mesure fraîche. Une réponse révélant une révision plus récente suspend l’affichage de la page en attendant le pupitre. Après deux refus, **Relire** permet de reprendre.

## Portée et contrôles

Les rubriques [Cue Recipes](https://help.malighting.com/grandMA3/2.5/HTML/cue_recipe.html), affichée en version 2.4 lors de la consultation, et [Timecode Viewer](https://help.malighting.com/grandMA3/2.5/HTML/timecode_viewer.html), en version 2.5, documentent le masque de la feuille et les trois présentations temporelles. Lanterne applique ses propres règles de calcul par cue. Les recettes par partie et l’édition directe de chaque cellule du masque restent hors de ce panneau.

`surface_recipes` et `surface_timeline` contrôlent les réponses, les limites de pages et le dessin. `surface_displays` ouvre les deux lecteurs et leurs éditeurs avec le même moteur privé. Les contrôles incluent un ticket devenu périmé avant le toucher, la conservation d’une saisie et le refus des ordres de transport dans la voie réservée aux lectures.
