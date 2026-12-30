# Espaces de travail

Dans **Espaces → Organiser les fenêtres**, la liste de gauche rassemble les vues du pupitre. Le bouton portant le nom d’une vue l’ouvre ou la remet au premier plan. Le menu à sa droite indique son écran actuel et permet de la centrer sur un autre écran. **Placer…** indique que la vue est fermée. Choisir un écran l’ouvre à cet endroit. Le panneau reste redimensionnable.

## Trouver une vue

Saisis quelques lettres dans **Filtrer**. Les mots peuvent arriver dans le désordre, avec ou sans accents. Par exemple, « video mtc » retrouve **Position vidéo · MTC**, « tilt pan » retrouve **Trajectoires Pan / Tilt** et « noeuds » retrouve la répétition à trois nœuds. La molette défile dans la liste, y compris au-dessus des boutons. La barre verticale permet aussi de se déplacer dans les vues.

| Filtre | Vues affichées |
| --- | --- |
| Toutes | Toutes les vues qui correspondent au texte saisi |
| Ouvertes | Fenêtres déjà présentes sur le bureau |
| Cochées | Fenêtres retenues pour la prochaine mémorisation |
| Espace choisi | Contenu de la disposition sélectionnée à droite, y compris les vues fermées |

**Les filtres conservent toutes les cases cochées.** Le compteur « à mémoriser » inclut les vues momentanément masquées. **Effacer** ou Échap revient à la liste complète. Choisir une disposition à droite puis filtrer par **Espace choisi** permet de la consulter sans la rappeler. La recherche et la position de défilement restent propres à cette fenêtre.

## Préparer et retrouver une disposition

1. Ouvre par exemple la feuille de séquence et les exécuteurs. Déplace la feuille sur le second écran.
2. Coche les vues à retenir. Le pupitre reste toujours inclus. Saisis « Régie » puis choisis **Mémoriser la disposition**.
3. Décoche les vues secondaires, saisis « Pupitre seul » et mémorise ce deuxième espace. Un remplacement exige une confirmation.
4. Choisis **Espaces → Rappeler → Régie**. Lanterne rouvre la feuille si elle était fermée. Les autres vues déjà ouvertes restent disponibles avec leurs saisies en cours. Le rappel de « Pupitre seul » replace uniquement le pupitre.
5. Pour changer un nom sans toucher aux positions, sélectionne l’espace, modifie son nom puis choisis **Renommer**. **Supprimer** retire uniquement la disposition sélectionnée, après confirmation.

Une disposition contient les positions et dimensions des fenêtres. Le rappel conserve les niveaux et les lectures. Les fenêtres rouvertes effectuent leurs consultations habituelles du moteur. Le [suivi des cues](origine-cues-ui.md), les [trajectoires](trajectoires.md), la [position vidéo MTC](mtc-ui.md), les [palettes de presets](palettes.md) et les [entrées de pixels](entrees-pixels.md) peuvent rejoindre une disposition. Le rappel ne lance ni cue, ni trajectoire, ni émission MTC. Si une émission était déjà active, son arrêt reste disponible au pupitre.

Les confirmations en attente dans certaines vues, notamment les trajectoires, la sortie MTC, les palettes et les entrées de pixels, sont annulées au rappel. Les plans tactiles reviennent en édition. Relâche les exécuteurs, les télécommandes et les boutons maintenus des plans tactiles avant de changer de vue. Une fenêtre en plein écran garde sa place tant que tu ne quittes pas ce mode.

## Retrouver une fenêtre

Les écrans sont relus au moment du placement. Lors d’un rappel, chaque fenêtre revient sur l’écran qui recouvre la plus grande partie de sa position mémorisée. Si cet écran a disparu et qu’aucun autre ne couvre cette position, la fenêtre revient sur le principal. **Rassembler sur l’écran principal** ramène aussi les vues absentes de la disposition. Ces opérations laissent la disposition enregistrée intacte. Après reconnexion de l’écran à sa place initiale, rappelle l’espace pour retrouver la répartition d’origine.

Sur macOS avec Tk Aqua, CoreGraphics fournit les rectangles des écrans actifs en lecture seule. Les coordonnées négatives sont admises à gauche et au-dessus de l’écran principal. Une marge verticale de 32 points en haut et de 40 en bas réserve de la place aux éléments du bureau. La taille du Dock et les zones propres à chaque écran peuvent varier. Le placement suit les coordonnées du bureau, indépendamment de l’identité physique du moniteur. Si l’écran est trop petit, les tailles minimales restent prioritaires et le contenu peut déborder.

En cas d’indisponibilité de cette API ou sur les autres plateformes, Tk fournit un bureau logique unique. La distinction de plusieurs écrans physiques sous Windows et Linux reste à qualifier.

## Raccourcis et tactile

Dans l’organisateur, **⌘ F** sur Mac ou **Ctrl + F** ailleurs place le curseur dans le filtre. Depuis ce champ, ↓ rejoint la première vue et ↑ la dernière. Dans les lignes, ↑ et ↓ changent de vue, **Page précédente** et **Page suivante** avancent par écran, **Début** et **Fin** atteignent les extrémités. **Tab** et **Maj + Tab** parcourent les commandes de la ligne puis les autres commandes du panneau. Utilise **Espace** sur une case pour la cocher ou la décocher et **Entrée** sur le nom pour ouvrir la vue. Ces commandes de navigation et la molette restent locales au panneau.

Appuie sur **⌘** sur Mac ou **Ctrl** ailleurs, avec le chiffre de la vue.

| Chiffre | Vue |
|---|---|
| 0 | Espaces de travail |
| 1 | Pupitre |
| 2 | Feuille de séquence |
| 3 | Exécuteurs |
| 4 | Scène 3D |
| 5 | Scène et timecode |
| 6 | Édition de cycle |
| 7 | OSCQuery |
| 8 | [Plan de patch](patchbay.md) |
| 9 | [Grille de sélection](grille-ui.md) |

Les raccourcis sont ignorés dans les champs de saisie, pendant un glissé, dans les dialogues modaux et pendant le maintien des touches des exécuteurs. Les menus restent disponibles sur les claviers qui n’émettent pas directement ces chiffres.

**Cibles tactiles agrandies** augmente la hauteur des commandes de la palette, élargit les faders des exécuteurs et agrandit leurs touches FLASH et SOLO. Le réglage vaut pour tout le dossier. Le multipoint matériel et la manipulation simultanée de deux faders restent à vérifier sur une véritable surface tactile.

## Stockage et vérification

Le fichier **lanterne-workspaces.json** se trouve dans le dossier du spectacle. Il contient jusqu’à 32 espaces de 1 à 36 caractères et le choix tactile. Il est indépendant de la sauvegarde du spectacle, des annulations et des copies de secours du moteur. Seule une modification explicite le crée.

Lanterne valide la structure, synchronise et relit un fichier temporaire voisin, compare la version d’origine à celle sur disque puis effectue le remplacement atomique. Sur les trois systèmes, la première écriture crée aussi le fichier vide **lanterne-workspaces.lock**. Les rédacteurs locaux coopérants le verrouillent pendant la comparaison et le remplacement. Ce verrou stable est indépendant de celui de SAVE et AUTOSAVE. Il reste sur disque après la fermeture du pupitre. [Un autre dossier au même chemin](reglages-copie.md#protéger-les-modifications-du-pupitre) exige de rouvrir le spectacle. Une modification externe ou un fichier illisible bloque l’écriture. Vérifie la copie sur disque puis utilise **Relire les espaces**. La tenue du volume face à une coupure physique reste à qualifier.

`TMPDIR="$PWD/.tmp" python3 -B tests/workspaces.py` vérifie les fenêtres Tk masquées aux formats 1 024 × 700, 1 366 × 768 et 1 920 × 1 080, le retrait et le retour de deux écrans secondaires, les filtres, le défilement, les raccourcis et le réglage tactile. Le banc ouvre les vues du pupitre avec un transport simulé et contrôle que les requêtes restent en lecture seule. Il vérifie aussi la conservation de 32 espaces complets et les interruptions d’écriture. Sur POSIX, un essai avec le moteur optimisé vérifie SAVE et AUTOSAVE pendant le verrouillage des espaces et la situation inverse. Les résultats portent sur une simulation logicielle.
