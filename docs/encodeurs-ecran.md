# Encodeurs de paramètres et de feuille

## Trouver un paramètre

Dans **Fixtures**, appelle un groupe ou sélectionne les projecteurs. **F8** affiche et masque la barre. **F2 → Configure Display → Screen Encoder** réserve les deux roues de droite à la feuille. Quatre emplacements restent disponibles pour les attributs. En désactivant cette option tu retrouves cinq grandes roues. Les configurations enregistrées avec les deux premiers formats gardent les cinq emplacements.

La famille active est soulignée et ses paramètres dépendent du patch. Si une famille occupe plusieurs banques, touche son nom à gauche de **Link** pour passer à la suivante. Le compteur y indique la banque affichée. Une place vide ne commande rien.

- **Screen X** déplace le cadre d’une colonne à l’autre. Un appui passe à la suivante.
- **Screen Y** parcourt les lignes visibles. Un appui ouvre le détail du paramètre ou l’éditeur de la cellule de cue. La rotation seule ne change rien dans le programmeur.
- Maintiens **Maj** ou attends environ 0,36 seconde avant de glisser sur Y. Sur la feuille des appareils, le relâchement sélectionne la plage de lignes. Sur la feuille de séquence, il prépare la plage à renuméroter. Vérifie la proposition avant toute modification. Aucun de ces gestes ne fait de GO.

Un changement de vue, de page, de sélection ou de révision peut annuler le contact. En cas de duplication de la même feuille, la navigation se limite au premier ensemble de cellules visibles. La position du cadre reste propre à la fenêtre. Les autres vues ne sont pas pilotées par ces deux roues.

## Choisir un pas du phaser

Avec **Screen Encoder** actif, ouvre **Phaser Steps**. À droite des couches, les flèches entourent le numéro du pas à éditer. Touche ce numéro pour ouvrir le pavé, saisis le pas voulu et confirme avec **Please**. La plage dépend des mouvements de la banque affichée sur le premier appareil sélectionné. Une étoile signale un numéro au-delà de cette plage.

**All** ouvre une saisie pour tous les pas de la couche **Transition**, **Accel** ou **Decel**. Le raccourci utilise le premier attribut de la banque dont le pas est lisible. Vérifie l’attribut, la couche **Abs** ou **Rel**, le mode **Live** ou **Blind** et la portée de **Link Phaser** dans le pavé. Pour cibler un autre attribut, touche sa roue puis **All** dans le pavé.

Le raccourci du bandeau ouvre un champ vide. Saisis la valeur ou choisis **Off**, puis confirme avec **Please**. Sur un cycle, une valeur commune remplace les exceptions de cette couche. En direct, une confirmation peut modifier le niveau en cours. **Échap** annule la saisie. Après confirmation ou annulation, la prochaine saisie revient au pas numéroté. Pour **Width**, la commande **All Off** du pavé d’un cycle retire toutes les largeurs après confirmation.

À gauche, **Held** indique le pas figé en lecture, **Off** si aucun pas n’est figé et **?** si la lecture attend une réponse. Les flèches et le numéro à droite laissent cet état intact. **Hold Step…** ouvre la grille de [Single Step](pas-programmeur.md). Choisir une position dans cette grille peut immédiatement figer la lumière en direct.

Les flèches sous les titres **Groups**, **Presets** et **Sequences** changent la page commune de ces trois listes. Le titre au-dessus des flèches conserve son accès à l’éditeur. La plage est indiquée dans le titre ou son infobulle.

Le placement du sélecteur reprend le principe de la [barre d’encodeurs du manuel grandMA3 2.5](https://help.malighting.com/grandMA3/2.5/HTML/ws_eb_encoder_toolbar.html). Lanterne limite **All** à la saisie ouverte.

## Régler une couleur

1. Sélectionne des WASH et touche **Color**. Les niveaux correspondent au premier appareil sélectionné. Si la lecture manque ou date de plus de 1,3 seconde, une roue ne part pas d’une valeur supposée.
2. Touche **Link Values** pour passer de **Single** à **Feature**. Touche **R** et valide une valeur avec **Please**. Le même niveau est affecté à chaque composante additive disponible. Un seul **Undo** annule le lot.
3. Repasse en **Single** pour retoucher le blanc. Pour une correction signée, choisis **Relative** et glisse la roue. Maintiens **Maj** ou pars de la couronne pour affiner. Relâcher valide une seule commande. **Off** retire la couche visée.

Les familles liées sont les émetteurs additifs (rouge, vert, bleu, blanc, ambre, lime et ultraviolet), CMY, Pan et Tilt, ou les deux vitesses de position. Un appareil sans l’attribut d’origine fait refuser le lot. Une roue de gobos ou un canal de contrôle ne suit pas la couleur. Dans **Blind**, une sortie physique ne remplace pas un niveau de travail absent.

## Répartir les niveaux avec Align

Dans **F3**, appuie sur **Align** pour passer au mode suivant ou maintiens la touche pour revenir à **Off**. Un glissement depuis le logo Lanterne active les touches secondaires. Dans cette position, **Align** parcourt **Linear**, **Sinus**, **Slow**, **Fast**. Un maintien ramène seulement la courbe à **Linear**. Touche de nouveau le logo pour quitter ce mode. **Grid** reste disponible parmi les touches secondaires.

Le raccourci par défaut **Ctrl+A** fait la même chose avec **ShCuts** activé. Il est pris en compte au relâchement. Dans la ligne de commande, saisis `Align` ou `Al` pour avancer, `Align 0` pour désactiver, `Al 2` ou `Align "<"` pour fixer le premier rang. Les indices 0 à 5 suivent le tableau ci-dessous. Ces réglages restent locaux à cet écran. La touche F3 et la [touche Align du manuel MA 2.5](https://help.malighting.com/grandMA3/2.5/HTML/key_align.html) servent de référence ergonomique.

Pars d’une valeur absolue fixe dans le programmeur sur chaque appareil. Par exemple, sélectionne quatre gradateurs consécutifs, règle-les à 30 000 en **16 Bit**, puis maintiens **Align** dans la barre des encodeurs. Choisis **Linear** et le mode **<**. Règle le premier encodeur à 45 000. Dans l’ordre normal, la feuille donne 30 000, 35 000, 40 000 et 45 000. Un bref appui sur Align passe au mode suivant.

| Mode | Effet du mouvement positif |
| --- | --- |
| Off | Réglage habituel |
| / | La première extrémité baisse et la dernière monte |
| < | Le premier rang reste fixe |
| > | Le dernier rang reste fixe |
| >< | Les rangs centraux montent |
| <> | Les extrémités montent |

La variation est l’écart entre le niveau demandé et le niveau du premier appareil. Le moteur ajoute une fraction de cet écart au niveau propre de chaque appareil. Les [rangs de la grille](grille-setup.md), les espaces, les blocs, les ailes et les inversions comptent. Pour un nombre pair de rangs contigus, les deux rangs centraux partagent l’extrême des modes symétriques. Un seul rang, une répartition constante ou l’absence d’un centre exploitable font refuser le geste. Les valeurs finales restent entre 0 et 65 535.

Le réglage d’un autre attribut termine le mode actif. Activer **Feature** met fin à Align. Réactiver Align revient au réglage individuel. Les valeurs relatives, les références de preset et les effets ne servent pas de point de départ à cette répartition. Une sélection hors page est aussi contrôlée par le moteur.

### Choix de calcul de Lanterne

Pour une part de variation de grandeur `x` entre 0 et 1, les transitions **Linear**, **Sinus**, **Slow** et **Fast** utilisent respectivement `x`, `(1 − cos(πx)) / 2`, `x²` et `x(2 − x)`. Le signe est réappliqué ensuite. Le journal retient la transition et les deux codes de niveau. Le calcul repose sur des coefficients entiers pour répéter la même opération après rechargement.

La disposition et les gestes prennent pour références le [premier écran onPC](https://help.malighting.com/grandMA3/2.5/HTML/qsg_first_view.html), la [barre des encodeurs](https://help.malighting.com/grandMA3/2.5/HTML/ws_encoder_bar.html), les [liens par couche](https://help.malighting.com/grandMA3/2.5/HTML/ws_eb_encoder_toolbar.html) et les [formes Align](https://help.malighting.com/grandMA3/2.5/HTML/operate_align.html) du manuel MA 2.5. Le calcul des coefficients, les arrondis, le délai d’appui et les gardes de validation sont des choix de Lanterne. Une comparaison sortie par sortie sur console reste à faire.
