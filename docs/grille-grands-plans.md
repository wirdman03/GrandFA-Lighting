# Selection Grid sur de grands plans

Un changement de taille ou d’échelle pendant un appui interrompt ce geste.
Cela vaut pour une case, le lasso, le défilement en cours ou un bouton de la
grille. Les marques existantes et la translation préparée restent visibles
tant que la sélection et sa révision sont valides. Pour déplacer les appareils,
vérifier à nouveau la destination puis toucher **Appliquer**. Si elle est hors
champ, toucher le titre pour la retrouver. **Annuler** retire d’abord l’aperçu,
puis les marques.

Le réglage est local au pupitre. Une fenêtre peut recevoir deux changements de
taille avant son prochain dessin. Auparavant, en revenant aux dimensions de
départ, le bouton et sa zone pouvaient à nouveau correspondre à l’appui. La
grille observe maintenant chaque changement de dimensions du canevas Tk et
le cadrage commun des panneaux au dessin. Elle invalide la confirmation
précédente. Deux panneaux côte à côte ou un rafraîchissement de même taille
laissent le geste en cours se terminer.

Le plan Z et la règle Y tiennent compte de la largeur de la police. Les grands
numéros en aveugle utilisent moins d’espaces si nécessaire. Dans un panneau
étroit, la barre d’état privilégie le nombre d’appareils marqués ou le décalage
signé dans l’ordre X, Y, Z pendant l’aperçu. Le détail reste dans l’infobulle.

## Vérification locale

Avec le moteur de production déjà compilé dans `target/release`, exécuter
`python3 -B -X utf8 tests/surface_grid_large.py -v` depuis la racine du projet.
Le script utilise Tk retiré et des dossiers de spectacle jetables.

- Le moteur reçoit 2 048 appareils DIM sur quatre univers. La sélection
  décroissante part de 65 535 et remplit deux plans de 32 × 32 aux coordonnées
  négatives. Au décalage local (x, y) du plan k, compté depuis zéro, le rang
  vaut `1 + 1024*k + 32*y + x` et l’ID vaut `65536 - rang`. Le contrôle compare
  ces valeurs au texte, à son encombrement et au point cliquable. Il vérifie
  aussi le filtre Z, le zoom, les flèches, un conflit, l’annulation, le retour
  à la taille de départ sans dessin intermédiaire et la nouvelle confirmation
  suivie d’Undo.
- Les tailles simulées sont 1 024 × 640, 1 366 × 768 et 1 920 × 1 080. Les
  grossissements demandés sont 75, 100 et 200 %. Le pupitre conserve ses
  plafonds de mise en page. Le nombre de cellules visibles dépend du cadrage
  et de la police.
- À la limite de 65 535 ID, une réponse `GRIDVIEW` synthétique alimente la vraie
  grille avec la police fixe de Tk. Le test compte les ID regroupés, contrôle
  le dernier rang en aveugle, puis marque tout le plan et prépare son passage
  au plan suivant, y compris dans un panneau de 240 × 130. Il annule cette
  translation sans envoi au moteur.

Ces essais utilisent des événements Tk simulés et les gestionnaires du pupitre.
Le contact tactile physique, les gestes simultanés et le retrait d’un écran
réel de densité différente restent à vérifier sur chaque système cible.
