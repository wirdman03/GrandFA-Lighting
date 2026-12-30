# Éditer les phasers dans le pupitre

Le panneau **Phaser Editor** prépare un [cycle de 2 à 64 pas](phaser.md)
pour la sélection du programmeur. Deux brouillons indépendants restent
en mémoire, l’un pour un attribut, l’autre pour PAN et TILT. Les fenêtres
du même pupitre partagent ces brouillons. **Test** lance un aperçu local.
**Appliquer** modifie le programmeur. **Store** enregistre une case après confirmation.

## Essai en 1D

1. Sélectionne les appareils et ouvre **1D**. Garde DIM ou choisis un autre
   attribut. Règle le numéro du motif, puis touche **Lire**. La lecture
   indique si le numéro est libre et conserve ton dessin.
2. Pour reprendre un motif existant, touche **Charger**. Pour en créer un,
   choisis **Formes** puis **Sinus**. Sur un petit panneau, ouvre **Outils**
   et parcours les pages avec les flèches.
3. Déplace un carré jaune pour changer la valeur d’un pas. Pour saisir le
   code exact au clavier du panneau, touche sa valeur. **Relever** copie au
   pas courant la valeur absolue du premier ID dans le programmeur, y compris
   en aveugle. Ce prélèvement ponctuel est disponible pour DIM, PAN, TILT,
   R, G, B et ZOOM lorsque la valeur existe.
4. Touche **360°** ou **Tour de 360°** après lecture. Sur quatre rangs
   consécutifs et une phase de départ de 0°, l’écart de 90° donne 0°, 90°,
   180° et 270°. Ouvre **Cibles** pour parcourir tous les ID et leurs rangs.
5. Lance **Test**. Si le résultat convient, touche **Revoir**. Contrôle le
   mode direct ou aveugle, les numéros de motifs, les cibles et les éventuels
   remplacements. **Annuler** abandonne la revue. **Appliquer** publie le lot
   après un dernier contrôle.

**Revoir** vise la sélection entière, y compris les appareils hors page et
dans d’autres univers. Le pupitre contrôle les attributs disponibles sur
la page. Le moteur valide l’ensemble avant d’accepter le lot.

## Dessiner un mouvement

En **2D**, réserve deux numéros distincts, un pour PAN et un pour TILT.
L’axe horizontal règle PAN, l’axe vertical TILT. Sur un panneau large,
les deux courbes de droite modifient les coordonnées du même tracé.
Choisis une forme ou place les points à la main. **Insérer** ajoute un pas
en touchant le fond. **Ovale** et **Huit** proposent chacun 16 segments.
Les pointillés orange représentent une coupure sans trajet intermédiaire.

## Pas, courbes et temps

- Les flèches encadrent la barre des pas. **+** insère une valeur
  intermédiaire. **−** enlève le pas courant. **Dupliquer** répète un pas.
  **Table** ouvre les lignes chiffrées. Choisis la ligne puis sa valeur.
- **Fixe** et **Fondu** sont en millisecondes. Le fondu mène au pas suivant.
  Le dernier revient au premier. **Fades** ou **Transitions** montre la
  progression de chaque pas. Déplace le carré horizontalement pour répartir
  maintien et fondu à durée constante. La saisie en pourcentage arrondit
  le temps à la milliseconde. 0 % donne une coupure, 100 % un fondu complet.
- **Tous** étend les changements de valeur au clavier, de durée de pas,
  de transition et de courbe à tous les pas. Le déplacement graphique
  reprend un seul pas. Le réglage du tour redimensionne le cycle entier.
- Les carrés pleins indiquent ABS de 0 à 65 535. Les carrés creux indiquent
  REL de −65 535 à 65 535. Le changement de couche convertit l’échelle du
  brouillon et peut arrondir d’une unité. La [couche relative](cycles-relatifs.md)
  s’ajoute à la base de chaque appareil. Le graphe montre le décalage seul.
- L’écart s’ajoute pour chaque rang de la [grille](grille.md), modulo 360°.
  Blocs, ailes et trous sont conservés. Le tour automatique arrondit l’écart
  au degré entier. Au-delà de 360 rangs, choisis un écart manuel.
- **Test** suit une origine de temps locale. Les croix montrent au plus les
  huit premiers ID lus ou un rang de référence sans sélection. Une horloge
  SYNC reprend la vitesse lue, sinon l’aperçu tourne à 100 %. Le test
  n’affiche ni la position du timecode ni les valeurs finales du direct.

## Annuler et contrôler

**Undo** et **Redo** dans le panneau concernent uniquement le brouillon.
Un glissé compte pour une modification. Relâcher loin du graphe ou changer
de vue abandonne le geste. Fermer le logiciel efface les brouillons.

Un numéro conserve sa couche. Remplacer une définition peut affecter
immédiatement les lectures qui l’utilisent. En aveugle, prends un numéro
libre ou conserve les pas existants. La revue expire après 30 secondes.
Une nouvelle sélection, une autre révision ou une reconnexion imposent
une nouvelle revue. Le lot complet est limité à 4 096 octets.

Après l’accusé du moteur, le panneau relit les motifs et la grille. En 2D
il contrôle aussi les affectations. En 1D, l’affectation est confirmée par
l’accusé du lot. Une seule annulation du **spectacle** retire ce lot s’il
est toujours la dernière opération. Si l’accusé manque ou si la liaison
tombe, vérifie le spectacle avant de recommencer. Aucun renvoi automatique.
