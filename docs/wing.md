# Exécuteurs du pupitre

Ouvrir **Vues → Exécuteurs**. La fenêtre présente les huit premières touches de la page active du moteur. Les flèches changent de page et **Aller…** choisit directement une page entre 1 et 65 535. Les affectations persistent dans le spectacle. Les lectures lancées par GO continuent lors du changement de page. Les [maintiens Temp](temp.md) depuis **F5** sont libérés.

## Affectation et conduite

1. Créer des cues, puis utiliser **Affecter** sur une piste. Saisir par exemple `2:3` pour la troisième cue de la séquence 2. Pour libérer une case, saisir « - » puis confirmer. Le pupitre indique l’affectation à retirer. Une cible inchangée ne produit aucune édition.
2. **GO** démarre la cue affectée. Le numéro s'affiche en vert quand cette cue est active. **STOP** arrête la séquence associée, même si une autre cue de la séquence est en cours.
3. Le pourcentage en haut de piste donne le niveau du fader de séquence. La valeur en bas indique la position de la commande de 0 à 65 535. Une flèche indique le sens pour rejoindre le niveau courant. Après changement de page, la position reste en place. L'envoi `EXEC 1 MOVE 32768` n'agit sur le niveau qu'en cas d'égalité ou de franchissement de la cible. Le point vert signale la prise en main. Le niveau ainsi piloté est transitoire. Pour inscrire une valeur dans le spectacle, utiliser par exemple `FADER 2 32768`.
4. Maintenir **FLASH** ou **SOLO** à la souris. Au clavier, dans la fenêtre active, utiliser A, S, D, F, J, K, L, M pour les pistes 1 à 8. Maj associée à une lettre déclenche SOLO. Plusieurs touches peuvent rester enfoncées. La plus haute intensité des impulsions ciblant le même appareil l'emporte. En présence de SOLO, les appareils hors de toutes les impulsions reçoivent zéro sur cette couche. Les autres couches du moteur restent actives.

Le relâchement de chaque touche vise sa page, son emplacement et son appui d’origine. Si un autre appui a pris la même case, il reste actif. La perte de focus de la fenêtre, sa fermeture et le changement de page relâchent ses touches. **Relâcher les touches** permet de le faire immédiatement. Les impulsions s'éteignent aussi dans le moteur au plus tard après cinq secondes, même si le pupitre disparaît.

Une consultation numérotée actualise le tableau toutes les 500 ms. Le dernier champ de chaque entrée indique si la cue elle-même est en cours. Une absence de réponse pendant deux secondes désactive les pistes en attendant la prochaine réponse.

## Deux faders indépendants

**Faders tactiles** ouvre huit rails en pause. Choisir **Activer les rails**, rejoindre le niveau affiché puis glisser. Sous Windows avec un écran compatible, deux doigts peuvent piloter deux séquences distinctes. Sous macOS et Linux cette zone reçoit un seul pointeur Tk. Le retour aux touches s’effectue après suspension. Le [guide des rails tactiles](tactile.md) décrit la capture, les limites du pilote et les essais en isolation.

## Ce que conserve une pression

**FLASH** et **SOLO** prennent les intensités absolues de la cue et les corrections DIM associées au moment de la pression. Il faut au moins un DIM absolu. Les règles sont identiques pour les touches du pupitre, les commandes `EXEC` et les [télécommandes MIDI ou OSC](remote.md).

Les niveaux issus de presets deviennent des valeurs fixes pour la durée du contact. Le moteur inclut le décalage signé de chaque référence et limite la valeur dans sa couche avant de les combiner. Une modification, une reliaison, une suppression ou une réutilisation du numéro de preset ne déplace donc pas l’impulsion en cours. Chaque pression prend sa propre capture. Les sources non visées par une impulsion gardent les règles de mixage et de SOLO.

Les [cycles](phaser.md), y compris les [cycles relatifs](cycles-relatifs.md), et les effets PHASER continuent leur mouvement. Modifier un motif global peut donc encore changer le mouvement pendant la pression. Le temps FREE part de la pression. Les horloges TC et SYNC restent partagées.

Une impulsion ne figure pas dans `REFS` ou `REFPLAN`. Les liens d’une séquence lancée par GO restent suivis et peuvent évoluer sous la touche. Au relâchement, la sortie retrouve la lecture courante. Une nouvelle pression relit la cue à jour.

Un remplacement du moteur, notamment par `UNDO`, `REDO` ou un `BATCH`, libère les impulsions Flash et Solo. Un maintien Temp en cours suit la [règle de conservation à chaud](temp.md) tant que la lecture et son affectation subsistent. Après une annulation, un rétablissement ou un lot de ce type, un contact distant encore tenu doit être relâché avant une nouvelle activation. La commande `RELEASE page:case` retire toutes les impulsions associées à cette case sur cette page. Un relâchement MIDI ou OSC individuel ne concerne que sa liaison.

## Essai isolé

`TMPDIR="$PWD/.tmp" python3 -B tests/wing.py` exerce une fenêtre Tk masquée avec des réponses simulées. L'essai contrôle les appuis simultanés, leur libération individuelle, le changement de page, le rejet d'un ancien état, l'affectation et les indications du fader. Les contacts multiples sont vérifiés séparément avec des événements synthétiques. Les périphériques physiques et les variations de répétition du clavier selon les systèmes restent à vérifier.

`cargo test --offline --locked --test pulse_presets --test wing --test remote` vérifie les captures locales et distantes, le remplacement des presets pendant un contact, la réutilisation des numéros et le retour au niveau de lecture. Les messages et les trames de ces essais sont simulés.

Le nouveau scénario de concurrence utilise deux fenêtres d’édition et les plans tactiles, des données synthétiques et le simulateur vidéo du moteur. Après compilation du moteur optimisé, lancer `TMPDIR="$PWD/.tmp" python3 -B tests/wing_guard_ui.py -v`. Les scénarios de contrôle du moteur seul s’exécutent avec `cargo test --offline --locked --bin lanterne control::wing`.

## Si une case change en cours de geste

L’appui sur GO ou STOP désigne la cue affichée au début de l’appui. Une nouvelle affectation, une renumérotation, le remplacement du spectacle ou un changement de page entre l’appui et le relâchement annulent le geste. Une modification du spectacle pendant le dialogue **Affecter** impose aussi de reprendre la saisie. Même un retour au numéro d’origine peut désigner une autre cue. Vérifier la page et la cible réaffichées avant de recommencer.

L’édition ou l’appui peut aussi être refusé après une modification sans rapport direct avec les exécuteurs. La vérification porte sur la révision du spectacle entier. Aucun geste refusé ne part automatiquement après relecture. Une erreur vidéo indiquant « lecture appliquée » signifie que le départ lumière a eu lieu. Vérifier la lecture avant un nouvel appui.

Les [plans tactiles](layouts.md) suivent ces mêmes règles pour leurs quatre actions d’exécuteur. Une touche du plan mémorise un emplacement. Elle utilisera la nouvelle affectation au prochain appui, une fois celle-ci affichée. Les liaisons MIDI et OSC associées à une case, les commandes de macro et les commandes directes du terminal continuent de suivre leur propre contrat. Le pupitre ne les réécrit pas.

## Contrat d’une commande protégée

Exemple fictif d’une page après édition. Les nombres de lecture et d’appui sont propres à la session.

```text
WING 8
OK WING #8 page=4 1@2:3@32768@0 base=9223372036854775808 revision=71
EXEC 4:1 FLASH 1000 2:3 71 9223372036854775809
EXEC 4:1 UP 9223372036854775809
WINGEDIT 71 9223372036854775810 4:1 2:3 5:1
OK ASSIGN 4:1 5:1 revision=72 #9223372036854775810
```

- `WING numéro` renvoie la page active, ses cases affectées de 1 à 8, la base et la révision. Chaque entrée contient `case@séquence:cue@niveau@active`. Les numéros de lecture sont des entiers décimaux positifs sur 64 bits. Le pupitre ignore un relevé sans le numéro attendu ou reçu après deux secondes.
- Le moteur distribue à chaque relevé ses propres identifiants d’appui, de `base+1` à `base+65535`, dans l’ordre strictement croissant. Il conserve au plus 32 blocs. Un changement de page, une édition, `RELEASE` ou `STOP ALL` invalident les blocs antérieurs. Un nouveau pupitre sur le même moteur reçoit un bloc neuf. Ces identifiants servent à corréler les gestes, sans fonction d’authentification.
- `EXEC page:case action séquence:cue révision identifiant` admet `GO`, `STOP`, `FLASH ms` et `SOLO ms`, de 1 à 5 000 ms pour une impulsion. Le fader utilise `EXEC page:case MOVE niveau séquence:cue niveauAttendu révision identifiant`. Le moteur vérifie la révision, la page active, l’affectation et, pour le fader, le niveau attendu au moment d’appliquer l’ordre. L’accusé reprend l’ordre avec `OK` et, pour MOVE, `captured=true` ou `captured=false`. Un refus est signalé par `ERR EXEC #identifiant` et son motif.
- Avec WingID, [Temp](temp.md) demande aussi le compteur de transport et le temps de retrait.
- `EXEC page:case UP identifiant` reste utilisable après changement de page ou de révision. Il vise le contact d’origine uniquement. Un relâchement en double est sans effet. S’il précède l’appui du même numéro, l’appui est refusé.
- `WINGEDIT révision identifiant page:case ancienneCible nouvelleCible` utilise `-` pour une case libre. Le moteur contrôle l’affectation précédente avant de changer la case. Seule la commande `ASSIGN` ou `UNASSIGN` validée entre au journal. Une annulation restaure l’affectation précédente. Un refus produit `ERR WINGEDIT #identifiant`. Si la sauvegarde automatique échoue après l’édition, le message « commande appliquée » indique que l’état en mémoire a changé.

Les formes historiques restent disponibles. `WING` consulte la page sans bloc de gestes. `EXEC 1 GO` suit la page active lors du traitement. `EXEC 4:1 GO` exige la page 4 mais suit l’affectation présente lors du traitement. `ASSIGN 4:1 5:1` et `UNASSIGN 4:1` sont des éditions directes. `RELEASE 4:1` retire tous les maintiens de cette case, y compris ceux d’autres commandes. `RELEASE` et `STOP ALL` restent utilisables sans lecture préalable.

## Reprise entre deux lectures d’un fader

Un niveau identique à l’écran ne suffit pas à prouver que la main est restée au même opérateur. La lecture avec bloc de gestes conserve aussi, côté moteur, un compteur de prise de contrôle par séquence. Il reste local à la conduite, sans entrée dans le fichier ni dans les commandes. Une capture sur une autre case de la même séquence, une commande directe ou une reprise par une télécommande périme le geste antérieur, même si le niveau est revenu au point de départ. Les répétitions à valeur constante de la même télécommande déjà en prise ne constituent pas de nouvelles captures.

La souris, une touche maintenue et chaque contact sur les rails conservent la lecture du début du geste. Un rafraîchissement intervenu avant la prise ou pendant la course ne leur transfère jamais les droits de la nouvelle lecture. Une capture confirmée maintient son bloc parmi les 32 blocs disponibles. Les lectures sans nouveau déplacement confirmé finissent par retirer un bloc inutilisé. Lorsque deux cases pilotent la même séquence, le pupitre relit les niveaux à la fin du geste avant la reprise sur l’autre case. Après un refus « niveau exécuteur périmé », relire la page et reprendre au niveau affiché. Le moteur ne réunit jamais deux échantillons provenant de blocs différents pour décider qu’un seuil a été franchi. La borne maximale du compteur bloque les mouvements protégés au lieu de réutiliser une ancienne valeur. Le contrôle porte sur la séquence visée et laisse les autres faders disponibles.

Le scénario des [écrans de conduite](ecrans-conduite.md) part du niveau 33 026. Entre deux lectures, une commande MIDI monte au maximum et revient à 33 026. Un déplacement déjà en attente doit être refusé, puis un nouveau contact peut prendre la main. Les tests Rust vérifient aussi deux affectations de la même séquence et une reprise exactement à la valeur courante.
