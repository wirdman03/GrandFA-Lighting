# Fenêtres de lecture du pupitre

La commande F5 de grandMA3 affiche les faders de la console et de ses extensions. [Manuel MA 2.5, Playback Controls](https://help.malighting.com/grandMA3/2.5/HTML/ws_playback_controls.html). Lanterne propose une fenêtre logique de quinze cases, en trois groupes de cinq. Le choix de fenêtre appartient à chaque client. La page reste commune à tout le moteur.

## Utiliser les quinze voies dans F5

**F5** ouvre trois groupes de cinq voies au-dessus de la ligne de commande. Refermer par **×**, **Échap** ou **F5**. La vue enregistrée Playbacks et la section de commande conservent leurs huit premières cases.

- Les flèches de **WingID** déplacent la fenêtre locale de quinze voies. Toucher le numéro pour aller directement à une autre fenêtre. Les flèches et le numéro de **Page** agissent sur la page du spectacle, commune aux autres vues.
- **Display Mode** alterne les libellés avec icônes, les libellés seuls et les icônes seules. Les raccourcis de la première à la huitième colonne suivent la fenêtre active quand **ShCuts** est activé. La partie haute des voies montre la cible, la cue précédente, la cue en lecture et la suivante quand elles existent.
- En mode **Text+Icon**, chaque pictogramme apparaît à gauche du texte. Sur une voie trop étroite pour le duo, le texte reste prioritaire. En mode icône, le triangle avec deux barres reprend la cue suspendue. Le triangle simple lance la suivante. Le numéro et le décompte restent sur la ligne supérieure lorsqu’elle tient dans la touche.
- Toucher le nom ou une case vide pour [choisir une cible ou régler les touches](affectations-touches.md). En cours de lecture la touche **Goto** du haut repart de la cue affectée, même si une autre cue est en cours. Les flèches autour de la première molette reculent et avancent. Son centre suspend ou reprend. Le bouton **Go+** grisé indique la fin de la liste.
- **Off** arrête la séquence. **Solo** et **Flash** suivent le contact, avec relâchement au bout de cinq secondes au plus. La deuxième molette règle le niveau par déplacement vertical fin. Son simple toucher ne commande aucun niveau. Sur la piste, rejoindre la valeur affichée pour prendre la main. Le repère orange indique une position reçue différente du niveau actuel. Deux voies d’une même séquence partagent son niveau.
- Le trait orange à gauche du titre signale l’attente de confirmation. Lors du passage à une autre fenêtre, le pupitre libère son contact, oublie les gestes et écarte les réponses qui concernent l’ancienne fenêtre. Il ne reporte aucun appui sur la nouvelle cible.

Les numéros de rangées 101, 201, 301 et 401 désignent les quatre commandes de la première colonne. Le moteur Lanterne adresse la colonne par sa **case absolue**, par exemple `1:16` pour la première colonne de Wing 2 en page 1. Employer cette adresse dans les commandes du moteur. Cette correspondance locale ne détermine ni la taille ni l’affectation d’un exécuteur MA.

Les [sauts rapides](sauts-executeurs.md) acceptent les quatre rangées d’une même colonne. Dès la case 100, l’affichage utilise la page et la case absolue pour éviter de confondre deux colonnes.

## Protocole des fenêtres

| Demande locale | Cases sur la page active | Effet |
| --- | --- | --- |
| `PLAYBACKS 71` | 1 à 8 | Lecture historique |
| `WING 72` | 1 à 8 | Ticket historique |
| `PLAYBACKS 71 WINGID 2` | 16 à 30 | Lecture enrichie, sans réserver de gestes |
| `WING 72 WINGID 2` | 16 à 30 | Ticket limité à la fenêtre 2 |

Les identifiants de fenêtre vont de 1 à 4 369. La dernière couvre 65 521 à 65 535. La première couvre 1 à 15 même si les huit premières cases sont aussi visibles par un ancien client. Un entier supplémentaire sans `WINGID` est refusé. Les identifiants de requête occupent 1 à 20 chiffres, de 1 à 2⁶⁴−1, sans signe ni zéro initial. Le format historique de `WING` sans identifiant reste disponible.

## Branchement local

```python
from ui import surface_playbacks as pb

wing = 2
view = pb.parse(send(pb.request(71, wing)), 71, wing)
ticket = send(pb.ticket(72, wing))
controls = pb.authorize(view, ticket, 72, last=last_base)
last_base = controls.base
for slot, strip in enumerate(view.strips, view.first_slot):
    if strip is not None:
        display(slot, strip.target, strip.active, strip.active_name,
                strip.next_cue, strip.next_name)
```

`send` désigne ici un aller-retour sur le tube local. Pour un client asynchrone, corréler chaque demande au numéro affiché, à la génération de la vue et à la connexion. Utiliser des numéros de requête distincts. Initialiser `last_base` à zéro à la connexion et conserver la dernière base acceptée. Au moindre écart, abandonner les commandes en attente et relire. Garder le message UP de chaque maintien pour pouvoir le relâcher sur cette même connexion.

- `view.first` désigne toujours le premier projecteur sélectionné. `view.first_slot` donne la première case. Les tableaux contiennent exactement huit ou quinze éléments, avec `None` pour les cases libres.
- Utiliser les numéros absolus dans `controls.go(16)`, `stop(16)`, `move(16, valeur)`, `press(16)` et `assign(16, cible)`. Le constructeur de gestes ne transmet aucune commande.
- `strip.cue` et `strip.name` décrivent l'affectation. GO lance cette cue. STOP arrête sa séquence. `strip.active` et `active_name` décrivent la lecture de cette séquence, y compris quand une autre case l’a lancée. `live` indique la correspondance avec la cue affectée.
- Au repos, `next_cue` désigne la cible affectée. Pendant la lecture, il désigne la cue suivante par ordre numérique, en sautant les trous, sans bouclage. Zéro indique une absence. Cette indication ne prédit aucun déclenchement automatique. Un nom absent reste vide. Les anciens relevés ne transportent ni les deux noms supplémentaires ni le numéro suivant.

## Avancer, reculer et suspendre

La navigation exige une fenêtre WINGID. Les numéros affichés décrivent la séquence de la case. La cible affectée peut donc être différente de la cue en lecture.

| Geste local | Pendant la lecture | Au repos |
| --- | --- | --- |
| `controls.next(slot)` | Lance `strip.next_cue` | Lance la cible affectée |
| `controls.previous(slot)` | Lance `strip.previous_cue` | Indisponible |
| `controls.pause(slot)` | Suspend la lecture ou reprend une lecture déjà suspendue | Indisponible |

Zéro dans `previous_cue` ou `next_cue` indique une limite infranchissable. Sur une cue en pause, un pas valide lance la cue voisine avec son propre fondu. La pause conserve la position, la vitesse et l’ordre du lancement. Un ordre externe ou un marqueur de temps peut toujours reprendre la conduite.

Pour la case 16 de l’exemple suivant, quatre gestes possibles sont montrés séparément. Un client n’en envoie qu’un sur ce relevé.

```text
EXEC 3:16 NEXT 7:5 7:13 4 8 9223372036854775809
EXEC 3:16 BACK 7:5 7:5 4 8 9223372036854775809
EXEC 3:16 RESUME 7:5 7:7 4 8 9223372036854775809
EXEC 3:16 GO 7:5 8 9223372036854775809
```

Les ordres de navigation contiennent l’affectation, le trajet `départ:destination`, le compteur de la séquence, la révision du spectacle et le numéro du geste. Le départ au repos vaut zéro. HOLD suspend explicitement, RESUME reprend explicitement, avec le même numéro de cue des deux côtés. GO garde sa forme et lance toujours la cible affectée.

Le compteur `transport_stamp` est celui de la feuille de séquence. Le moteur garde les compteurs observés par chaque ticket. Il vérifie l’état du transport, la destination exacte et le compteur à l’exécution. Un autre lancement, même identique, une paire arrêt et redémarrage, une pause suivie d’une reprise, une variation de vitesse ou un passage automatique rend l’ancien geste caduc. Les autres séquences du ticket restent utilisables. Un compteur saturé interdit la navigation.

Le constructeur Python réserve la séquence dès le premier geste de navigation, y compris pour les cases partageant cette séquence. Avant un nouveau geste sur cette séquence, redemander aperçu et ticket. En cas de refus, d’absence de reçu ou de déconnexion, ne jamais répéter automatiquement la commande.

## Contrôle des réponses

Les formes enrichies suivantes montrent une seule case occupée. Sa cible est A, la lecture est É et la suivante est B.

```text
OK PLAYBACKS #71 revision=8 wing=2 page=3 master=65535 blind=0 selected=1 first=22 assigned=1 S@16@7@5@41@7@LTP@255@16384@1@HELD@900@899@FLASH@34@10000@w4k=@13@Qg==@5@4
OK WING #72 wing=2 page=3 16@7:5@16384@0@7@1@4 base=9223372036854775808 revision=8
```

Le champ `wing` est obligatoire pour les deux lectures enrichies et interdit sur les anciennes. Chaque ligne S conserve les seize champs historiques, dont le libellé affecté en hexadécimal. Cinq champs suivent le dernier échantillon du fader, dans l’ordre nom actif, numéro suivant, nom suivant, numéro précédent et compteur de séquence. Ces deux noms utilisent le Base64 canonique avec remplissage et représentent 1 à 80 octets UTF-8. Un tiret marque un libellé vide. Une ligne WING enrichie ajoute le numéro de cue active, le témoin de pause (0 ou 1) et le compteur après le témoin de correspondance.

Le lecteur vérifie la page, la révision, la fenêtre, les positions triées et complètes par rapport au relevé, les cibles, les faders, la cue active, la pause et le compteur. Un autre lancement détecté entre les deux lectures impose une relecture. Le ticket ne fige pas le moteur. Après son émission, un GO reste une demande de lancement de la cible affectée. Les chronomètres, l’état de pause et les durées d’impulsion sont des observations ponctuelles.

Les 32 derniers blocs de gestes sont partagés entre toutes les fenêtres et tous les clients. Chacun donne 65 535 gestes numérotés en ordre croissant. Une demande passive n’en évince aucun. Un geste valide en forme consomme son numéro avant le contrôle de révision et de case. Le moteur revérifie l’intervalle, la page et l’affectation à l’exécution. MOVE contrôle aussi le niveau attendu. Un MOVE privé de révision ne peut recycler un numéro déjà distribué comme reçu tactile historique. Les autres reçus tactiles continuent de fonctionner.

UP conserve la page, la case et le numéro du maintien initial. Après changement de page ou éviction du ticket, seule l’impulsion portant encore cette identité peut être relâchée. Un autre maintien reste intact. Le journal reçoit ASSIGN ou UNASSIGN en cas d’édition réussie. Aucune lecture ni aucun numéro de geste ne rejoint la sauvegarde. Les entrées REMOTE continuent d’adresser les huit premières cases. Le numéro de fenêtre n’établit aucune identité réseau ou matérielle.

## Vérifier et mesurer

```sh
cargo test --offline --locked -j2 --bin lanterne control::wing::tests
cargo test --offline --locked -j2 --test playback_windows --test playback_bank --test wing --test touch_pickup
cargo test --release --offline --locked -j2 --test playback_windows -- --include-ignored --nocapture
cargo build --release --offline --locked -j2 --bin lanterne
python3 -I -S -B -X utf8 tests/playback_windows.py --measure
```

Le test Python accepte aussi `--engine chemin`. Il vérifie les deux formats, les corruptions, la lecture croisée, les deux univers de 512 octets, l’édition, l’annulation, le rétablissement et la réouverture. Aucun équipement ni service externe n’est requis.

La plage d’affectations consultée couvre au plus quinze clés, les maintiens distants au plus 32 entrées par case et les libellés au plus 45 lectures. Avec les plus grandes largeurs de nombres et 45 noms de 80 octets, les réponses occupent au maximum 7 690 octets pour PLAYBACKS et 931 pour WING, préfixe OK compris et hors fin de ligne. Elles restent sous 8 192 et 1 024 octets. Les bornes historiques restent 4 096 et 512.

Le test injecte les deux réponses maximales par fragments de 31 octets dans les lecteurs locaux, après une trame et l’identification LOCALID. La limite de 2 048 caractères s’applique à cette identification initiale. Le moniteur du pupitre réattaché traite ensuite des lignes complètes. Il s’agit d’un essai en mémoire des décodeurs Unix et Windows sur un hôte Unix. Sur un hôte Windows, seul le décodeur Windows est chargé.

Le banc Rust affiche les durées de construction en mémoire pour 51 séries de 200 lectures, avec quinze séquences indépendantes et 32 impulsions simulées. Le banc Python chronomètre le temps CPU du décodage sur 31 séries de dix lectures. Ces mesures excluent le dessin, le transport et la latence du pupitre réel.
