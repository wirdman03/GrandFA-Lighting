# Créer et rappeler un preset au pupitre

Un preset fixe contient une valeur absolue ou relative pour un attribut. Une palette regroupe plusieurs émetteurs. Une case Dimmer peut aussi contenir un Phaser. Tous les projecteurs qui possèdent cet attribut peuvent l’utiliser. **Remplacer un preset peut changer la lumière immédiatement sur tous les appareils qui le référencent**, même hors de la sélection. Consulter les [usages du preset](references-presets.md) avant un remplacement en direct.

## Vue 2 · Preset

Dans **2 Preset**, un nouveau profil ouvre **Dimmer 1** en haut, **Selection Grid** à gauche et **Special Dialog** en mode CIE à droite. **Groups** reste directement accessible sur toute la largeur en bas. Touche **Color 4** pour changer la banque du haut. **Toutes les banques** te donne accès à **Groups**, **Dimmer**, **Position**, **Gobo**, **Color**, **Beam** et **Focus**. Les flèches verticales ou la molette donnent accès à **Control** et **Other**. **‹ Preset** ramène à la grille et au sélecteur de couleurs.

Les flèches horizontales changent les numéros. Touche un titre puis **Premier écran** pour revenir au début. Si une disposition avait déjà été enregistrée sur le bouton 2, elle reste prioritaire. Tu peux ajouter une banque avec **Add Window**.

Un clic droit, un Ctrl-clic sur Mac ou un appui prolongé de 550 ms ouvre le menu sur la case. Tu peux relâcher la touche sans rappeler la valeur. **Échap** ou la croix referme le menu. Une case libre autorise la création. Les actions disponibles sur une case occupée dépendent de son contenu et de ses liens. **Assign** choisit le geste pour la banque. L’affectation directe à un exécuteur reste à développer.

Dans cette version, tu peux aussi **garder le doigt posé** quand le menu apparaît. Sors de la case d’origine, glisse vers **Copy**, **Label** ou une autre commande disponible, puis relâche sur le bouton encadré de jaune. Un relâchement sans glissement laisse le menu ouvert. **Delete** ouvre sa confirmation. Un mouvement trop tôt, un changement de sélection ou une perte de focus annule le geste. Le [menu gestuel des banques MA](https://help.malighting.com/grandMA3/2.5/HTML/wvm_pool.html) sert de référence.

Avec **Copy** ou **Move**, touche une case libre encadrée en turquoise. Si le pavé numérique la recouvre, touche **Cases** pour le masquer. Tu peux viser une autre fenêtre de la même famille. Par exemple, une palette peut rejoindre une banque **Palettes** ouverte sur les numéros suivants. Le pavé revient avec le numéro proposé. Confirme avec **Copy** ou **Move**. Tu peux aussi saisir le numéro au clavier pour atteindre une autre page. **123** ou **Échap** retrouve le pavé. Aucune case ne change avant la confirmation.

- Une case de groupe rappelle sa sélection. Une case de preset applique les valeurs à la sélection compatible. Si tu pars sans sélection, touche une première fois pour sélectionner les projecteurs compatibles du patch et une seconde fois pour appliquer le preset. Une sélection mixte est d’abord réduite aux membres compatibles, dans leur ordre initial.
- Le trait supérieur est turquoise sans sélection, vert si tous les appareils sélectionnés ont les attributs nécessaires, jaune si certains en disposent et grisé si aucun ne convient. Sur un groupe, il décrit la part du groupe sélectionnée. Un compteur cyan sur un preset d’attribut indique le nombre de projecteurs du programmeur actif qui y font référence. Le compteur d’un groupe indique sa taille.
- Une case vide de la rangée **Dimmer** prépare par exemple `Store Preset 1.7` pour le numéro 7. Vérifie la ligne puis valide avec **Please**. Les presets d’attributs P partagent encore leurs numéros entre familles. La lettre **U** signale une valeur commune utilisable sur les profils compatibles. Les variantes globales par modèle et sélectives par appareil de la console de référence ne sont pas reproduites par cette banque.
- Touche le titre **Color** pour choisir la source. **Auto** donne la priorité aux palettes additives, dont RGBWA UV, puis aux couleurs RGB, puis aux presets d’un seul attribut. **Palettes**, **RGB** et **Channels** séparent ces trois catalogues. Le repère **W** indique une composante blanche non nulle. **W0** signale une remise à zéro du blanc au rappel. Une couleur RGB seule laisse le blanc en place. Les palettes de l’exemple SHEHDS rappellent explicitement le blanc, y compris à zéro.
- Le rappel d’un **preset RGB** utilise le mélange adapté à chaque appareil RGB ou CMY. Si la case annonce une compatibilité partielle, le premier appui limite la sélection aux appareils compatibles, sans écrire de couleur. Vérifie le nouveau groupe avant un deuxième appui. **Book** et le bouton **Apply** de l’éditeur de couleurs refusent un mélange incompatible pour toute la sélection.
- Pour essayer la vue dans le [spectacle SHEHDS](shehds-essais.md), choisis **Group 1**, **Color 1**, puis **Dimmer 3**. Le dimmer est à 10 %. **Dimmer 1** le ramène à zéro. Garde les sorties physiques désarmées pour la répétition.

Lors d’un rappel confirmé, le dessin des cases reste en place pendant la relecture.
Les cases attendent les données à jour avant d’accepter un autre toucher. La rétention
visuelle est bornée à 1,5 seconde et expire si le processus, la page ou le mode change.
Elle ne contrôle pas les niveaux DMX.

## Déplacer les fenêtres directement

Sur la page **2 Preset**, tu peux changer la disposition sans quitter les commandes du pupitre. Si tu vois la vue temporaire **Toutes les banques**, touche d’abord **‹ Preset**. Si le poste a conservé une ancienne présentation, tu peux retrouver la disposition à quatre fenêtres par **Edit View → Départ → Store View → Enregistrer**. Ce choix remplace la disposition du bouton 2 sur cet écran.

| Geste dans la vue | Résultat |
| --- | --- |
| Touche **×** en haut à droite d’une fenêtre | Ferme cette fenêtre. Les presets, les groupes et les projecteurs restent dans le spectacle. |
| Glisse le titre de la fenêtre | Déplace la fenêtre sur la grille. Pour une banque, glisse son nom ou la poignée **≡** à droite. |
| Tire le coin rayé en bas à droite | Agrandit ou réduit la fenêtre dans l’espace libre. |
| Maintiens le titre et effectue un second appui à l’endroit voulu pour le coin inférieur droit | Redimensionne la fenêtre si le système transmet ce second contact. Le clic secondaire sur la surface utilise le même geste. |
| Double-clique sur le titre, ou sur la poignée pour une banque | Agrandit la fenêtre dans le plus grand rectangle disponible qui contient sa position actuelle. |
| Touche une zone vide ou trace un rectangle | Ouvre **Add Window** à cet emplacement et propose les types qui tiennent dans la zone. |
| Appuie sur **Échap** pendant le glissement | Abandonne le geste. |
| Touche **↶** ou **↷** dans le bandeau du haut | Annule ou rétablit une modification de fenêtres. Ces flèches gardent jusqu’à 32 changements et laissent les valeurs du spectacle intactes. |
| Touche **Store View** dans ce bandeau et confirme | Retrouve les mêmes fenêtres en rappelant la vue 2 après une relance. |

**Garde ta disposition de départ.** Dans cette version, touche le **+** du bouton de vue 10 s’il est libre, saisis par exemple « Mes couleurs » et confirme avec **OK**. Déplace ou ferme des fenêtres dans cette copie. **Store View** indique le bouton 10 avant d’enregistrer. Le bouton **2 Preset** rappelle toujours la disposition de départ. Les jeux de raccourcis de même numéro restent partagés. Choisis un numéro différent pour créer des touches propres à la copie.

Essai rapide sans modifier le spectacle. Ferme **Selection Grid**, déplace **Special Dialog** vers la gauche par son titre, agrandis-le par son coin, puis trace un rectangle dans l’espace libre et choisis **Fixture Sheet**. Les flèches du haut permettent de revenir à la disposition de départ. Tant que la vue est modifiée, une confirmation protège le rappel d’une autre disposition.

Les fenêtres suivent une grille locale de douze colonnes et huit rangées. Les petits points indiquent les demi-cases. Les banques se dimensionnent par cases entières. Une **Fixture Sheet** peut descendre à 3 × 2 cases. Une fenêtre peut rétrécir pour tenir dans la place libre. Si la taille minimale reste impossible, elle garde son emplacement précédent. La [gestion des fenêtres grandMA3 2.5](https://help.malighting.com/grandMA3/2.5/HTML/wvm_rearrange.html) sert de référence pour les gestes. La taille minimale de chaque fenêtre est décrite dans le [tableau des types de fenêtres](vues-console.md).

Pour retrouver une teinte par son nom ou son numéro, touche [Book](couleur-surface.md#choisir-une-couleur-dans-book) dans la fenêtre **Special Dialog**.

### Choisir les raccourcis d’un sélecteur

1. Sur **2 Preset**, touche le petit carré **•••** à gauche du titre de **Special Dialog**. Dans **Color**, choisis le mode de cette fenêtre et les réglages CIE ou Fader.
2. Ouvre **Edit Title Bar**. **Mode** affiche ou masque les onglets sans perdre leur ordre. Les boutons **Constant Brightness** et **Color Space** règlent la présence des deux commandes au-dessus des faders CIE. Les encodeurs restent accessibles.
3. Touche les noms dans **Boutons visibles** pour les ajouter ou les retirer. Les flèches sous les noms déplacent un bouton. Pour garder seulement **CIE** et **Book**, coupe **Wheel**, **HSB** et **Fader**. Même avec tous les onglets masqués, le carré rouvre les réglages.
4. **OK** applique le choix à cette fenêtre. **Annuler**, **Échap** et la croix du dialogue abandonnent le brouillon. La croix sur la fenêtre elle-même la ferme. **Reset** rétablit les boutons d’origine. Pour retrouver les réglages après relance, confirme **Store View**.

Cette organisation reprend l’accès par le coin supérieur gauche et le réglage de la barre décrits dans le [manuel du Color Picker de grandMA3](https://help.malighting.com/grandMA3/2.5/HTML/operate_color_picker.html). Lanterne conserve son propre nuancier et ses calculs de couleur. Changer la disposition n’applique aucune couleur à la sélection.

### Retrouver les fenêtres sur une ancienne page Preset

Dans **2 Preset**, le bouton **Familles** répartit les banques en rangées. Groupes, couleurs, intensité, position, gobos et faisceau restent visibles à gauche. Le sélecteur de couleurs et la grille de sélection occupent la droite. **Dynamique** ramène la disposition compacte. Ces raccourcis apparaissent sur les dispositions de départ pour préserver les pages que tu as composées. **↶** et **↷** permettent de comparer les dispositions. **Store View** conserve ton choix.

Les noms de presets comme Triangle, Étoile, Cercle ou Croix donnent un repère visuel sur la case de gobo. Ce dessin sert à retrouver le preset. Pour identifier un motif physique, vérifie la table du projecteur et le mode utilisé.

Si **2 Preset** s’ouvre sur l’ancienne banque pleine page, touche **Fenêtres** à côté de **Edit View**. Tu peux essayer la banque dynamique, **Selection Grid**, **Special Dialog** et **Groups** en conservant ton spectacle. **↶** retrouve l’ancienne disposition, **↷** rétablit l’essai. **Store View** mémorise la disposition choisie.

Sur cette même ancienne page, tu peux aussi tirer directement le coin inférieur droit de la banque, la déplacer ou la fermer. Ces gestes n’effacent aucune case. Une vue personnalisée et les vues partagées sur plusieurs écrans conservent leurs réglages.

### Garder deux sélecteurs ouverts

1. Dans **2 Preset**, réduis **Selection Grid** avec son coin rayé pour laisser quatre colonnes libres au milieu, entre la sélection et le diagramme.
2. Trace un rectangle dans cet espace et choisis **Color Picker**. Sur ce nouveau sélecteur, touche **Book**. L’autre garde son onglet **CIE**.
3. Touche **CIE** à droite pour reprendre ses encodeurs. Quand plusieurs sélecteurs sont ouverts, le trait jaune indique celui qui répond. Les deux suivent la même sélection de projecteurs.
4. Touche **Store View → Enregistrer** pour retrouver les deux fenêtres et leurs réglages à la prochaine ouverture. Un changement d’onglet seul ne demande aucune confirmation quand tu quittes la vue. Si tu ne l’as pas enregistré, rappeler la vue rétablit l’onglet mémorisé.

Fermer un sélecteur laisse ses voisins en place. **↶** restaure la fenêtre avec ses réglages. Les [préférences des sélecteurs](vues-console.md#réglages-des-sélecteurs-de-couleurs) sont locales au poste. Elles ne se chargent pas avec une cue.

### Garder deux banques Color à des endroits différents

1. Sur **2 Preset**, ajoute deux fenêtres **Presets → 4 Color** dans des zones libres.
2. Touche le titre de gauche puis **Palettes**. Touche le titre de droite puis **RGB**. Utilise les flèches pour choisir les numéros visibles dans chaque fenêtre.
3. Rouvre un titre pour choisir **Text**, **Symbol** ou **Text and Symbol**. Pour consulter la banque sans rappeler de case au toucher, choisis **None**.
4. Touche **Store View → Enregistrer**. Rappelle **2 Preset** pour retrouver le premier numéro, la source et les actions de chaque banque. Le nombre de cases autour de ce numéro dépend de la taille de la fenêtre.

Sur **Dynamic**, chaque famille retrouve son propre premier numéro. **Premier écran** revient au début de la famille affichée. Pour conserver ce retour à la première page, utilise à nouveau **Store View**. Un changement de page ou d’affichage seul peut être abandonné en rappelant la vue sans confirmation. Les raccourcis temporaires **Toutes les banques** et **Effets** ne remplacent jamais les réglages de la banque dynamique.

### Utiliser le bandeau inférieur

Avec **Special Dialog → CIE**, le bandeau indique **x**, **y**, **B** et **Q**. Sur une sélection RVB compatible, glisse verticalement sur x, y ou B et relâche dans la même colonne. La molette ajuste aussi la valeur. **Maj** affine le réglage. Le geste écrit le mélange RVB en une opération et garde le dimmer, le blanc et les autres émetteurs indépendants. **Q** reste indisponible faute de données spectrales. Les valeurs et le diagramme sont théoriques.

**Mode CIE** ramène les encodeurs d’attributs. Touche de nouveau **CIE** pour revenir au mélangeur. Avec assez de place, quatre rangées de touches des dix premiers exécuteurs de l’aile occupent la gauche du bandeau. Le bouton **Wing** ouvre **Playbacks** pour accéder aux faders et à l’ensemble de l’aile. Sur un petit écran, utilise directement **Playbacks**. Une commande d’exécuteur agit sur la lecture.

## Composer la page Preset

Ouvre **2 Preset → Edit View**. La grille représente les fenêtres de cette page. Le spectacle, les autres boutons de vue et les sorties restent indépendants de cette édition.

| Geste | Résultat |
| --- | --- |
| Touche **New** | Vide le brouillon. **Départ** propose la banque dynamique, la grille de sélection, le sélecteur de couleurs et les groupes. **Banques** propose les rangées de presets. |
| Touche une case libre ou trace un rectangle | **Add Window** propose les fenêtres compatibles avec la place disponible. Tu peux aussi lui laisser trouver une zone libre. |
| Touche un panneau puis **Remplacer** | Change son contenu en conservant son emplacement. |
| Glisse un panneau | Déplace sa fenêtre. Si la destination est occupée et que chaque fenêtre tient à la place de l’autre, leurs emplacements sont échangés. |
| Tire l’angle inférieur droit | Modifie la taille. Une taille insuffisante ou un chevauchement conserve l’état précédent. |
| Touche la **×** d’une fenêtre ou **Delete** sur la sélection | Retire cette fenêtre de la disposition. **Undo** et **Redo** permettent d’annuler ou de rétablir ce changement. |
| Touche **Store View** puis **Enregistrer** | Remplace la disposition de **2 Preset** sur l’écran concerné. Les autres écrans et le bouton 1 restent en place. |
| Touche **Fermer** ou **Échap** | Permet d’abandonner le brouillon sans remplacer la disposition enregistrée. |

Pour retrouver une couleur, des positions et des groupes sur une seule page, essaie **New**. Trace une rangée en haut sur les douze colonnes et choisis **Color** dans **Presets**. Sur la rangée suivante, ajoute **Position**. Utilise ensuite la zone restante pour placer **Selection Grid**, **Fixture Sheet** ou **Special Dialog** via **Color Picker**. Un glissement sur les cases permet de choisir la taille dès le départ. Les outils externes qui ouvrent leur propre fenêtre ne peuvent pas être inclus dans la grille.

### Garder des touches sur Preset

1. Dans **Edit View**, touche **+ Preset Keys**. Si la place le permet, Lanterne réserve la rangée du bas sans supprimer de fenêtre. Tu peux aussi dessiner une autre zone puis choisir **Presets → Preset Keys**.
2. Touche **Affecter**, sélectionne une case et choisis une commande ou un bouton dans **Vues**. Par exemple, affecte la vue 4 à une touche pour rappeler **Phaser** sur un profil neuf.
3. Valide par **Affecter** ou **Remplacer** puis confirme si nécessaire. **Store View** mémorise ensuite la position de la rangée.

Pour garder **deux rangées différentes**, touche encore **+ Preset Keys**. Lanterne prend le premier numéro de jeu libre sur la page. Les neuf touches d’un jeu encore inutilisé sont vides. Essaie par exemple **Phaser** en deuxième position du premier jeu et **3D** en deuxième position du suivant.

- Pour réutiliser un jeu, sélectionne sa fenêtre dans **Edit View**, touche **Jeu** et choisis son numéro. Les numéros grisés sont déjà visibles ailleurs dans cette disposition. Les autres vues et écrans du même poste peuvent rappeler un jeu par son numéro.
- Touche le titre pour modifier les affectations ou glisse-le pour déplacer la fenêtre. Tire le coin pour adapter sa taille. Si la rangée devient étroite, les touches se répartissent sur plusieurs lignes ou se parcourent avec la flèche **›**.
- Un voyant blanc repère la vue courante, Align actif ou l’éditeur Phaser affiché. Le gris signale le dernier mot de commande encore dans la ligne. Les chiffres gardent le voyant éteint. Une vue devenue indisponible porte un voyant rouge.
- Fermer une fenêtre conserve les affectations. **Undo** dans l’éditeur rétablit la disposition précédente. **Store View** enregistre le numéro choisi et la position de chaque fenêtre.
- Les **Quickeys** habituelles de Dimmer restent indépendantes. Tu peux choisir parmi 48 touches de commande et les dix emplacements de vue. Les noms suivent le renommage des vues. Une touche vide ouvre le choix sans lancer de commande.

**Confirmer une affectation l’enregistre immédiatement** pour toutes les vues qui utilisent le même jeu, même si tu abandonnes le brouillon de fenêtres. Le spectacle ne transporte pas ces raccourcis. Referme puis rouvre Lanterne et touche **2 Preset** pour retrouver les rangées enregistrées. Les [fichiers locaux](vues-console.md#jeux-de-touches-de-preset) du premier jeu et des Quickeys ordinaires restent partagés avec la 11.

## Choisir le geste au toucher

Touche le titre turquoise d’une famille. Dans les options de cette
banque, choisis le comportement d’une case lorsque la ligne de commande
est vide. Le choix vaut pour cette famille dans cette fenêtre. Les autres
fenêtres et les groupes restent indépendants. **SelFix/At** est le choix initial des banques de presets. Dans cette version, **Store View** garde le choix pour les prochains rappels de cette vue. Le journal du spectacle reste inchangé.

| Action | Premier geste | Valeur dans le programmeur |
| --- | --- | --- |
| **SelFix/At** | Sans sélection, sélectionne les appareils compatibles. Avec une sélection mixte, garde les compatibles. Touche ensuite la case pour le rappel. | Lie le preset à la sélection. |
| **At** | Demande une sélection entièrement compatible. Le geste ne sélectionne jamais d’autres appareils. | Garde les mêmes liens que SelFix/At. |
| **SelFix/Extract** | Même sélection en deux temps que SelFix/At si nécessaire. | Copie les niveaux. Une édition ultérieure du preset ne les change plus. |
| **None** | Un toucher seul ne déclenche aucune action, y compris sur une case vide. | Conserve le programmeur. Une commande explicite comme Label reste disponible. |

Le coin gauche du titre indique **At**, **X** pour Extract ou **–** pour None.
Pour comparer, rappelle le Dimmer 3 avec **SelFix/At**, puis avec
**SelFix/Extract**. Le niveau reste identique au moment de la copie. Le
lien disparaît pour les projecteurs concernés. **Undo** rétablit le lien.
Les palettes additives tiennent compte des décalages et des niveaux
limités à la plage de chaque composante. Une couleur simple de la banque
RGB est déjà une copie. Elle conserve le blanc dans les deux modes.

Le geste associé à une ligne vide s’inspire des actions de la
[banque de presets](https://help.malighting.com/grandMA3/2.5/HTML/presets_pools.html).
Dans Lanterne, **At** refuse aussi les sélections partiellement compatibles
pour éviter de n’affecter qu’une partie d’un groupe à l’insu de l’opérateur.

Le protocole du pupitre accepte `POOLTOUCH ticket révision banque numéro`
avec le suffixe facultatif `AT` ou `EXTRACT` sur P, C et G. Le serveur
contrôle la cible et la révision. Une sélection préalable renvoie
`SELECT`, une extraction effective `EXTRACT` et un rappel simple `APPLY`.
La commande native résolue reste seule dans le journal. L’option None
n’envoie aucune commande.

## Enregistrer une couleur sur une case libre

1. Sélectionne un appareil ou un groupe homogène. Dans **Color**, règle ses émetteurs. Pour le PAR à six canaux, règle le rouge et l’UV à 50 %, le vert, le bleu, le blanc et l’ambre à zéro. Le dimmer peut rester à zéro pendant la préparation. L’UV et l’ambre ont des valeurs indépendantes de la pastille RGB.
2. Ouvre **2 Preset → Color 4**. En source **Auto** ou **Palettes**, fais un clic droit sur la case libre numéro 4, puis **Store**. Un toucher court sur la case libre prépare aussi `Store Palette 4`. Valide avec **Please**. Tu peux encore utiliser **Store Color** dans le titre de la banque.
3. Dans le menu de la case, touche **Label** pour lui donner un nom. Rappelle-la ensuite pour mettre le programmeur en référence. Le dimmer et les autres familles restent inchangés.

Les projecteurs doivent partager les mêmes émetteurs et niveaux additifs. Au moins une composante doit être programmée. Un canal non saisi peut être enregistré à zéro si son repos vaut zéro et si les réglages et les sources du moteur garantissent ce niveau. En cas de doute, écris explicitement chaque zéro. Un effet, une correction relative ou un lien étranger peut empêcher la capture. **Undo** retire ensemble la palette et ses presets d’attributs. Le changement de nom a sa propre annulation.

### Modifier une couleur déjà liée

1. Rappelle la case sur une sélection compatible. Modifie les composantes voulues en **Absolute**. Tu peux conserver les liens de cette même palette sur les autres composantes.
2. Rouvre le menu de la case et touche **Store**. Compare les anciennes et les nouvelles valeurs en unités de 0 à 65 535. La dernière ligne indique les liens concernés et le nombre de cues distinctes. Le décompte porte sur les composantes qui changent.
3. Choisis **Cancel** pour revenir, ou **Overwrite** pour valider ensemble les modifications. **La restitution peut changer immédiatement.** Une nouvelle révision ou une lecture expirée impose de relire la case. Une seule annulation rétablit les valeurs précédentes.

Une valeur extraite reste fixe. Une exception locale écrite en dur garde sa valeur. Un décalage lié suit sa source. Le test `surface_color_review` couvre une case à six émetteurs, dix cues liées et une cue extraite. Avec quatre composantes modifiées, il compte 39 références sur les dix cues, puis vérifie l’annulation, le rétablissement et la réouverture.

### Enregistrer un mouvement d’intensité

Dans **Phaser**, prépare un **1D DIM** en absolu puis touche **Store**. Choisis une case Dimmer libre, vérifie le nom et confirme. Sauvegarde le spectacle. Pour le rappeler après réouverture, sélectionne les appareils dans l’ordre voulu puis touche la case dans **2 Preset → Dimmer 1**. Les pas, transitions, paramètres de vitesse et de phase sont conservés. La création de la case seule ne lance pas le mouvement. Les autres formes ont des possibilités différentes, détaillées dans le [catalogue des effets](effets-reference.md).

### Enregistrer le résultat d’un modèle dans Effets

Tu peux commencer avec les [cinq cases de l’exemple](effets-reference.md).

Depuis **2 Preset → Effets**, touche une case libre. Un clic droit ou un appui long propose aussi **Store** dans le menu de la case. Choisis un modèle, par exemple **Presets → Dimmer → Chenillard fondu**, puis ajuste sa vitesse ou son sens. **Test** reste un aperçu. **Store · E.4** ouvre la confirmation pour la case 4. Vérifie le nom et appuie sur **Store**. Fermer le catalogue ou annuler la confirmation laisse la case vide. La confirmation écrit le modèle dans le spectacle sans le lancer.

L’autre chemin part de **4 Phaser → Effets**. Choisis un modèle, puis **Store · Effets** pour obtenir une case libre. Un chenillard enregistré ainsi s’adapte au nombre de projecteurs du prochain rappel. **Store · Dimmer** reste proposé séparément pour un cycle absolu d’intensité convertible, avec sa phase et son écart fixes.

Après sauvegarde et réouverture du spectacle, sélectionne les appareils dans l’ordre voulu et touche la case **Effets**. Ce geste applique l’effet au programmeur en direct. Pour une première vérification, garde les sorties externes désarmées. Une sélection mixte incompatible est refusée en entier. Un effet RGB neutralise les autres émetteurs additifs reconnus, dont le blanc, l’ambre et l’UV. L’intensité reste indépendante. Un XGroup de huit demande au moins huit appareils.

Sur une case occupée, clic droit ou appui long ouvre le menu de la case sans la lancer. Utilise **Label** pour la renommer, **Copy** ou **Move** pour choisir une destination libre et **Delete** pour retirer la case après confirmation. Ferme la fenêtre ou utilise Échap pour abandonner le geste. Les changements de bibliothèque du spectacle s’annulent avec **Oops**.

Les boucles et allers-retours restent au programmeur. Les tours uniques de gradateur et les retours de couleur jouent un seul passage au-dessus des valeurs courantes. À la fin, tu retrouves la valeur qui aurait été jouée à cet instant. Tu peux enregistrer ces modèles sans lancer le passage. La sauvegarde garde la case et son nom. Elle ne redémarre jamais un passage temporaire lors du chargement. Les anciens moteurs antérieurs ne lisent pas la nouvelle banque. Travaille sur une copie du spectacle.

Le bouton **Effets** remplace temporairement la banque dynamique sur la vue Preset de départ. Retrouve celle-ci avec **Dimmer 1** ou **Color 4**. Pour laisser la banque visible à côté des autres, dessine une fenêtre **Presets → Effets** dans une zone libre et enregistre la vue. Les cases appartiennent au spectacle, la disposition au pupitre. Voir les [limites et cas d’essai](effets-reference.md).

### Format de sauvegarde de la couleur

La commande de contrôle `POOLSTORE ticket révision G numéro` n’entre pas dans le journal. Le moteur choisit le plus haut bloc contigu de P libres, à l’écart du numéro de la palette G. Le journal contient une seule ligne explicite comme `PALETTE 10 RGBW 65532 28784 4343 65535 0`. La relecture réutilise ces quatre numéros sans rechercher de nouvelles cases. La modification ultérieure d’un P se répercute sur ses références. Une suppression manuelle de la seule palette conserve les P. Les anciennes versions dépourvues de cette commande ne peuvent pas rouvrir le journal ainsi créé. Travaille sur une copie.

## Choisir ce que montrent les cases

Touche un titre de preset et choisis **Text and Symbol** pour voir le nom et la pastille, **Text** pour privilégier le nom ou **Symbol** pour agrandir la pastille. Une case sans symbole garde un repère textuel. Les numéros, les indicateurs de compatibilité et les compteurs restent visibles. L’option appartient à la fenêtre ouverte, y compris en mode Dynamic. Elle ne modifie ni le spectacle ni les autres fenêtres. Ces choix suivent les [options de présentation documentées des banques](https://help.malighting.com/grandMA3/2.5/HTML/presets_pools.html).

## Voir les projecteurs et les presets sur le même écran

Depuis le bouton **2 Preset** d’origine, touche le titre turquoise **Dimmer**, puis **Fixture Sheet + Presets**. Les projecteurs occupent le haut de l’écran. **Groups**, **Dimmer**, **Color** et **Position** se placent en dessous. Pour conserver cet écran sur un bouton libre, utilise par exemple `Store View 10 "Mon PAR"` si le numéro 10 est libre. Pour revenir à la présentation initiale, rappelle **2 Preset** puis confirme l’abandon de la disposition provisoire. Le spectacle reste inchangé.

Sur un écran étroit, ouvre **2 Preset**, touche un titre de banque puis **Fixture Sheet + Dynamic**. La rangée **Groups** reste en place. Choisis **Dimmer**, **Position** ou **Color** dans la barre des encodeurs. La fenêtre marquée **DYN** affiche la famille courante et retrouve la page que tu y avais laissée. Changer de famille ne rappelle aucun preset. Pour placer cette fenêtre seule, choisis **Add Window → Presets → Dynamic**. Les réglages de chaque fenêtre restent indépendants.

Pour composer ton propre écran, touche une zone libre ou dessine un rectangle sur la grille. Dans **Add Window → Presets**, choisis **Preset Pools** pour toutes les familles, **1 Dimmer** pour les niveaux ou **4 Color** pour les couleurs. Chaque banque garde sa propre page tant que la disposition reste ouverte. Dans une famille, les cases se suivent de gauche à droite et continuent à la ligne suivante. Les flèches ou la molette changent de page. Si un bouton est grisé, agrandis le rectangle. La grille complète demande quatre colonnes sur trois rangées et une famille tient dans deux sur deux ou six sur une.

GrandFA mémorise les types de fenêtres et leur position. Dans cette version, **Store View** inclut aussi les [réglages de chaque banque](#garder-deux-banques-color-à-des-endroits-différents). Un rappel relit les cases du spectacle ouvert. Les valeurs, les sélections et les commandes restent hors de la disposition.

La disposition de Lanterne s’appuie sur les [gestes et indications des banques de presets](https://help.malighting.com/grandMA3/2.5/HTML/presets_pools.html) et les [exemples graphiques du manuel](https://help.malighting.com/grandMA3/2.5/Storage/grandma3-user-manual-publication/img/grandma3_quick_start_guide/qsg_13_presets_v2-5.png). L’ordre des rangées est un choix de Lanterne. La vue par défaut exacte de toutes les versions de référence reste à comparer.

La lecture interne `POOLVIEW` est bornée à 48 numéros, soit 192 objets. Un rappel `POOLTOUCH` exige la révision de la page lue. Le moteur prépare la sélection ou le rappel sur sa copie de travail et enregistre la commande native dans le journal. Une réponse perdue n’entraîne aucune répétition. Les essais `tests/pool_view.py` et `tests/surface_preset_pools.py` couvrent les refus, la panne d’enregistrement automatique, les gestes, les couches, l’annulation et la réouverture sur moteur isolé.

## Nommer une case

Touche le titre d’une banque, puis **Label** et une case occupée. Vérifie la cible en haut du clavier. **Palette 1** et **ColorPreset 1** peuvent occuper le même numéro et porter deux noms différents. Saisis le nom puis **OK**. La croix annule. **Clear** puis **OK** retire le nom. Une case vide ou un changement de spectacle pendant la saisie bloque le geste.

Le nom est conservé dans le spectacle, y compris après une modification de la valeur. Une suppression libère le numéro et retire le nom. **Undo** et **Redo** s’appliquent aussi au renommage. Le nom s’affiche sur les cases de la vue Preset et des fenêtres de banques. Si le texte est raccourci, le survol donne le nom complet. Un trait cyan sous une case nommée indique les références du programmeur. Le détail au survol en donne le nombre.

La [ligne de commande](commandes-surface.md#créer-et-nommer-des-objets) accepte par exemple `Label Preset 1.3 "Accueil"`. La famille doit correspondre à l’attribut. Les noms sont limités à 80 octets UTF-8. Les commandes de rappel conservent les numéros. Pour un spectacle contenant des noms de cases, garde une version de Lanterne qui comprend ces commandes.

La variante `POOLVIEW ticket premier nombre NAMES` ajoute au besoin le suffixe `~` suivi du nom en hexadécimal UTF-8 à chaque case. La page complète reste inférieure à 40 Kio avec 192 noms de 80 octets. La lecture sans suffixe conserve son format compact. La réponse entière est refusée si un nom ou une case est mal formé. Le changement passe par `PARTEDIT` et la vérification de la révision avant toute écriture.

Le pupitre et le [serveur MCP](mcp-protocole.md#préparer-une-palette-sans-changer-la-lumière) emploient `POOLVIEW ticket premier nombre MODES`. Cette variante inclut les noms. Elle distingue `G@id@RGB@RRRRGGGGBBBB@compatibles` et `G@id@RGBW@RRRRGGGGBBBBWWWW@compatibles`. Chaque composante occupe quatre chiffres hexadécimaux. Un nombre de composantes incohérent invalide la page entière. Les anciennes variantes gardent les quatre composantes, avec un zéro de remplissage pour les palettes RGB.

## Exemple avec le preset 7

Avec deux projecteurs numérotés 1 et 2 qui possèdent un dimmer, envoyer chaque saisie séparément.

| Saisie | Résultat |
| --- | --- |
| `1 + 2 At 40` | Place les deux dimmers à 40 %. |
| `Store Preset 1.7` | Crée le preset 7 avec la valeur commune de dimmer. Les valeurs manuelles restent fixes et actives. |
| `At Preset 1.7` | Lie les deux dimmers au preset 7. |
| `Store Cue 1` | Si la cue est libre, enregistre les liens dans la séquence choisie. |
| `ClearAll` | Vide le programmeur courant. |
| `Preset 7` | Sélectionne tous les appareils compatibles du patch, y compris dans les autres univers. |
| `At Preset 7` | Applique le lien à la sélection entière. |
| `1 At 60` | Règle le premier dimmer manuellement à 60 %. |
| `Store Preset 1.7 /Overwrite` | Remplace la valeur du preset 7. Les références déjà présentes dans la cue suivent ce changement. |

Le manuel 2.5 distingue [Preset](https://help.malighting.com/grandMA3/2.5/HTML/keyword_preset.html), qui sélectionne, et [At](https://help.malighting.com/grandMA3/2.5/HTML/keyword_at.html), qui rappelle la référence. Pour le [toucher d’une case](https://help.malighting.com/grandMA3/2.5/HTML/presets_use.html), le moteur sélectionne les appareils compatibles si la sélection est vide. Avec une sélection, il applique le lien. Une sélection partiellement compatible est refusée en entier. La saisie explicite `Preset 7` remplace toujours la sélection et sa grille, sans activation cyclique au fil des répétitions de [SelectFixtures](https://help.malighting.com/grandMA3/2.5/HTML/keyword_selectfixtures.html).

Les raccourcis sont `Pr`, `A Pr`, `S Pr` et `/O` pour [le remplacement](https://help.malighting.com/grandMA3/2.5/HTML/ok_overwrite.html). [Store](https://help.malighting.com/grandMA3/2.5/HTML/keyword_store.html) seul avec une adresse de preset crée uniquement une nouvelle entrée. Le remplacement exige une entrée existante de même attribut et de même couche. Le mode aveugle permet de créer un nouveau preset global et de travailler sur sa sélection privée. Il interdit le remplacement global par ce geste.

## Adresse et filtre

Lanterne possède **une seule liste de numéros de 1 à 65535**. Le numéro seul, par exemple `7`, est une forme locale. Le préfixe de `1.7` filtre les données à la création et vérifie la famille au rappel. `4.7` ne désigne donc aucune autre case libre si le numéro 7 est déjà occupé par un dimmer.

Le tableau donne la correspondance choisie pour les attributs de Lanterne, d’après l’[ordre des familles par défaut](https://help.malighting.com/grandMA3/2.5/HTML/presets.html) et le [principe du filtre de création](https://help.malighting.com/grandMA3/2.5/HTML/presets_create.html). Les noms d’attributs et leur affectation concernent le modèle local.

| Préfixe | Famille | Attributs acceptés |
| --- | --- | --- |
| 1 | Dimmer | DIM |
| 2 | Position | PAN, TILT |
| 3 | Gobo | GOBO, GOBOROT, GOBO2, GOBOROT2 |
| 4 | Color | R, G, B, W, A, LIME, UV, C, M, Y, CTO, CTB, CCT, COLOR, COLOR2 |
| 5 | Beam | IRIS, FROST, PRISM, PRISMROT, STROBE, SHUTTER |
| 6 | Focus | ZOOM, FOCUS |
| 7 | Control | CONTROL |

Les autres attributs natifs restent utilisables avec le numéro seul. Les familles personnalisées, les pools All, Shaper et Video, l’adressage par nom, les listes de presets, les temps et les modes sélectifs ou par modèle ne sont pas représentés. Pour réunir plusieurs attributs, utiliser les palettes de Lanterne.

## Règles de stockage

Le moteur considère uniquement les appareils sélectionnés dans le programmeur courant. Après filtrage par famille, chaque appareil doit apporter **exactement une couche active fixe**, avec le même attribut, le même type absolu ou relatif et la même valeur. Un zéro écrit compte. `ADJUST` fournit une couche relative, tandis que le trim direct `REL` est exclu. Une rampe hétérogène, un appareil sans source active, un couple PAN et TILT, plusieurs composantes RVB, un effet ou un lien dans le périmètre retenu font échouer le geste entier.

`USE 7 COPY` permet de demander explicitement une copie fixe avant une nouvelle création. Le [guide de référence des presets](https://help.malighting.com/grandMA3/2.5/HTML/qsg_presets.html) décrit la mise en référence des valeurs. Ici, la création conserve les valeurs manuelles et leur activité. Utiliser `At Preset 7` avant de stocker une cue à lier. La modification de la valeur d’un preset conserve les liens et les décalages existants. Les valeurs copiées restent fixes.

## Contrat de la surface

Le module pur `ui/surface_presets.py` expose `translate_preset(text, revision)` et `touch_preset(address, revision)`. La révision entière provient de la dernière vue `SURFACE` validée de la connexion en cours. Appeler le traducteur de presets avant celui des [gestes du programmeur](gestes-programmeur.md). Seul un retour `None` transmet la ligne d’origine au traducteur suivant. Une erreur arrête la saisie. Préserver les ordres natifs `PRESET n [REL] attribut valeur` et `USE n`.

Le contrôleur envoie une seule ligne `PROGEDIT rév PRESETKEY action adresse`. Les actions sont `SELECT`, `AT`, `TOUCH`, `STORE` et `OVERWRITE`. Le moteur vérifie la révision puis lit la sélection, les couches actives et le preset dans le même traitement. Après un refus de révision, actualiser la vue et attendre un nouveau geste. Aucune répétition automatique, notamment à la reconnexion. Pour un remplacement confirmé dans l’interface, conserver la révision initiale jusqu’à l’envoi.

La réponse de succès et l’entrée du journal sont les commandes natives résolues `SELECT …`, `USE n` ou `PRESET n [REL] attribut valeur`. Le geste ajoute une seule entrée annulable. Aucune commande `PRESETKEY` ne s’exécute directement, en macro ou au rechargement. La liste des appareils compatibles est ordonnée par identifiant croissant et comprimée en plages contiguës. Si l’ordre résolu dépasse 4096 caractères, le moteur refuse la sélection entière.

## Vérifier localement

```sh
cargo test --offline --locked -j1 --test preset_key
python3 -I -S -B -X utf8 tests/surface_presets.py --engine target/debug/lanterne
```

Sans `--engine`, le test cherche le binaire de production sous `target/release`, avec le suffixe `.exe` sous Windows. Il lit les vues réelles du moteur par ses flux standard, compare les 512 octets des univers 3 et 9 et vérifie le journal complet. Le parcours simule notamment un changement de sélection, un rappel tactile, une modification liée, une annulation et une réouverture. Aucun matériel ni événement graphique n’est nécessaire.
