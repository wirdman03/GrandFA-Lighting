# Configurer les barres et choisir l’écran du pupitre

Dans la surface, ouvrir **F2** puis **Configure Display**, ou toucher le moniteur de la barre de gauche puis **Configure Display**. Le même menu permet d’ouvrir les [écrans séparés](ecrans-detaches.md). La commande locale `Menu "DisplayConfig"` ouvre la même fenêtre. Aucune commande de lecture ou d’édition ne part vers le moteur.

**Apply** enregistre les choix sur ce poste et les applique ensemble. **Échap** annule la saisie en cours, puis ferme la fenêtre sans enregistrer le brouillon. **Defaults** prépare le retour aux réglages de départ. **Reload** relit le dernier fichier enregistré. Utiliser Tab, Maj+Tab, les flèches et Entrée pour déplacer le choix ou changer une valeur.

Les gestes sur les paramètres de l’écran suivent le brouillon local, y compris pendant une actualisation des niveaux du spectacle. Un changement de brouillon, d’écran ou de moteur entre appui et relâchement annule le geste. Les commandes de conduite restent soumises à leur contrôle de révision.

## Composer une surface

- **Show Control Bar** affiche les outils à gauche. **Show View Bar** affiche les [boutons de vues](vues-console.md). La flèche déplace ces boutons vers le haut ou la droite. Les touches **−** et **+** placent les vues sur une, deux ou trois rangées ou colonnes. L’éditeur garde l’accès aux dix cases pour permettre l’enregistrement.
- **Show Title Bar** place le nom du spectacle, l’écran et la version dans un bandeau interne. La fenêtre native reste sous le contrôle du système.
- **Show Command Line** règle la ligne de commande. La masquer exige une ligne vide. Le bandeau **Menu**, **Command Line** et **Stop All** reste disponible. **Ctrl+L** ou **⌘+L** rouvre la ligne pour la session. Les touches de commande de F3 conservent aussi une zone de saisie.
- **Show Encoder Bar** affiche la barre de réglage. **Screen Encoder** réserve le dernier emplacement à [Screen X et Screen Y](encodeurs-ecran.md), ou retrouve les cinq positions d’attribut en désactivant cette option. Seules les roues affectées modifient des valeurs. Les cinq raccourcis de niveau sont indépendants des positions libres. **F8** agit pour la session. Le [profil opérateur](profils-pupitre.md) peut aussi rappeler l’état de cette barre et de la barre de gauche.
- **Show Feedback** affiche brièvement la confirmation de sauvegarde à réception de la réponse du moteur. Les erreurs et les arrêts restent visibles indépendamment du réglage.
- **Appearance** choisit le fond des espaces libres. **Scale** propose neuf niveaux entre 75 et 200 %. La taille effective est plafonnée par la fenêtre pour préserver les commandes de sortie.
- **Width** et **Height** règlent une zone de travail exprimée en cases visuelles. Le clavier accepte de 6 à 48 en largeur, de 4 à 32 en hauteur. **Auto** rend une dimension automatique, **Reset size** rétablit les deux. Un bord brun signale qu’une zone trop grande a été adaptée. La grille de mémorisation des panneaux conserve ses 12 × 8 cases. L’éditeur reste en pleine zone pour déplacer les panneaux sans les perdre.
- **Wing ID** choisit la banque lancée par F5. Entrer un nombre de 1 à 4 369 puis confirmer. **Wing1** rétablit la première banque. Le réglage est propre à chaque fenêtre du pupitre. La dernière voie de la dernière banque correspond à l’exécuteur 65 535. Les fichiers antérieurs utilisent la banque 1.
- **D1** à **D7** ouvre le sélecteur de [dispositions locales](vues-console.md). La flèche voisine rejoint l’organisateur des fenêtres natives. Les changements de configuration en attente doivent être appliqués avant d’ouvrir un autre outil pour être conservés.

## Retrouver une vue

Le premier bouton d’une nouvelle installation place la feuille au-dessus des groupes. Le huitième bouton donne l’ancienne disposition avec les trois listes à droite. Les vues locales déjà créées restent prioritaires. Une vue large demande au maximum [48 emplacements](pools-etendus.md) en un aller-retour. La dernière page s’arrête au numéro 65 535.

Les réglages sont indépendants du spectacle et de son journal. Le fichier `surface-display.json` de la fenêtre principale est enregistré à côté du fichier des vues. Les six autres fenêtres utilisent `surface-display-2.json` à `surface-display-7.json`. Le premier démarrage ne crée rien. Un conflit, une cible invalide ou un fichier illisible bloque l’écriture. Conserver l’original et relire avant une nouvelle tentative. Un changement d’écran ne réécrit aucune vue.

## Référence et limites

Les points de comparaison publiés sont la [configuration des écrans](https://help.malighting.com/grandMA3/2.5/HTML/ws_ui_display_configuration.html), les [boutons de vue](https://help.malighting.com/grandMA3/2.5/HTML/ws_ui_view_bar_and_buttons.html), la [première disposition](https://help.malighting.com/grandMA3/2.5/HTML/qsg_first_view.html) et la [barre d’encodeurs](https://help.malighting.com/grandMA3/2.5/HTML/ws_encoder_bar.html) de grandMA3 2.5. Lanterne dessine ses propres commandes. Une fenêtre de programmation peut être placée sur chaque moniteur depuis le menu **Displays**. Les identifiants de wings matériels, les fichiers de préférences MA et la parité graphique à chaque résolution restent hors des vérifications présentes.

Les tests `surface_display_state`, `surface_views` et `surface_live` vérifient les relectures, les conflits, les commandes, les dimensions et la conservation des sorties. Le dernier ouvre un pupitre Tk masqué avec un moteur et un spectacle d’essai privés.
