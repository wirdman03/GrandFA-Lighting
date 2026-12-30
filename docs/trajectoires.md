# Dessiner une trajectoire PAN et TILT

Ouvrir **Vues → Trajectoires Pan / Tilt**. La fenêtre consulte les motifs 1 et 2 ainsi que la grille du programmeur actif. Elle propose une ellipse locale, y compris si ces numéros sont déjà pris. Vérifier la mention **DIRECT** ou **AVEUGLE** et le nombre d’appareils en haut de la fenêtre.

**L’aperçu reste local.** Seule la confirmation d’une proposition transmet une édition. En direct, les projecteurs peuvent se déplacer dès son application. Le remplacement d’un motif partagé change aussi les mouvements de toutes les lectures qui l’utilisent.

## Préparer un mouvement

1. Sélectionner dans le programmeur des appareils qui disposent chacun de PAN et de TILT. Pour préparer une cue en aveugle, choisir d’abord le programmeur aveugle. Les deux programmeurs possèdent des sélections distinctes.
2. Choisir deux numéros de motif différents, entre 1 et 65 535. **Relire motifs et grille** actualise la comparaison sans écraser les champs. Le type d’un motif existant reste fixe.
3. Choisir une forme, une couche et un sens. Régler les centres, les amplitudes et le temps d’un tour. L’amplitude mesure la distance du centre au maximum sur un axe. Pour construire le parcours position par position, ouvrir **Points libres…**.
4. Régler la phase initiale et l’écart par rang. Déplacer la **Sonde** pour contrôler la trajectoire aux instants voulus. **Plage entière** permet de juger sa taille et sa position dans la plage de commande. **Cadrer** revient au détail.
5. Vérifier les deux lignes de comparaison. **Préparer…** indique la destination et signale les remplacements. **Confirmer** relit les deux motifs et la grille avant de transmettre l’ensemble. **Annuler** ou Échap abandonne la proposition tant qu’aucun ordre n’est parti.
6. Après l’accord du moteur, la fenêtre relit les deux définitions et la grille. Une seule annulation du spectacle retire le lot complet. Une nouvelle lecture du panneau permet de vérifier cet état.

En **aveugle**, utiliser des numéros libres ou des pas rigoureusement identiques à ceux déjà enregistrés. L’éditeur et le moteur bloquent le remplacement d’un motif existant dans ce mode. Les nouveaux motifs rejoignent la bibliothèque commune et l’affectation travaille dans le programmeur aveugle.

**Reprendre les pas** copie dans le brouillon les centres, les amplitudes, la couche et la durée de deux motifs compatibles. Le calcul doit reproduire tous les pas à l’identique. Les deux axes demandent des demi-cosinus sans maintien, des maxima en tête et un même temps de tour. **Rétablir la saisie** retrouve le brouillon précédent jusqu’à la prochaine modification des paramètres ou relecture. Les phases de départ, le sens, l’écart et l’horloge appartiennent aux affectations. Les contrôler avant toute application. Deux axes à deux pas peuvent décrire plusieurs formes selon leur déphasage.

## Tracer une boucle de points

**Points libres…** ouvre un brouillon indépendant. À la première ouverture, un carré reprend la couche choisie. Ensuite, la fenêtre retrouve le dernier tracé gardé localement. **Carré absolu** et **Carré relatif** donnent chacun un nouveau point de départ. Ils remplacent le brouillon dans cette fenêtre et cette opération peut être annulée.

1. Sélectionner un point sur le dessin ou dans la liste. Déplacer le point dans la grille puis relâcher. Un geste interrompu ou relâché hors des limites ne déplace rien. **Cadrer** agrandit le tracé. Revenir à **Plage entière** pour atteindre des positions éloignées. Utiliser la liste pour distinguer les points superposés.
2. Pour un placement exact, saisir PAN et TILT. En absolu, chaque axe accepte 0 à 65 535. En relatif, saisir une correction entre −65 535 et +65 535. Le résultat dépend de la base propre à chaque appareil. Pour enregistrer la ligne dans le brouillon, choisir **Valider le point** ou presser Entrée dans une case numérique. **Rétablir les champs** efface la saisie en cours.
3. Le **Maintien** conserve la position, puis le **Fondu** conduit au point suivant. Les deux durées sont en millisecondes. La dernière ligne revient à la première. Un fondu nul après un maintien provoque un saut de consigne, indiqué en pointillés si la position change. La lyre peut alors traverser rapidement une zone imprévue. Contrôler les limites physiques avant toute application en direct.
4. **Insérer** crée un point au milieu du segment suivant. **Ajouter au clic** permet de le placer sur la grille. Les deux gestes reprennent les durées et la courbe du point sélectionné, ce qui allonge le tour. **Retirer** supprime le point et ses temps. Les flèches déplacent une ligne avec ses temps. **Inverser** garde le premier point et les maintiens à leurs positions, retourne le parcours et échange les accélérations et les décélérations. L’inversion est refusée si une ligne n’aurait plus de durée.
5. **Au point** place la sonde au début de la ligne. Le cercle bleu donne la position calculée à la milliseconde indiquée. La sonde de cette fenêtre part du point 1 à 100 %, sans phase ni écart de rang. Une même courbe pondère PAN et TILT. Le segment reste droit et la courbe règle la progression. Les coordonnées sont des codes de commande, indépendants de l’implantation et de la cinématique réelles.
6. **Annuler** et **Rétablir** parcourent jusqu’à 64 modifications locales. La croix, **Échap** et **Fermer sans garder** écartent les changements de la fenêtre. **Garder le tracé** le reporte dans Trajectoires et ne lance aucune lecture ni programmation.

La boucle compte **2 à 64 points**. Chaque ligne dure au moins 1 ms. Le tour ne peut pas dépasser 4 294 967 295 ms. Les courbes linéaire, accélérée, décélérée, lissée et sinusoïdale utilisent le [calcul des cycles](cycles-ui.md). Les durées, les courbes, la couche, la phase, l’écart et l’horloge sont communs aux axes. Les boutons de vitesse de la forme sont indisponibles. Modifier les durées dans la liste pour changer le temps du tour.

De retour dans Trajectoires, vérifier les minimums et maximums affichés, la couche, les numéros de motif et les positions par rang. Régler la phase commune, l’écart et l’horloge. La liste **Forme** permet de revenir aux formes intégrées et de retrouver **Points libres** tant que Trajectoires reste ouverte. Le brouillon n’est pas sauvegardé sur disque.

[**Reprendre la paire**](relecture-trajectoires.md) récupère les points de deux motifs de même couche dont les pas ont les mêmes durées et courbes. Si tous les appareils sélectionnés partagent une affectation cohérente sur les deux axes, la relecture récupère aussi la phase, l’écart par rang et l’horloge. Si les affectations sont absentes, seuls les points sont repris après avertissement. Une affectation partielle, des horloges incompatibles ou des phases différentes entre les axes empêchent la reprise. Pour une ellipse déphasée, choisir sa forme géométrique et **Reprendre les pas**.

La copie est locale et annulable. **Garder le tracé** reporte aussi les réglages récupérés. Pour changer les numéros de motifs, fermer le brouillon et choisir **Relire motifs et grille**. Le pupitre relit les affectations et les rangs avant de transmettre la modification confirmée.

### Vérification locale sans projecteur

Partir du carré absolu, retirer un point et saisir les trois lignes suivantes. Aucun envoi n’est nécessaire.

| Point | PAN | TILT | Maintien (ms) | Fondu (ms) | Courbe |
| ---: | ---: | ---: | ---: | ---: | --- |
| 1 | 21 000 | 32 000 | 200 | 400 | Linéaire |
| 2 | 41 000 | 32 000 | 0 | 500 | Sinusoïdal |
| 3 | 41 000 | 42 000 | 100 | 0 | Linéaire |

Le tour fait 1 200 ms. La sonde indique PAN 31 000 et TILT 32 000 à 400 ms, puis PAN 41 000 et TILT 37 000 à 850 ms. À 1 199 ms, elle est au troisième point. À 1 200 ms, elle revient au premier. Vérifier le segment de retour en pointillés, puis fermer sans garder.

## Choisir les axes

Le tracé utilise des codes de commande. PAN augmente vers la droite et TILT vers le haut, avec une échelle identique pour les deux axes. Le centre est marqué d’une croix et une flèche indique le sens du parcours. La projection physique dépend de la lyre, de son implantation et de la calibration.

| Forme | PAN | TILT | Sens inversé |
| --- | --- | --- | --- |
| Ellipse | Deux pas | Deux pas décalés de 90° | Décalage de −90° |
| Anneau | Deux pas | Même amplitude, décalage de 90° | Décalage de −90° |
| Aller-retour | Deux pas | Deux pas en phase | Départ décalé de 180° sur les deux axes |
| Huit | Deux pas | Quatre pas, deux oscillations par tour, décalage de 45° | Décalage de −45° |
| Déphasage libre | Deux pas | Deux pas avec le décalage choisi | Signe du décalage inversé |

Les degrés expriment une **phase sur le tour complet**, indépendamment des angles mécaniques du projecteur. Sur un huit, un décalage de 45° du tour représente un quart d’oscillation TILT. Pour déplacer un seul axe, choisir **Aller-retour** ou **Déphasage libre** et donner une amplitude nulle à l’autre. Son cycle restera fixé au centre indiqué.

- En **absolu**, centre moins amplitude et centre plus amplitude doivent tenir entre 0 et 65 535.
- En **relatif**, les deux bornes doivent tenir entre −65 535 et +65 535. La sonde montre les corrections avant addition à la base individuelle. La somme est limitée à la plage de sortie. Voir [les cycles relatifs](cycles-relatifs.md).
- Lors du passage d’une couche à l’autre, un centre à la valeur par défaut passe de 32 768 à 0 ou inversement. Contrôler les deux champs. Le panneau signale les dépassements et indique l’amplitude maximale possible.
- Le moteur reçoit les extrêmes de chaque axe avec un fondu `SINE` jusqu’au suivant. Aucun maintien ne s’intercale. Les deux derniers fondus rejoignent le début de leur motif. Le temps du tour est pair, de 2 à 4 294 967 294 ms, ou multiple de 4 pour le huit, de 4 à 4 294 967 292 ms.

## Lire les rangs et les temps

La [grille du programmeur](grille-ui.md) fixe les rangs. L’aperçu prend en compte l’ordre, les coordonnées, les blocs, les ailes, le cycle de répartition, l’inversion et les décalages. Sur chaque ligne du tableau, le premier ID du rang peut être suivi du nombre d’appareils supplémentaires qui partagent ses valeurs. Les colonnes **P° / T°** décrivent les phases initiales et les deux dernières colonnes la position calculée à la sonde.

- Pour le rang affiché `r`, les deux axes avancent de `(r − 1) × écart` degrés, modulo 360. Les champs de phase, décalage et écart acceptent 0 à 359°. Un écart de 270° équivaut à un retard de 90°.
- **Répartir** divise un tour par le plus grand rang affichable de la sélection, trous compris. L’écart est arrondi au degré entier. Un rang donne zéro. Au-delà de 360 rangs, l’éditeur propose 1° par rang, avec des superpositions.
- **Suite** et **Retour** parcourent les rangs par pages de six. Les repères de couleur correspondent aux lignes de la page. Plusieurs positions identiques apparaissent en cercles concentriques. Sans sélection vérifiée, quatre rangs fictifs servent d’exemple et l’application reste indisponible.
- Les boutons **÷ 2** et **× 2** modifient la vitesse du mouvement en doublant ou en divisant par deux sa durée nominale. Ils laissent intacte la vitesse des autres cycles.
- **FREE** emploie l’origine de l’affectation en direct ou du départ dans une cue. **TC** suit le timecode. **SYNC1** à **SYNC16** suivent la vitesse commune du groupe. Pour la régler, ouvrir [Édition de cycle](cycles-ui.md). Une vitesse nulle conserve la position acquise dans le moteur.
- La sonde part d’une origine théorique à zéro avec une vitesse constante. Elle utilise le dernier pourcentage lu pour SYNC, ou 100 % à titre indicatif si cette information manque. En cas de gel, elle affiche les positions à cette origine. Elle ne consulte ni la phase en cours du groupe ni la position actuelle du timecode. Le tracé complet reste visible.
- Une transition effective de moins de 25 ms peut tomber entre deux trames à 40 Hz. L’aperçu ne prévoit pas les fondus de cue, le mélange des sources, les limites de vitesse mécanique ou les calibrations de sortie.

## Comprendre la confirmation

La proposition expire après 30 secondes. Une modification des paramètres, une perte de focus de la fenêtre, un arrêt général ou un changement de liaison l’annule. Un changement de révision, du mode aveugle, des rangs, de l’ordre de la sélection, des pas ou des vitesses entre les consultations bloque l’envoi. Le moteur contrôle ensuite la révision et la compatibilité des deux axes sur toute la sélection avant de publier.

Après six secondes sans réponse, vérifier le spectacle et relire l’état. Une perte de réponse après transmission laisse le résultat incertain. Ne pas soumettre une seconde fois à l’aveugle. Si la sauvegarde automatique a échoué après application, contrôler la copie sur disque et effectuer une sauvegarde manuelle. Fermer la fenêtre abandonne les saisies locales. Un ordre déjà transmis continue son traitement.

Une édition contient deux définitions `PATTERN` puis les deux affectations `CYCLE`, sans modification de `SPEED` et sans `GO`. Le tracé libre emploie `PATTERNEDIT révision MOTION requête POINTS` suivi de ces quatre instructions limitées ensemble à 4 096 octets ASCII. Le moteur vérifie la chronologie commune et les protections du mode aveugle avant de publier la paire dans une seule entrée de journal. Le journal conserve les cycles usuels. Après réouverture, les deux numéros permettent de reprendre leurs pas compatibles.

## Exercice sur spectacle d’essai sans matériel

Partir d’un dossier vide avec les sorties externes fermées. Créer quatre projecteurs virtuels, passer en aveugle puis les sélectionner.

~~~text
PATCHSET 1:1:1:WASH 2:1:13:WASH 3:1:25:WASH 4:1:37:WASH
BLIND ON
SELECT 1 2 3 4
~~~

1. Ouvrir la vue, ou relire si elle était ouverte. Vérifier **AVEUGLE**, quatre appareils et les motifs libres 1 et 2.
2. Garder l’ellipse absolue, les centres à 32 768, les amplitudes 16 384 et 8 192, la phase à 0°, l’écart à 90°, le tour à 4 000 ms et l’horloge FREE.
3. Comparer les coordonnées ci-dessous. À 1 000 ms, le premier appareil rejoint la position initiale du deuxième.
4. Préparer puis annuler. Les deux numéros restent libres. Préparer de nouveau et confirmer. La relecture doit alors indiquer deux motifs identiques au brouillon.
5. Modifier une amplitude. L’application en aveugle doit être bloquée. Reprendre les pas pour retrouver la définition. Une seule commande `UNDO`, puis une relecture, doit libérer les deux motifs. Aucun GO n’est nécessaire.

| Rang | PAN à 0 ms | TILT à 0 ms | PAN à 1 000 ms | TILT à 1 000 ms |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 49 152 | 32 768 | 32 768 | 24 576 |
| 2 | 32 768 | 24 576 | 16 384 | 32 768 |
| 3 | 16 384 | 32 768 | 32 768 | 40 960 |
| 4 | 32 768 | 40 960 | 49 152 | 32 768 |

Le banc Tk masqué utilise un double du moteur. Il compare les positions aux fonctions trigonométriques indépendantes, vérifie les bornes et les commandes produites, puis simule les confirmations, les réponses périmées, les interruptions et la fermeture.

Les essais des points libres couvrent les cinq interpolations, les gestes, l’historique et les thèmes Tk disponibles. Le banc moteur compare les coordonnées à des trames DMX de réplique isolée et contrôle la sauvegarde, l’annulation, les refus et l’identité des deux motifs relus.
