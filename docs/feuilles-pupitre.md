# Feuilles et commandes de la surface

Rappeler **Dimmer** avec le bouton 9 sur une configuration neuve. Sur un poste qui possède déjà des vues, ouvrir un écran local libre dans **Configure Display**, puis toucher une case pour choisir une fenêtre. La rubrique [Vues](vues-console.md) présente les gestes et les commandes d’enregistrement. Les fenêtres lisent le spectacle actif. Aucune sortie physique n’est nécessaire.

## Dimmer, historique et touches

La rangée de fiches utilise l’ID du projecteur, sa sélection, un aperçu et la valeur de la couche choisie. **Absolute** concerne le programmeur. Le tiret indique une valeur absente. **closed** signifie zéro sur les couches de niveau absolu. Choisir **Output** pour les valeurs de sortie ou **DMX** pour les octets. Les filtres de sélection et de programmeur s’appliquent après la pagination.

Les cartes et la feuille tabulaire conservent des choix de couche distincts. Les premières 16 fiches utilisent la lecture ordinaire de la surface. Les pages suivantes sont lues selon la place disponible, jusqu’à 64 fiches au total. Les lectures complémentaires partagent les compteurs de requêtes du pupitre. Elles restent limitées à une demande en attente et à trois pages de base plus trois pages de couche par cycle. Le complément apparaît seulement si la dernière page a été validée moins de 1,4 s après le début. Une révision, une sélection, une couche ou un moteur différent invalide la lecture. Les niveaux en mouvement peuvent être échantillonnés à des instants différents.

Un balayage sélectionne les fiches dans l’ordre parcouru. Un clic droit consulte la cellule ou ouvre l’édition de la valeur sélectionnée selon la couche. Les flèches de la feuille avancent selon sa capacité. Dans **Command Line History**, remonter avec la molette ou les flèches, puis toucher **Jump to Bottom** pour reprendre le suivi. **Clear** dans ce bandeau efface les lignes de la surface. Le journal du spectacle reste intact.

**Quickeys** propose neuf emplacements. La première touche correspond à **Store**. Toucher un emplacement vide, ou préparer **Store** puis toucher une case, choisir la touche et valider son affectation. Pour modifier la rangée, toucher son carré de titre. Les 48 touches nommées de la section de commande sont complétées par les dix emplacements de l’onglet **Vues**. [Preset Keys](presets-surface.md#garder-des-touches-sur-preset) ajoute une rangée indépendante sur la page Preset. Aucune ligne de texte libre ne peut y être exécutée. Les raccourcis sont enregistrés près des vues dans `surface-quickeys.json`. En cas de modification concurrente, relire les raccourcis et refaire le choix. **Xkeys** donne accès aux macros des deux rangées de huit touches. La prévisualisation et la confirmation de la macro restent obligatoires.

Pour montrer les lignes de calcul et les événements synchronisés, voir [Recettes et timecode dans les vues de conduite](recettes-timecode-pupitre.md).

## Contenu des cues

**Content Sheet** suit la cue active de la séquence choisie. Toucher **Cue Mode** pour passer en mode manuel, puis choisir une cue dans la liste de gauche. Cette consultation ne lance aucune cue. Le cadre vert repère la lecture. **Show Tracked** inclut les valeurs héritées. Les valeurs libérées ne sont jamais présentées comme enregistrées.

Chaque page contient jusqu’à 64 valeurs du moteur, parfois une fraction des attributs d’un appareil. Les filtres portent sur cette page. L’affichage par partie, couche, famille et unité aide à retrouver un réglage. Toucher la cellule pour le détail. Les flèches de la liste parcourent les cues par huit, indépendamment de la position des autres feuilles.

## Sélection, répartition et plan

**Selection Grid** montre les positions et l’ordre de la sélection. Choisir l’identifiant ou le rang, changer de plan Z et passer du cadrage global au zoom. Une zone dense affiche son effectif. Déplacer le repère local reste indépendant des commandes de sélection. **Edit** rejoint l’éditeur de grille existant. Les données sont bornées à 65 535 ID et le dessin à 32 × 16 cases.

**Matrix Editor** réutilise cette même grille. Sélectionner l’ordre ou un axe X, Y ou Z. Régler les blocs, les ailes, le cycle et le décalage. **Reverse** inverse les rangs. Le graphique prévisualise le résultat. Une étendue incompatible rend **Apply** indisponible. La validation envoie une seule commande de répartition conditionnée à la révision affichée. Une réponse conforme et une nouvelle grille cohérente sont requises avant confirmation. En cas de refus, de perte ou d’ambiguïté, vérifier la relecture. Aucune nouvelle écriture n’est tentée automatiquement. **Undo** retire la modification en une opération. Le moteur applique un axe à la fois. Le mélange, les largeurs et les couches de temps par axe restent à développer.

**Layout Viewer** positionne les projecteurs dans le plan XY si les coordonnées de scène sont disponibles. Les appareils sans coordonnées restent dans une grille séparée. Les repères hors page sont indicatifs. Seuls les appareils visibles de la page ordinaire peuvent être sélectionnés. Utiliser le cadrage, le zoom et les légendes, ou ouvrir les éditeurs de scène et de touches locales. Le placement d’objets arbitraires, les images et les animations d’objets restent à développer.

## Live Patch

Dans **Menu → Patch**, la liste occupe la largeur disponible au-dessus de la ligne de commande. Ferme le Patch avec la croix en haut à droite pour retrouver les boutons de vues à leur emplacement initial. Sélectionne un projecteur dans la colonne **Name**. Les flèches haut et bas ou **Select up** et **Select down** parcourent les lignes sans modifier leur adresse. Début et Fin vont aux extrémités. Page précédente et Page suivante avancent par écran. Entrée sur une ligne sélectionnée ouvre le choix du mode, comme la cellule **Mode**. Échap permet de revenir en arrière.

Le volet gauche donne accès à **Live Patch**, **Fixture Types** et **GDTF**. En grand format il propose aussi la calibration, les **512 adresses** de **DMX Universes**, **Stage 3D** et **RDM**. Ouvrir la page RDM suit l’univers affiché et ne déclenche aucune recherche. Sur une fenêtre étroite, utilise les commandes de la feuille ou agrandis la vue. Une ligne dans le patch indique une affectation du spectacle. Elle ne confirme ni le mode du projecteur physique ni sa présence sur la ligne.

## Lecture DMX

**DMX Sheet** utilise le témoin interne de la console. Toucher l’univers ou l’adresse pour les saisir. La grille couvre 512 octets par univers. Choisir le mode décimal, le pourcentage ou l’hexadécimal et le format d’adresse. En petit format, les flèches parcourent les pages. Une trame absente, périmée ou contradictoire retire les niveaux. La fermeture du panneau, le verrouillage et le changement de moteur libèrent le lecteur. Cette vue ne vérifie pas le signal au connecteur physique.

## Références et vérification

Le [premier écran du guide](https://help.malighting.com/grandMA3/2.5/HTML/qsg_first_view.html), la [feuille DMX](https://help.malighting.com/grandMA3/2.5/HTML/patch_dmx_sheet.html), la [feuille de contenu](https://help.malighting.com/grandMA3/2.5/HTML/cue_content_sheet.html), les [réglages de plan](https://help.malighting.com/grandMA3/2.5/HTML/layout_view_settings.html) et les [réglages de matrice](https://help.malighting.com/grandMA3/2.5/HTML/matricks.html) servent de repères. Le dessin, les formats et la logique de Lanterne restent indépendants.

Les tests `surface_dimmer`, `surface_extension`, `surface_quickeys`, `surface_dmx`, `surface_content`, `surface_layout`, `surface_selection` et `surface_spread` portent sur ces fenêtres. Les parcours `surface_live` utilisent les commandes du pupitre, un moteur local sur tubes et un spectacle synthétique. Les événements Tk sont simulés. Les résultats matériels se consignent séparément.
