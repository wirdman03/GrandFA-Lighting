# Organiser les panneaux de la console

Une vue retient la place et le type des panneaux sur un ou plusieurs des sept écrans logiques du pupitre. La rappeler ne modifie ni le spectacle, ni les cues, ni l’état des sorties. Les appareils, presets et séquences affichés restent ceux du spectacle en cours.

Le principe d’une disposition rappelable par bouton s’inspire du [guide grandMA3 2.5 sur les vues](https://help.malighting.com/grandMA3/2.5/HTML/wvm_store_recall.html) et des [boutons de vue](https://help.malighting.com/grandMA3/2.5/HTML/ws_ui_view_bar_and_buttons.html). Lanterne utilise sa propre grille, ses propres dispositions et un fichier local indépendant.

## Choisir une disposition

| Bouton | Nom initial | Disposition |
| --- | --- | --- |
| 1 | Fixtures | Feuille des appareils sur six lignes et groupes sur les deux dernières. |
| 2 | Preset | Banque dynamique, grille de sélection, Special Dialog CIE et groupes. On peut [déplacer les fenêtres directement](presets-surface.md#déplacer-les-fenêtres-directement) ou utiliser [Edit View](presets-surface.md#composer-la-page-preset). |
| 3 | Sequence Sheet | Feuille de séquence à gauche et les trois mêmes listes à droite. |
| 4 | Phaser | Éditeur de trajectoires et de pas. |
| 5 | 3D | Scène à gauche et appareils à droite. |
| 6 | Help | Aide du pupitre. |
| 7 | Playbacks | Exécuteurs sur tout l’écran. |
| 8 | Programmer | Appareils à gauche. Groupes, presets et séquences à droite. |
| 9 | Dimmer | Fiches de gradateur, historique et rangée de Quickeys. |
| 10 | Libre | Emplacement pour une nouvelle disposition. |

Les [réglages d’écran](ecran-pupitre.md) permettent de changer le bord et le nombre de colonnes des boutons. Les vues déjà enregistrées ne sont pas remplacées à la mise à jour.

Pour préparer une variante, rappeler la vue 8, toucher l’œil en haut à droite d’un bouton et retirer la liste des groupes avec **Delete**. Fermer l’éditeur. Toucher la première case libre, choisir **Command Line History** dans **Add Window**. Sur la ligne de commande, saisir `Store View 10 "Reprises"`, puis confirmer par **OK**. La vue 8 reste accessible.

## Ajouter une fenêtre

Sur un écran vide, toucher le coin supérieur gauche voulu pour ouvrir **Add Window**. Lanterne recherche le plus grand rectangle libre pour le panneau choisi. Pour imposer les dimensions, tracer le rectangle dans les cases libres avant de relâcher. Une zone trop petite laisse les choix incompatibles grisés. L’onglet **All** regroupe les panneaux et les fenêtres d’outil. La flèche en coin signale un outil indépendant qui ne sera pas enregistré dans la grille.

Utiliser la poignée en bas à droite pour redimensionner directement. Sur **2 Preset**, glisser le titre pour déplacer une fenêtre, la fermer avec sa croix ou la redimensionner par le coin rayé. **Store View** garde la disposition après confirmation. Sur les autres vues, toucher l’œil dans la barre des vues et faire glisser son rectangle dans **Edit View**. **More** fait défiler les types de panneaux. **New** vide cet écran après confirmation. **Defaults** remplace les boutons locaux et réinitialise les sept écrans après confirmation. **Reload Views** relit les boutons et conserve les dispositions de travail.

## Rappeler plusieurs écrans

Les cases 1 à 3, 4 et 5, 6 et 7 de **Store View Options** représentent les sept espaces logiques. Le menu [Displays](ecrans-detaches.md) ouvre des fenêtres séparées. Le bouton **D…** de **Configure Display** permet aussi de les parcourir sur un seul moniteur. Chaque espace garde son brouillon. Chaque fenêtre a ses propres barres. Le programmeur, les sélections d’appareils et la lecture restent communs.

- Touche le **+** d’un bouton de vue libre pour conserver une variante. Dans **Store View Options**, choisis le nom et les écrans. Après **OK**, les écrans choisis utilisent la copie. Si tu pars de Preset, la copie garde la croix, le déplacement, le coin de redimensionnement et **Edit View**. Le numéro affiché dans la confirmation indique quelle vue sera modifiée.
- Saisir `Store View` pour viser le premier bouton libre, ou toucher **Store** puis un bouton. Sous **Label**, saisir le nom ou toucher le clavier pour utiliser les lettres et accents. Cocher les écrans, utiliser **All** ou **None** au besoin, puis **OK**. Le remplacement d’un bouton existant demande une confirmation.
- `Store View 10 "Plateau" /Screen "1,2"` présélectionne deux espaces. `View 10` ou `Call View "Plateau"` rappelle leurs deux grilles en gardant les autres intactes. Une vue multiple reste attachée à ses écrans.
- `View 1 /Screen "3"` rappelle la grille simple sur l’écran 3. Une confirmation protège chaque rappel qui remplacerait au moins un brouillon modifié. `Delete View 10` propose de retirer le bouton. La vue affichée reste en place.
- La forme `Store ViewButton 2.10` propose le bouton 10 pour l’écran 2. Les sept espaces partagent une banque locale de dix boutons. La sauvegarde d’une capture comme apparence, les banques de vues indépendantes et l’affectation d’une vue à un exécuteur restent à développer.

Les gestes et les choix de placement s’appuient sur les rubriques [Add Window](https://help.malighting.com/grandMA3/2.5/HTML/wvm_add_window.html) et [Store and Recall Views](https://help.malighting.com/grandMA3/2.5/HTML/wvm_store_recall.html). La correspondance des sept espaces à des écrans physiques n’est pas automatique.

## Placer les panneaux

L’écran comprend 12 colonnes et 8 lignes. Un panneau peut toucher un autre panneau par un bord. Il ne peut ni le recouvrir ni déborder. Une modification refusée laisse la disposition entière en place. Le déplacement et le redimensionnement se font par cases, une approche également décrite dans le [guide d’organisation des fenêtres](https://help.malighting.com/grandMA3/2.5/HTML/wvm_rearrange.html).

| Panneau | Identifiant | Largeur et hauteur minimales |
| --- | --- | --- |
| Appareils | `fixture` | 3 × 2 |
| Groupes | `group` | 2 × 2 ou 6 × 1 |
| Presets | `preset` | 2 × 2 ou 6 × 1 |
| Liste des séquences | `seq` | 2 × 2 ou 6 × 1 |
| Feuille de séquence | `sequence` | 4 × 3 |
| Historique | `history` | 4 × 3 ou 10 × 2 |
| Fiches de gradateur | `dimmer` | 4 × 3 |
| Grille et répartition | `selection`, `spread` | 4 × 3 |
| Plan XY | `layout` | 4 × 3 |
| Octets DMX et contenu des cues | `dmx`, `content` | 4 × 3 |
| Raccourcis, macros Xkeys et boutons de vues | `quickeys`, `preset_keys`, `xkeys`, `viewpool` | 2 × 2 ou 6 × 1 |
| Exécuteurs | `playbacks` | 4 × 3 |
| Scène | `stage` | 4 × 3 |
| Phasers | `phaser` | 4 × 3 |
| Aide | `help` | 4 × 3 |
| Macros | `macro` | 4 × 3 |
| Sélecteur de couleurs | `color` | 4 × 3 |

Les [feuilles du pupitre](feuilles-pupitre.md) précisent les limites de lecture et les gestes disponibles. Plusieurs panneaux du même type peuvent cohabiter. Les banques de presets et les sélecteurs de couleurs ont des réglages indépendants. Les autres panneaux peuvent partager leurs réglages. La grille accueille au plus 24 panneaux de 2 × 2 cases. Un écran vide peut aussi être mémorisé.

## Conserver les vues sur ce poste

Le modèle distingue le brouillon affiché, les boutons mémorisés en session et le fichier local. Seule une demande explicite d’enregistrement écrit le fichier. Un brouillon ne remplace jamais un bouton par simple déplacement.

- Mémoriser sur un bouton déjà occupé remplace son nom et sa disposition en mémoire. Les noms contiennent de 1 à 36 caractères imprimables sur une ligne.
- Vider la grille conserve les boutons. Retirer un bouton conserve la grille affichée. Au moins un bouton doit rester disponible.
- Rétablir les valeurs initiales replace les neuf vues et rappelle la première. L’opération sur la surface ne prend effet qu’après la publication locale.
- La relecture remet les boutons à jour sans remplacer les brouillons. Un bouton altéré par un autre processus perd son indication d’activité. Une lecture invalide bloque la prochaine écriture.

Les préférences suivent le compte local et restent séparées du dossier du spectacle. Le chemin par défaut dépend du système.

| Système | Emplacement |
| --- | --- |
| macOS | `~/Library/Application Support/Lanterne/surface-views-panes.json` |
| Windows | `%LOCALAPPDATA%\Lanterne\surface-views-panes.json` ou le dossier `AppData\Local` du profil en l’absence de cette variable |
| Linux | `$XDG_CONFIG_HOME/lanterne/surface-views-panes.json` ou `~/.config/lanterne/surface-views-panes.json` si la variable ne donne pas de chemin absolu |

Pour les dispositions compatibles, le JSON UTF-8 conserve la version 1 pour un seul écran (64 Kio) ou la version 2 pour plusieurs écrans (448 Kio). Une demi-case ou une feuille d’appareils plus petite que 4 × 3 active la version 3 ou 4 correspondante. Dans ces deux versions, `grid` vaut 2 et les coordonnées et tailles de toutes les fenêtres se comptent en demi-cases entières. Une largeur de 7 indique donc 3,5 cases. Les versions 1 à 4 conservent uniquement la grille, les numéros de boutons, les noms, les types de panneaux et leurs rectangles identifiés. Aucun texte de bouton n’est interprété comme une commande. Les types étrangers, les champs supplémentaires, les doublons de clés, les identifiants répétés dans une même grille et les coordonnées invalides bloquent la lecture.

### Copies de Preset

À partir du bouton 2, chaque écran d’une copie mémorise sa présentation. Le champ facultatif `workspace` dans les versions 7 (vue simple) et 8 (par écran) vaut `preset` pour la page Preset et `frames` pour la variante avec fenêtres seules. Il suit chaque nouvelle copie, y compris après fermeture de la dernière fenêtre. La vue 2 conserve ses règles précédentes. Une vue ordinaire appelée « Preset » ne change pas de comportement. Les anciens fichiers sans ce champ restent valides. Les dispositions enregistrées avec la version 11 restent dans leur fichier d’origine.

### Réglages des sélecteurs de couleurs

**Store View** retient pour chaque sélecteur l’onglet, la liste ordonnée des boutons visibles, la famille des faders, le calcul de luminosité et d’espace couleur, la collection, la présentation et le tri de Book. Les réglages d’une vue à plusieurs écrans suivent chaque fenêtre sur son écran. Les filtres saisis au clavier, le numéro de page, les aperçus et les valeurs de projecteurs restent hors du fichier. **↶** et **↷** suivent les déplacements et les fermetures. Les onglets d’une fenêtre encore présente restent ceux que tu as choisis.

**Compatibilité avec les essais précédents.** L’enregistrement d’un sélecteur personnalisé fait passer le fichier de vues à la version 5 sur un écran ou 6 sur plusieurs écrans. Le champ `grid` vaut 2 comme en version 3 ou 4. L’objet `picker` n’est accepté que sur les panneaux `color`. Les anciens fichiers restent lisibles. Les paquets 11 et antérieurs ne peuvent pas relire les versions 5 et 6. L’application garde désormais les deux fichiers séparés. Sans ces réglages, Lanterne continue à écrire le format antérieur adapté à la grille. Le journal du spectacle reste indépendant.

### Reprise des vues de la 11

Sur le compte local, le pupitre lit en priorité `surface-views-panes.json`. À défaut au démarrage, il ouvre les vues de `surface-views.json` dans le même dossier. Le premier **Store View** crée le nouveau fichier et conserve celui de la 11 intact. Une fois ce nouveau fichier créé, chaque génération enregistre ses fenêtres indépendamment. Les profils, raccourcis, affectations et spectacles conservent leurs chemins habituels.

Si la 11 change ses vues entre la première ouverture et **Store View**, la lecture doit être actualisée avant l’écriture. Même protection si un autre pupitre crée le nouveau fichier en premier. Un fichier illisible produit une alerte et bloque l’enregistrement. Le pupitre ne le remplace pas par les anciens réglages. Pour une reprise depuis une sauvegarde du compte, fermer les deux versions et restaurer les deux fichiers dans leur dossier d’origine. Un chemin de vues explicitement fourni par un outil ou un essai reste le seul utilisé par cet outil.

### Réglages des banques de presets

L’option `pool` des versions 7 et 8 accompagne la fenêtre, y compris lors d’un déplacement ou d’une restauration de la fenêtre par **↶**. Une banque fixe conserve le premier numéro visible. **Preset Pools** conserve aussi la première famille. Une fenêtre **Dynamic** remplace le premier numéro global par des positions propres à chaque famille. La page par défaut commence au numéro 1. Le redimensionnement recalcule la capacité autour du premier numéro choisi.

La source Color, le mode d’affichage et l’action par famille sont des préférences locales. Les choix standard sont omis. Les numéros vont de 1 à 65 535. Les listes par famille sont triées et sans doublon. L’action explicite de la banque Effets se limite à **None**, **At** étant son comportement initial. Aucune option ne contient de valeur de projecteur ou de commande à exécuter. Rappeler une vue rétablit les choix enregistrés et relit les cases du spectacle courant.

### Jeux de touches de Preset

Chaque fenêtre `preset_keys` désigne un des 24 jeux locaux de neuf touches. Un déplacement, un changement de taille ou l’échange de deux fenêtres conserve le numéro. L’absence de `key_bank` désigne toujours le jeu 1, y compris pour plusieurs fenêtres identiques dans un ancien fichier. Choisir un autre numéro dans **Edit View** permet de les séparer. Le choix d’un nouveau jeu est annulable avec la disposition.

Quand le poste mémorise au moins un autre jeu, la vue utilise la version 7 sur un écran, 8 sur plusieurs. La grille est en demi-cases. Le champ facultatif `key_bank` accepte un entier de 2 à 24 uniquement sur une fenêtre `preset_keys`. Les réglages du sélecteur restent lisibles. Les versions 1 à 6 ne sont pas converties à la lecture. Le chemin séparé `surface-views-panes.json` préserve le fichier de disposition de la 11.

Les Quickeys habituelles utilisent `surface-quickeys.json` et le premier jeu de Preset conserve `surface-preset-quickeys.json`. Les autres jeux utilisent un fichier par numéro, par exemple `surface-preset-quickeys-2.json`. Sa version 3 inclut le numéro `bank`, vérifié à la lecture. Un nouveau fichier n’apparaît qu’après confirmation d’une affectation. Si deux écrans affichent le même jeu, la modification sur l’un annule un appui ou une confirmation en attente sur ce jeu sur l’autre écran. Une ancienne révision du fichier doit être relue avant de reprendre l’édition.

### Contrôle de l’écriture

L’enregistrement prend le verrou local `surface-views-panes.lock` et, lors du premier enregistrement, `surface-views.lock`. Le pupitre écrit un temporaire dans le même dossier, le synchronise et le relit avant remplacement atomique. Si un autre poste a modifié le fichier depuis sa lecture, l’enregistrement est refusé. Relire les vues avant de réessayer. Si le remplacement a eu lieu mais que sa confirmation échoue, le nouveau fichier peut déjà être en place. Vérifier son contenu par une nouvelle lecture.

## Intégrer le modèle

`DisplayViews()` prépare les neuf vues initiales sans accès au fichier. `load()` lit les préférences et rappelle le premier bouton disponible. `slots` contient les boutons avec la première grille associée, `targets(slot)` donne les écrans, `panes` indique la grille affichée, `areas` conserve les sept brouillons et `modified` indique les écrans modifiés.

```python
from ui.surface_multiview import DisplayViews

views = DisplayViews()
views.recall(8)
group = views.at(8, 0)
views.edit(group.id, kind="history")
views.select_display(2)
views.add("dmx", 0, 0, 12, 8)
views.store(10, "Reprises", (1, 2))
views.recall(8)
assert views.at(8, 0).kind == "group"
views.recall(10)
assert views.at(8, 0).kind == "history"
assert views.areas[2][0].kind == "dmx"
```

Cet exemple reste en mémoire. Le pupitre applique `store_saved`, `delete_saved` et `reset_saved` à une copie, puis vérifie l’écriture locale avant de remplacer ses boutons. Un refus ou une confirmation perdue maintient les brouillons. Utiliser `reload_saved()` avant de réessayer. Les essais emploient un chemin JSON absolu dans un dossier temporaire.

## Vérifier sans matériel

Depuis la racine du projet, avec Python 3.10 ou plus récent, lancer les tests sans moteur ni écran.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp"
python3 -B tests/surface_views.py -v
python3 -B tests/surface_store.py -v
python3 -B tests/surface_arrange.py -v
python3 -B tests/surface_multiview.py -v
```
