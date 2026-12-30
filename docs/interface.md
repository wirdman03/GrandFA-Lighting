# GrandFA · Diagnostic DMX

Les gestes du bandeau sont décrits dans le [guide des fenêtres](fenetres-pupitre.md). Pour quitter le diagnostic et retrouver le spectacle, utilise **Retour au pupitre**.

Le spectacle s’ouvre sur la [surface de conduite](surface.md). Appuyer sur **Maj+F2** pour suivre les manipulations du panneau de diagnostic décrites ici. **F2** ramène ensuite à la surface.

Prévoir Python 3.10+ avec Tk 8.6 et le binaire Rust compilé en mode release. Depuis la racine du dépôt, ouvrir une session de laboratoire dans un répertoire séparé.

```sh
cargo build --release --locked
mkdir -p .tmp/spectacle
python3 ui/console.py .tmp/spectacle
```

Sans argument de dossier, sélectionner un répertoire existant dans la boîte de dialogue. Pour utiliser un autre binaire de confiance, ajouter `--engine chemin/vers/lanterne`. Le répertoire détermine l'emplacement de `show.journal`. Le premier lancement démarre un moteur vierge. Utiliser **Charger** pour reprendre une sauvegarde. Sur Mac, rouvrir un dossier encore actif rattache le pupitre à son moteur existant. Voir [reconnexion](reconnexion.md).

## Programmer un mouvement

1. Saisir l'ID 1, l'univers 1 et l'adresse 1. Choisir **PAN16** puis **Ajouter**. Surveiller les retours verts ou rouges du journal.
2. Saisir 1 dans IDs et cliquer sur **Sélectionner**. Plusieurs ID séparés par des espaces donnent un ordre de sélection.
3. Choisir **DIM**, puis **100 %**. Choisir **PAN**, saisir 4660 et cliquer sur **Appliquer**. Les boutons de pourcentage appliquent immédiatement la valeur. La grille doit afficher 255, 18, 52 aux trois premières adresses.
4. Sur la première piste, conserver la séquence 1, la cue 1 et 1000 ms. Cliquer sur **STORE**, **CLEAR** puis **GO**. Le mouvement doit atteindre les trois valeurs en une seconde. **CLEAR** vide aussi la sélection. **STOP** libère la séquence sur la durée indiquée et laisse les éventuelles valeurs du programmeur.
5. Déplacer le master à 50 %. Au relâchement, seul le premier canal doit changer, vers 128. **État** affiche notamment la valeur interne du master. **Sauvegarder** avant fermeture. La fermeture confirmée envoie `QUIT` au moteur.

La grille montre 128 canaux à la fois. Les flèches parcourent les quatre pages de l'univers saisi. L'horodatage en secondes vient du moteur. Après une seconde sans capture, la grille masque les anciennes valeurs. Une grille vide ne signifie donc pas que les sorties valent zéro.

**Ctrl+L** ou **Cmd+L** sur Mac place le curseur dans la commande libre. Par exemple, après sélection de plusieurs projecteurs, essayer `SET DIM 0 THRU 65535`. Les champs du pupitre expriment les prochaines commandes. Le chargement et l'annulation actualisent les principaux champs de lecture. Après une commande libre, demander une actualisation si nécessaire. Consulter **État** et la capture.

## Conduire deux séquences

Le [bandeau de lecture](bandeau.md) indique la cue en cours, la suivante, le fondu, les pauses, la priorité et le fader de chaque piste. Les valeurs renvoyées par le moteur se lisent indépendamment des champs d’édition. En haut du bandeau, la révision et la mention **À sauvegarder** permettent de vérifier quelle version du spectacle a été enregistrée. **Auto suspendu** indique un échec d’écriture de la copie automatique.

Les deux pistes de la section **Séquences** peuvent piloter n’importe quel numéro de séquence. Modifier un numéro change la cible des prochains gestes. La séquence précédemment pilotée poursuit sa lecture. Le champ **ms** donne la durée enregistrée par **STORE** et la durée de sortie demandée par **STOP**. **GO** utilise la durée déjà enregistrée dans la cue. Saisir zéro pour une sortie immédiate. **STOP ALL** arrête toutes les séquences, y compris celles absentes des deux pistes. Le programmeur peut encore imposer des valeurs.

Après l’exercice précédent, remettre le grand master à 100 % et relancer la première cue si elle est arrêtée. Pour rendre la fusion visible, travailler avec les deux pistes sur le projecteur PAN16.

1. Sélectionner le projecteur 1, régler DIM à 50 % et PAN à 43981. Sur la seconde piste, conserver la séquence 2 et la cue 1, puis régler **ms** à zéro. Cliquer sur **STORE**, **CLEAR** puis **GO**.
2. Une fois les deux lectures stabilisées, les premiers canaux doivent afficher 255, 171, 205. À priorité égale et dans le mode par défaut, la plus forte intensité gagne (HTP) et le dernier lancement prend la position (LTP). Les deux octets PAN ont le même propriétaire.
3. Dans le programmeur, choisir DIM, puis cliquer sur **Tracer le 1er ID et son attribut** sous la grille. Le journal doit indiquer `owner=SEQ:1`. Répéter avec PAN pour lire `owner=SEQ:2`. Ce bouton interroge le premier numéro saisi dans **IDs**, sans modifier la sélection ni la sortie.
4. Cliquer sur **LTP** sur les deux pistes. La dernière lecture lancée commande désormais aussi l’intensité, qui descend à 128. Cliquer sur **HTP** sur chaque piste pour retrouver 255. Les boutons de mode envoient des commandes immédiates. Vérifier le mode de chaque séquence avec **État**.
5. Sur la seconde piste, saisir 120 dans **Priorité** puis cliquer sur **OK**. La priorité la plus élevée l’emporte avant HTP/LTP. L’intensité doit descendre à 128. Régler ensuite le fader DIM de cette piste à 50 % pour atteindre 64. PAN reste inchangé. Les faders de séquence s’envoient au relâchement ou par **DIM**. Le grand master agit après la fusion.
6. Régler **ms** à 500 sur la seconde piste et cliquer sur son **STOP**. La première lecture reprend le contrôle, avec 255, 18, 52 après une demi-seconde.

Les priorités vont de 0 à 255, avec 100 par défaut. Créer la première cue d'une séquence avant de lui appliquer une priorité ou un fader. Les deux pistes sont des champs de commande. Après changement du numéro de séquence, consulter **État** avant d’interpréter les réglages affichés.

## Architecture et limites

Tk garde la boucle d’affichage sur le fil principal. Un lecteur séparé
conserve la dernière image DMX de chaque vue. La grille offre un aperçu
échantillonné. Pour mesurer la régularité des envois, utiliser les
[mesures de cadence](retards-dmx.md).

Le pupitre traite au plus 50 réponses par tour, environ toutes les 75 ms.
La file contient jusqu’à 300 réponses du moteur. Les trames DMX suivent
un circuit indépendant. Si une réponse doit être écartée, **Retours
incomplets** s’affiche pendant le rattrapage. Le journal indique le nombre
perdu et le pupitre demande une nouvelle lecture des niveaux dès que la
file est vide. Le pupitre ne rejoue aucune commande.

- Une confirmation de chargement encore ouverte est annulée.
- Si la demande est déjà partie, son résultat peut être inconnu. Vérifier
  le spectacle avant tout nouveau chargement.
- Si un [enregistrement en conduite](enregistrement-conduite.md) attendait
  une réponse, vérifier son reçu dans **Sauvegardes**.

Ces règles sont vérifiées par le lecteur concurrent,
les tests du menu et les
tests de reçus. Le journal affiché est lui aussi
limité à environ 300 lignes, indépendamment de la file des réponses.

La vue principale nécessite environ 1 020 × 720 points utiles. Voir les
[écrans détachés](ecrans-detaches.md), la [perte d’un écran](ecrans-conduite.md),
les [gestes simultanés](tactile.md), la [reconnexion au moteur](reconnexion.md)
et le [canal local Windows](reconnexion-windows.md). Les essais de plateau
et la validation avec plusieurs écrans tactiles physiques restent à faire.
Les menus [Sauvegardes](stockage.md) et [MadMapper](madmapper.md) donnent
accès à la récupération et au contrôle vidéo.

## Programmeur et macros

Le menu **Programmeur** commute entre deux sélections et deux jeux de valeurs. `BLIND ON` conserve les valeurs du direct à la sortie. SELECT, SET, USE, PHASER et CLEAR travaillent alors dans le programmeur aveugle. STORE et UPDATE utilisent le contenu de ce programmeur. `BLIND OFF` retrouve le programmeur direct et laisse l'autre en mémoire. Le journal conserve les deux et le mode. **Les commandes globales restent actives**, notamment GO, les masters, les modifications de presets partagés et les entrées vidéo.

En direct, `REL DIM -5000` soustrait 5 000 au niveau courant de la sélection, avec saturation entre 0 et 65 535. Le décalage suit les sources animées et précède les corrections de sortie. `REL DIM 0` le retire et CLEAR efface tous les décalages du direct. Cette correction persiste dans le journal et reste indépendante du contenu de STORE, UPDATE et ONLY.

Le menu **Macros** permet de définir, lister et exécuter des suites d'éditions. Par exemple, après patch du projecteur 1, `MACRO 7 SELECT 1 ; SET DIM 65535 ; STORE 4:1 800 ; CLEAR` puis `RUN 7`. Le moteur vérifie les 64 étapes au maximum sur une copie. Si une étape échoue, il conserve le spectacle précédent. Une annulation retire tout le lot. Le journal garde le corps exécuté sous BATCH. La liste des commandes admises figure dans src/actions.rs. Les lancements, scripts, appels récursifs et accès aux fichiers sont exclus.

## Scène et timecode

Le menu **Projecteurs** ouvre l'[import](formats.md). Le menu **Vues** ouvre une seconde fenêtre. Elle montre les huit premiers appareils de l'univers courant et des mires synthétiques associées aux cues vidéo. DIM et PAN16 sont représentés en blanc. Pour l’orientation PAN et le placement des appareils, ouvrir la [scène 3D en direct](scene3d.md).

Cliquer sur une piste renseigne la position en millisecondes. **Aller** recale le transport. **Ajouter ici** inscrit la cue et **Fixer le point** règle le gain de la séquence à la même position. La barre verticale donne accès aux autres pistes. **Aperçu** calcule la cue isolée au temps indiqué depuis son lancement, programmeur direct vidé dans une copie. Le moteur continue sa conduite pendant cet affichage et les boutons de transport restent actifs. **Direct** revient au retour DMX. **Variation DMX** affiche les délais du premier changement sur les canaux suivis. **Mesurer** affiche la statistique locale décrite dans [synchronisation](synchronisation.md).
