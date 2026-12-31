# Single Step et Sync du programmeur

Pour immobiliser les effets en cours de programmation, activer **Single Step**, puis choisir un pas de 1 à 64. Les projecteurs passent immédiatement aux niveaux de ce pas. Changer le numéro pour examiner un autre pas. Quitter Single Step pour revenir à la phase courante. Les horloges continuent d'avancer pendant cette opération.

**En direct, Single Step peut modifier immédiatement la lumière sur scène.** Utiliser l'espace aveugle pour examiner des valeurs sans modifier le direct. Le mode agit sur tous les effets de l'espace courant, même hors de la sélection. Une désélection ne limite donc pas le geste au dernier projecteur touché.

La [barre d'encodeurs grandMA3 2.5](https://help.malighting.com/grandMA3/2.5/HTML/ws_encoder_bar.html) décrit la lecture temporaire d'un pas du programmeur et la synchronisation des phasers à l'appel. La [rubrique Sync du manuel](https://help.malighting.com/grandMA3/2.5/HTML/phaser.html) distingue les réglages du programmeur et des parties de cue. Les règles ci-dessous décrivent les choix de Lanterne. Cette commande n'ajoute aucun réglage de Sync par partie de cue.

## Depuis la surface

Dans la ligne de commande, **Step 2** place le curseur sur le deuxième pas. Si l’éditeur Phaser est visible, le pas doit exister dans le brouillon. Termine d’abord tout déplacement ou choix en cours. Hors de l’éditeur, tu peux préparer une position entre 1 et 64.

En lecture normale, ce choix reste local. Si **Single Step** est déjà actif, la même commande déplace le pas figé et peut changer la lumière. **Step Off** rend la main au déroulement automatique et conserve le réglage **Sync**.

Les deux touches à gauche des encodeurs suivent le réglage lu sur le moteur. **Single Step** alterne entre le déroulement automatique et la position choisie. **Sync** active ou désactive une origine temporelle commune pour les prochaines applications libres. Lorsqu’un pas est fixé, les touches de pas et les flèches de l’éditeur de phaser le déplacent aussi. Dessiner ou modifier un brouillon ne l’envoie pas à la scène.

Sur la barre d’encodeurs, **Phaser Steps** ouvre le [réglage de largeur et de transition](pas-ondes.md). À droite, le [sélecteur du pas à éditer](encodeurs-ecran.md#choisir-un-pas-du-phaser) laisse intact le pas figé indiqué par **Held**. **Hold Step…**, un deuxième appui sur **Phaser Steps** ou un appui lorsque Single Step est déjà actif ouvre la grille des 64 positions. Dans la grille, les flèches gauche et droite déplacent le curseur. Entrée alterne entre le pas et la marche automatique. Fermer la grille conserve l’état. **Off**, Suppr dans la grille ou **Relâcher** dans le bandeau rétablissent les deux réglages de l’espace visible. La mention **Direct** sur fond brun en aveugle rappelle les réglages du direct. Revenir en direct pour les libérer. Une commande sans réponse est suivie d’une relecture, sans seconde émission de la commande.

## Effet sur les valeurs et les temps

- Pour un `PHASER` à deux pas, le premier pas donne le premier niveau déclaré et le deuxième donne le second. Un motif `CYCLE` donne le niveau brut du pas dans la couche absolue ou sa correction signée dans la couche relative. Pendant cette lecture, phase, étalement et interpolation n'avancent pas la valeur affichée vers le pas suivant.
- Un motif plus court répète ses pas. Avec des motifs de deux et trois pas, la demande du pas 4 montre respectivement le deuxième et le premier. Les niveaux fixes et presets gardent leur valeur. Les modes de priorité, dont SUPER, les forçages temporaires, la calibration et les masters conservent leur effet sur la sortie.
- `SURFACE` et les couches `ABSOLUTE` et `RELATIVE` de [la feuille des projecteurs](couches-surface.md) montrent les valeurs du programmeur d'édition. `LIVEABS` et `LIVEREL` continuent de suivre les séquences. `DMX` et `FRAME` reflètent la sortie calculée, avec l'effet du pas lorsqu'il est visible.
- `STORE` et `UPDATE` conservent les définitions des effets, y compris leurs déphasages. Un GO, les exécuteurs et les séquences gardent leurs horloges. Un fondu qui prend son départ sur la sortie courante peut naturellement prendre le niveau alors visible.
- **Sync** donne comme origine commune aux prochaines applications libres l'instant où l'opérateur l'active. Une deuxième commande ON conserve cette origine. Les `PHASER`, les `CYCLE … FREE` et les trajectoires PAN/TILT publiées par lots partagent ainsi une référence. Chaque motif conserve sa période, son déphasage et sa répartition. Des périodes différentes restent différentes.
- Les applications existantes gardent leur phase jusqu'à une nouvelle affectation. Pour aligner deux affectations antérieures, activer Sync puis les réappliquer. Désactiver Sync laisse courir les effets déjà lancés et rétablit le comportement ordinaire des nouveaux appels. Les cycles `TC` et `SYNC1` à `SYNC16` continuent de suivre le timecode et leur vitesse partagée. Quitter Single Step les reprend à leur position réelle, même après une recherche ou un changement de vitesse.
- L'espace aveugle dispose d'un curseur Single Step indépendant. Les effets libres y ont un temps local nul hors du mode Single Step. Sync est donc réservé au direct. Le curseur du direct et sa synchronisation restent lisibles, y compris en aveugle.

## Reprise et garde des commandes

Toute commande `CLEAR`, `CLEAR ACTIVE` ou `CLEAR STEP` réussie désactive les deux options de son espace, y compris dans un lot accepté. Une commande refusée laisse l'état précédent intact. Une annulation qui remonte au-delà d'un CLEAR ne réarme pas l'option. Une édition ou une annulation sans CLEAR conserve les modes actifs. Les sélections, valeurs, réglages de vitesse et affectations restent soumis à leur historique normal.

Single Step et Sync ne créent aucune entrée dans le journal. `SAVE` et `LIVESAVE` ne changent pas le pas sélectionné. Une ouverture à froid repart avec les deux modes désactivés. Après une reconnexion, relire l'état du moteur avant de réafficher les boutons ou d'émettre une commande. Ne pas rejouer un ancien geste automatiquement.

Les commandes suivantes illustrent un échange sur le canal local du pupitre. Chaque écriture utilise la révision, la génération et l'espace de la réponse précédente. Le numéro de requête est un entier positif sur 64 bits.

```text
PROGCLOCK 1
OK PROGCLOCK #1 revision=7 generation=0 blind=0 step=0 sync=0 live_step=0 live_sync=0
PROGCLOCK 2 7 0 LIVE SYNC ON
OK PROGCLOCK #2 revision=7 generation=1 blind=0 step=0 sync=1 live_step=0 live_sync=1
PROGCLOCK 3 7 1 LIVE STEP 2
OK PROGCLOCK #3 revision=7 generation=2 blind=0 step=2 sync=1 live_step=2 live_sync=1
PROGCLOCK 4 7 2 LIVE STEP OFF
OK PROGCLOCK #4 revision=7 generation=3 blind=0 step=0 sync=1 live_step=0 live_sync=1
PROGCLOCK 5 7 3 LIVE OFF
OK PROGCLOCK #5 revision=7 generation=4 blind=0 step=0 sync=0 live_step=0 live_sync=0
```

`LIVE` et `BLIND` indiquent l'espace attendu. L'opération `STEP OFF` laisse Sync intact. `SYNC OFF` laisse Single Step intact. `OFF` remet les deux à zéro dans l'espace courant. L'état renvoie zéro quand aucun pas n'est imposé. Le protocole écrit explicitement `STEP OFF` pour cette action. Les bascules implicites et les sous-commandes sont refusées. Les macros, les répliques de journal et les déclenchements distants ne peuvent pas armer ces options.

Le module `ui.surface_clock` fournit les deux fonctions pures suivantes. Une écriture réussie avance la génération du contrôle, sans changer la révision du spectacle.

```python
from ui import surface_clock

query = surface_clock.request(tag)
state = surface_clock.parse(reply, tag)
args = (next_tag, state, "STEP", 2)
command = surface_clock.request(*args)
# Après réception de la réponse de cette commande
state = surface_clock.parse(answer, *args)
```

Pour `STEP`, transmettre un entier entre 1 et 64 ou 0 pour reprendre. Pour `SYNC`, transmettre un booléen. Pour `OFF`, omettre la valeur. `state.step` et `state.sync` décrivent l'espace courant, `state.live_step` et `state.live_sync` décrivent le direct. Utiliser une requête à la fois et vérifier aussi la révision et l'espace de l'instantané SURFACE. En cas de réponse hors ordre, incomplète ou périmée, relire l'état. L'opération ne modifie ni les curseurs de lecture des cues ni les reçus MIDI ou vidéo en attente.

## Contrôles sans matériel

```sh
cargo test --offline --locked -j1 --test program_clock
cargo build --offline --locked -j1
python3 -I -S -B -X utf8 tests/program_clock.py --engine target/debug/lanterne
cargo test --offline --locked -j1 --release --test program_clock -- --ignored --nocapture
```

Sous Windows, ajouter `.exe` au chemin du binaire. Le paramètre facultatif `--baseline` du test Python accepte un ancien binaire local. Le banc crée alors lui-même un ancien journal synthétique, compare les octets enregistrés et rouvre cette copie avec le nouveau moteur. Il compare aussi les 512 octets de deux univers, les écritures SAVE et LIVESAVE, les refus de commandes périmées et l'annulation.

La mesure volontaire calcule 512 trames de 256 projecteurs en mouvement, sur le pas 1, sur le pas 2 et après reprise, aux mêmes instants simulés. Les trames avant et après la lecture temporaire doivent donner le même contrôle. Ce banc n'évalue ni la latence d'une interface graphique ni la réception par du matériel.
