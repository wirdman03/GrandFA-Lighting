# Frise de timecode

Ouvrir **Vues → Frise de timecode…**. La fenêtre lit les repères de cues et les courbes de niveau. Chaque ligne correspond à une séquence. Les déplacements, le zoom et les aperçus restent locaux. La frise ne démarre pas la lecture et ne recale pas le spectacle.

## Trouver un passage

- **Piste** filtre une séquence. Saisir `0` pour les réunir. **Depuis** inclut les points situés exactement à l’heure choisie. Cliquer sur **Lire** après un changement de filtre. Les éditions sont suspendues tant que la page affichée ne correspond pas à la demande.
- **Retour** et **Suite** parcourent les pages de 256 points. L’ordre est chronologique puis croissant par numéro de piste. À égalité sur une piste, la cue précède le niveau.
- **−** et **+** changent le zoom autour du curseur d’édition s’il est visible. **Avant** et **Après** déplacent la fenêtre d’une demi-largeur. **Cadrer** montre tous les points de la page. On peut aussi glisser le fond de la frise.
- La molette parcourt les pistes. Avec **Ctrl**, elle zoome autour du pointeur. Avec **Maj**, elle déplace la frise dans le temps.
- La ligne bleue en tirets indique le curseur d’édition. La ligne rose et son triangle indiquent la dernière position reçue du lecteur. **Tête** copie cette position au curseur d’édition. Un clic sur une zone vide place le curseur et reprend le numéro de la piste touchée.
- **Suivre** interroge le transport jusqu’à quatre fois par seconde et recadre la frise quand la tête sort du champ. Un déplacement manuel du cadrage ou un zoom arrête le suivi. Pendant un aperçu, le cadrage reste sous le contrôle de l’opérateur. Le suivi n’extrapole pas la position en cas de perte de référence.

La [conduite du timecode](timecode.md) conserve ses propres commandes de lecture et de recherche. Avec le suivi désactivé, l’heure du lecteur est un instantané du dernier relevé.

## Créer une cue ou un point de niveau

1. Indiquer un **Instant** en millisecondes, en minutes et secondes ou en heures, minutes et secondes. Les écritures `65450`, `01:05.450` et `00:01:05,450` désignent le même instant. La précision est la milliseconde.
2. Choisir la piste dans la zone d’édition. Pour **Cue**, saisir son numéro dans une séquence existante. Pour **Niveau**, saisir un pourcentage entre 0 et 100, avec trois décimales au plus. On peut aussi entrer un code exact de `#0` à `#65535`. Le pourcentage affiché conserve la valeur sur 16 bits après conversion.
3. Choisir **Ajouter…** puis vérifier le tableau de l’aperçu. Pour changer un point, le sélectionner, corriger les champs et choisir **Modifier…**. Une cue et un niveau peuvent coexister à la même milliseconde sur une piste. Un deuxième point du même type y serait refusé.

Les drapeaux ambre désignent les cues. Les cercles verts règlent la courbe qui multiplie le fader manuel. Le moteur interpole les niveaux en ligne droite et arrondit le résultat à l’entier le plus proche. Avant le premier point, le gain vaut 100 %. Après le dernier, il conserve la dernière valeur. Les segments en pointillés indiquent ces maintiens. À une limite de page ou de filtre, la frise ne prolonge pas une courbe dont le voisin manque. À l’arrêt du transport, le gain temporel est neutralisé.

## Déplacer et quantifier une sélection

Cliquer sur un point ou sur sa ligne dans le tableau. Le tableau permet de distinguer des instants trop proches à l’écran. Le mode **+ Groupe** ajoute ou retire des points par appui. Le désactiver avant de faire glisser le groupe. Le numéro de piste à gauche sélectionne tous ses points présents sur la page. **Tous** et **Aucun** s’appliquent également à cette page.

| Geste ou bouton | Résultat proposé |
| --- | --- |
| Glisser un point horizontalement | Déplacer toute la sélection en conservant les écarts. |
| Glisser un niveau seul verticalement | Modifier aussi sa valeur. Les champs permettent un réglage plus précis. |
| **Décaler…** | Ajouter l’écart signé à tous les instants, par exemple `-125` ou `+00:00:01.250`. |
| **Au curseur…** | Amener le premier instant sélectionné au curseur, en conservant les autres écarts. |
| **Quantifier…** | Rapprocher chaque point du multiple du pas le plus proche, depuis zéro. À mi-distance, choisir le multiple suivant. |
| **Retirer…** | Retirer tous les points sélectionnés. Les cues elles-mêmes restent dans les séquences. |

## Relire le lot et appliquer

Les croix rouges et les lignes **−** indiquent les retraits. Les losanges bleus et les lignes **+** indiquent les nouvelles valeurs. Toucher une ligne de l’aperçu ramène la frise sur la piste et l’instant concernés. Les modifications de niveau peuvent agir immédiatement sur les sorties si le transport est actif, y compris en pause.

**Appliquer le lot** vérifie à nouveau la page et la révision du spectacle. Le moteur valide tous les retraits puis les insertions, y compris les collisions avec les points hors page. Un refus conserve le contenu initial. En cas de réussite, une seule annulation dans l’historique retrouve la situation précédente. Le fichier de sauvegarde manuelle change seulement lors de l’enregistrement du spectacle.

**Annuler** ou **Échap** abandonne l’aperçu avant l’envoi. Un changement de spectacle ou de révision, une perte de connexion, un rappel d’espace ou un délai de deux minutes impose une nouvelle vérification. Après envoi, aucun ordre n’est rejoué automatiquement. Si la sauvegarde automatique échoue après application, vérifier le lot relu et enregistrer le spectacle avant de quitter.

Un lot accepte au plus 128 opérations et une ligne de moins de 4 000 octets. Déplacer un point demande généralement un retrait et un ajout. La longueur des heures et des identifiants peut réduire la taille du groupe accepté. Réduire alors la sélection après avoir contrôlé les éventuelles dépendances entre points.

## Vérification

Le test `tests/timeline_ui.py` utilise Tk masqué, des réponses simulées et le moteur optimisé dans un dossier de répétition temporaire. Il vérifie les 65 536 conversions de niveau, les coordonnées et le zoom aux limites du temps, les gestes, les collisions, les révisions périmées, les réponses tardives et les pages de pistes. Le scénario moteur contrôle les octets de deux gradateurs 16 bits, l’annulation d’un décalage groupé, le rétablissement et une collision située hors de la page courante. Ces essais restent internes à Lanterne et n’ouvrent aucune sortie physique.
