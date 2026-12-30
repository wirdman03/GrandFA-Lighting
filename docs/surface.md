# GrandFA · surface de conduite

Le [guide des fenêtres](fenetres-pupitre.md) présente la fermeture, le déplacement et le redimensionnement des feuilles. Pour ajouter des projecteurs, consulte la [bibliothèque](bibliotheque-projecteurs.md).

À l’ouverture d’un spectacle, la fenêtre principale affiche la surface de programmation. **F2** ouvre le menu. **Maj+F2** bascule vers le diagnostic DMX et revient au pupitre. Le moteur reste en marche. L’accueil propose le spectacle d’essai Prisme dans un dossier séparé. L’ouverture du pupitre ne lance aucune sortie par elle-même. Une reconnexion peut cependant retrouver un moteur en cours de conduite.

Dans une configuration neuve, la feuille des projecteurs occupe la largeur et les groupes sont en dessous. **F2 → Configure Display** ouvre les [réglages de l’écran](ecran-pupitre.md). **Programmer** sur le bouton 8 redonne les trois listes à droite. Toucher le moniteur pour [ouvrir les autres écrans](ecrans-detaches.md).

Pour observer les 512 niveaux sans boîtier ou choisir une interface USB Pro compatible, ouvre [USB DMX](usb-pupitre.md) dans **F2 → Connector Configuration**. Le panneau peut rester ouvert pendant la conduite.

## Network et USB Configuration

**F2 → Network** laisse la ligne de commande et les encodeurs à leur place. À gauche, choisis la rubrique par toucher ou avec les touches de changement de page. **Relire** ou **F5** demande un nouvel état au moteur local. La première lecture se fait à l’ouverture. Aucun inventaire réseau, aucun branchement et aucun armement n’en découlent.

- **Stations** montre le pupitre local, le spectacle et sa révision. **Team** ouvre la relecture de propositions. **Host** mène aux réglages du partage. **Session** ouvre la répétition à trois nœuds isolés. Cette liste ne découvre pas les consoles d’un autre système.
- **My Interfaces** réunit les lignes DMX réseau, USB, MIDI, OSC et la sortie MadMapper. Les flèches sous la table permettent d’en voir la suite. Touche une ligne pour ouvrir son éditeur.
- **Station Control** regroupe les accès à ces éditeurs. Un état sous un bouton provient de la dernière réponse locale. Une touche de protocole ouvre les réglages sans changer elle-même le signal. Les sorties ont toujours leur propre confirmation.
- **USB Configuration** décrit la liaison du moteur, y compris le mode simulation. On peut aussi y accéder par **F2 → Connector Configuration**. **USB DMX** ouvre le choix du port, **RDM** ouvre la recherche volontaire et **DMX Sheet** montre les valeurs. Les compteurs d’envoi ne prouvent pas la réception par un projecteur.

Le relevé accepte deux demandes simultanées au maximum. Une réponse manquante au bout de trois secondes laisse la rubrique inconnue. Les données sont retirées après huit secondes, lors d’un changement de connexion ou quand une configuration est modifiée. Relis l’état avant un diagnostic.

La touche d’alimentation en haut à gauche ouvre **Shutdown Menu**. **Lock** est sélectionné à l’ouverture. **Pause** et **F9** permettent de verrouiller et déverrouiller. Sur un moteur séparé, **Detach** propose de fermer le pupitre en laissant le moteur tourner. **Shutdown** appelle la fermeture de Lanterne. Aucune touche de ce menu n’éteint ni ne redémarre la machine.

## Un premier enchaînement en local

Dans un nouveau spectacle sans liaison, ouvrir le menu par la roue dentée, puis **Patch**. Ajouter au moins deux gradateurs numérotés 1 et 2 dans l’univers 1. Fermer le patch. Utiliser ces lignes une à une dans la barre de commande, en validant par Entrée ou Please.

```text
Fixture 1 Thru 2 At 75
Store Group 1
Store Sequence 1 Cue 1 Fade 1.5
Fixture 1 Thru 2 At 15
Store Sequence 1 Cue 2 Fade 3
```

Vérifier la cible dans le dialogue d’enregistrement. Maintenir **Clear** avec une ligne vide pour libérer le programmeur. Saisir `Goto Sequence 1 Cue 1`. **Go+** passe ensuite à la seconde mémoire. Pour interrompre cette seule séquence, utiliser `Off Sequence 1`. La touche **Stop All** arrête les séquences. Le programmeur et les maintiens peuvent encore imposer une valeur.

Les [encodeurs de feuille et la fonction Align](encodeurs-ecran.md) se trouvent au-dessous de la ligne de commande. Pour déplacer un bloc de la sélection courante, ouvre [Selection Grid en mode Setup](grille-setup.md).

## Commandes et fenêtres

Le [clavier tactile et l’historique](clavier-commande.md) s’ouvrent à gauche de la ligne partagée. La flèche à droite masque ou réaffiche les vues. Valide la saisie par **Please** ou Entrée.

| Repère | Utilisation |
| --- | --- |
| F1, appui long sur At | Ouvrir le [filtre de copie](filtre-at.md). Entrée relit les valeurs du programmeur. Ctrl+Entrée confirme le transfert. |
| F3 | Afficher ou ranger les touches de commande. |
| Glisser sur la touche au logo Lanterne | Verrouiller les fonctions secondaires. Une pression sur ce même bouton ou Échap les libère. |
| Molette au-dessus de la roue verticale | Incrémenter ou réduire les intensités sélectionnées. Maj réduit le pas. Les crans rapprochés sont regroupés en une seule édition annulable. |
| F10, ShCuts | Activer ou quitter les raccourcis. Les lettres composent alors des mots de commande. |
| F2, F12 | Ouvrir ou fermer le menu. F12 reste disponible quand les touches de fonction sont affectées aux macros. |
| F4 | Contrôler les [masters, inhibitions et vitesses](masters-surface.md). |
| F5 | Accéder aux [quinze voies de lecture](banques-lecture.md). Refermer avec la même touche ou la croix. |
| Sync, Single Step et Phaser Steps | [Régler les pas du programmeur](pas-programmeur.md). Le réglage en direct agit sur la sortie. |
| F7 | Choisir les [quatre commandes personnalisées](masters-surface.md) de la session. |
| F8 | Afficher ou masquer les encodeurs. |
| F9, Pause | Verrouiller ou libérer les commandes locales. |
| Ctrl L ou ⌘ L | Donner le focus à la ligne. Hors raccourcis, les flèches haut et bas rappellent les lignes. |
| Échap | Fermer la saisie ou l’aperçu en cours. Quitter la grille ou la section de touches. |
| Bouton de vue à droite ou en haut | Toucher le nom pour rappeler la vue. L’œil en haut à droite de chaque case ouvre la disposition des fenêtres. Les dix emplacements apparaissent pendant l’édition. |
| Fixture Sheet | Glisser sur plusieurs lignes pour sélectionner dans le sens du geste. Next, Previous et Set parcourent les rangs. |
| Encodeur | Toucher pour saisir une valeur. Glisser verticalement pour la régler, avec Maj ou sur la couronne pour le réglage fin. Relâcher dans le pupitre pour valider. |
| Clic secondaire | Depuis une cellule d’un appareil sélectionné, ouvrir l’éditeur associé à la couche. La saisie d’attribut s’applique à la sélection. |
| Clear | Avec du texte, vide la ligne. Sinon avance par étapes dans le programmeur. Un appui long le vide d’un coup. |
| Xkeys | Relire la macro associée puis confirmer séparément son exécution. |
| Maj+F2 | Retrouver les repères DMX et les commandes de diagnostic. |

Quand **ShCuts** est activé et que la section de commande ou les macros sont visibles, F1 à F8 relisent les macros des touches Xkeys 291 à 298. Il faut confirmer pour les exécuter. Dans F5, les combinaisons Ctrl+F1 à Ctrl+F8 avancent les huit premières voies du WingID affiché avec Go+. Dans une vue de lecture enregistrée ou la section de commande, elles lancent les cibles affectées aux exécuteurs 101 à 108. Avec Alt, le flash suit l’appui, limité à cinq secondes. Avec Ctrl+Alt, la lecture de la séquence s’arrête. Ces affectations locales sont fixes. Selon le clavier, une touche Fn peut être nécessaire.

**Desk Lock** protège contre les gestes involontaires. Les séquences et les entrées distantes continuent. Un contact Flash ou Solo du pupitre est relâché. Les arrêts restent accessibles. Le verrou concerne la surface et les fenêtres Tk déjà ouvertes. Les autres postes, les commandes du système et les nouvelles boîtes de dialogue du superviseur restent indépendants. Pour reprendre la main, utiliser F9, Pause ou toucher les coins haut gauche, bas droit, haut droit puis bas gauche, avec moins de quatre secondes entre les gestes. Ce geste public ne remplace pas l’authentification du système.

Les [touches de fonction](https://help.malighting.com/grandMA3/2.5/HTML/do_shortcuts_framework.html), le [geste de déverrouillage](https://help.malighting.com/grandMA3/2.5/HTML/ws_ui_desk_lock.html) et les [repères de la banque](https://help.malighting.com/grandMA3/2.5/HTML/ws_playback_controls.html) suivent le manuel 2.5. Lanterne conserve ses propres commandes de secours et son format de spectacle.

## Menu du spectacle

**F2** montre le nom du dossier de spectacle et douze commandes, groupées d’après le [menu de la version 2.5](https://help.malighting.com/grandMA3/2.5/HTML/wvm_menus.html). Les flèches et Tab déplacent la sélection, Entrée et Espace ouvrent un outil. Échap remonte d’un niveau. F2 ou la croix ferme le menu.

- **Patch** ouvre la table des projecteurs. **Live Patch** regroupe les outils de patch et de contrôle des adresses. Les précautions et confirmations de chaque outil restent actives.
- **Backup** réunit chargement du spectacle, sauvegarde, reprise et historique. **Quick Save** enregistre directement. Le chargement du principal demande confirmation.
- [**Show Creator**](show-creator.md) ouvre la création de groupes et de presets, le nuancier, le patch et la grille de sélection. **More…** donne accès au programmeur, aux recettes, aux macros, aux scènes et aux séquences. **Preferences and Timings** donne accès aux outils de conduite et de temps.
- **Settings** donne accès aux [profils et raccourcis](profils-pupitre.md) par **User Configuration**. Le menu propose aussi les vues, le verrouillage, le diagnostic et la fermeture du spectacle. Le menu d’alimentation à gauche garde les raccourcis de sortie.
- **Desk Lights & Color Theme** règle le contraste et l’intensité des commandes de la surface pour la session locale. Le rétroéclairage physique et les valeurs envoyées aux projecteurs sont indépendants.

Dans **In & Out**, MadMapper ouvre le réglage des correspondances. **Rehearsal** ouvre le contrôle préparatoire. Les entrées MIDI, OSC et les protocoles DMX gardent leurs réglages dédiés. La scène en vue 5 calcule une représentation du patch. Pour composer une trajectoire à deux axes, ouvrir la vue 4, choisir les deux attributs puis examiner le résultat avant d’envoyer le motif au moteur.

## Lire une feuille

La page présente au plus seize appareils à la fois. La barre grise change l’univers, l’unité et les filtres de page. Les groupes, les presets et les séquences occupent les réservoirs numérotés. Les boutons de couche en bas de la feuille défilent avec la flèche droite quand la largeur est insuffisante. **Page** parcourt huit ensembles totalisant 52 attributs. Le bandeau d’encodeurs réduit le nombre de familles lorsqu’il connaît les capacités de toute la sélection. La flèche à gauche de la ligne de commande range ou rétablit la colonne de commandes.

| Couche affichée | Ce que la cellule indique |
| --- | --- |
| Output | Niveau final d’attribut résolu par le moteur sur la page principale. |
| DMX | Valeur physique de l’octet ou paire grossier / fin. Le survol donne les adresses. Une valeur virtuelle seule ne possède pas d’octet. |
| CueAbs, CueRel | Vote de chaque séquence avant les superpositions du programmeur. La séquence et la cue s’affichent au-dessus du niveau. Un clic secondaire ouvre leur suivi. |
| StoredAbs, StoredRel | Cible mémorisée de la cue courante de la séquence sélectionnée, avec l’origine de l’affectation au survol. |
| Fade, Delay | Temps de destination de la cue courante, avant correction de vitesse. |
| Absolute, Relative | Valeurs du programmeur choisi. Les corrections directes ont un chemin distinct. |

Une case vide signale l’absence de donnée. Le signe **?** indique que la lecture a atteint sa limite de calcul. La feuille évite ainsi de charger le moteur avec une requête non bornée.

## Éditer une couleur ou un temps

Dans la famille **Color**, toucher **Color Picker**. La roue, le champ HSB et la page de faders partagent les mêmes réglages. Glisser et relâcher dans le contrôle pour publier les trois valeurs d’un seul geste. Sur RGBW, [White et W = 0](couleur-surface.md#régler-le-blanc-dédié) règlent le blanc séparément. Dans la feuille **Output**, la colonne W apparaît à côté de B dès qu’un appareil visible possède un émetteur blanc. Choisir **Color** sur une feuille étroite pour afficher RGBW en premier. Les cartes de couleur et la [vue 3D](scene-surface.md) incluent également W. Échap referme le panneau temporaire sans changer la disposition enregistrée. Les boutons de la section secondaire ouvrent également la grille de macros et l’éditeur de pas.

Dans **Sequence Sheet**, le numéro de cue prépare un Goto sur la ligne de commande. Il faut encore valider pour partir. Toucher un temps de fondu ou de délai, puis saisir les millisecondes sur les touches, dans le pavé numérique ou au clavier. Échap annule. Entrée demande la vérification de la révision avant le changement. Le temps restant peut inclure des parties plus longues que le fondu affiché.

Les données du pupitre se renouvellent sans commande opérateur. Une réponse appartenant à une ancienne page ou à un autre processus est ignorée. En cas de perte du moteur, le diagnostic reprend la main. Contrôler les niveaux et les sorties après rattachement. Une commande dont le résultat est incertain ne se rejoue pas automatiquement.

## Détails et écarts

Consulter les [feuilles Patch et MadMapper](patch-mapper-pupitre.md), les [vues locales](vues-console.md), les [feuilles et les raccourcis du pupitre](feuilles-pupitre.md), la [ligne de commande](commandes-surface.md), les [couches](couches-surface.md), les [couleurs](couleur-surface.md), les [temps de séquence](sequence-surface.md), les [presets](presets-surface.md), les [macros](macros-surface.md), le [phaser](phaser-surface.md), les [pas d’une onde](pas-ondes.md), les [pentes](pentes-ondes.md), les [transitions locales](transitions-cycles.md), les [largeurs](largeurs-cycles.md) et le [plateau](scene-surface.md).

Le pupitre utilise les repères du [premier écran de grandMA3](https://help.malighting.com/grandMA3/2.5/HTML/qsg_first_view.html), de la [section de commande](https://help.malighting.com/grandMA3/2.5/HTML/ws_command_area.html), de la [barre d’encodeurs](https://help.malighting.com/grandMA3/2.5/HTML/ws_encoder_bar.html) et de la [feuille des appareils](https://help.malighting.com/grandMA3/2.5/HTML/operate_fixture_sheet.html). Les icônes, le code, les profils, les aides et le spectacle sont propres à Lanterne. La grille, les boutons disponibles, les confirmations, les unités et les raccourcis diffèrent encore. Une touche grisée est indisponible. Aucune compatibilité de fichier de spectacle MA ou équivalence intégrale n’est annoncée.
