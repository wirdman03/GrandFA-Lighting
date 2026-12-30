# Banque de huit exécuteurs

`PLAYBACKS 31` lit les cases 1 à 8 de la page active au même instant.
Le tag est un entier décimal de 1 à 2⁶⁴ − 1, sans signe ni zéro initial.
La réponse commence par `OK PLAYBACKS #31` ou `ERR PLAYBACKS #31`.
Un tag illisible donne `#0`. La ligne reste sous 4 096 octets.

Le [lecteur Python](../ui/surface_playbacks.py) fournit `parse(message, 31)`.
Le résultat contient la révision, la page, le grand master, l’état aveugle,
la taille de la sélection, son premier ID et huit cases. Une case libre
vaut `None`. La lecture ne réserve aucun identifiant de geste.

Chaque case affectée décrit la cible `séquence:cue`, le nom de la cue
(80 octets UTF-8 au plus), la cue réellement en lecture, le mode, la priorité,
le fader et Soft LTP. La durée de transition et le temps restant suivent
l’horloge de la séquence, y compris en pause. Les maintiens suivent le
temps réel. Pour une même page et une même case, SOLO prime à l’affichage
sur FLASH, puis le contact dont la durée restante est la plus longue.
`sample` indique la dernière position locale connue, même avant rattrapage.

## Commander la case affichée

Envoyer aussi `WING 32` avec un nouveau tag obtenu par `wing_guard.request()`.
Construire `controls = authorize(bank, réponse_wing, 32, last)`.
Conserver `controls.base` comme prochain `last` sur ce moteur, zéro à la
première connexion. Les deux relevés doivent correspondre sur la révision,
la page, les cibles, les niveaux et les témoins. Une erreur ou un âge de
deux secondes impose une nouvelle lecture avant un geste.

Pour la case 4 de la page 1 affectée à 2:5, de niveau 32 768, les méthodes
construisent les lignes ci-dessous. Chaque geste prend un identifiant neuf
dans le bloc WING. Les envoyer dans l’ordre de construction.

| Méthode | Commande |
|---|---|
| `controls.go(4)` | `EXEC 1:4 GO 2:5 <révision> <id>` |
| `controls.stop(4)` | `EXEC 1:4 STOP 2:5 <révision> <id>` |
| `controls.move(4, 41000)` | `EXEC 1:4 MOVE 41000 2:5 32768 <révision> <id>` |
| `down, up = controls.press(4)` | `EXEC 1:4 FLASH 5000 2:5 <révision> <id>` puis `EXEC 1:4 UP <même_id>` |
| `controls.assign(4, "7:1")` | `WINGEDIT <révision> <id> 1:4 2:5 7:1` |

Le STOP concerne toute la séquence. Le MOVE rattrape le niveau par égalité
ou franchissement. Attendre le reçu `captured=true` avant de prendre la
valeur demandée pour le prochain `expected`. Un reçu `captured=false` laisse
la cible inchangée. Un refus impose de relire. Ne jamais rejouer un geste.

Conserver le UP dès la pression. L’envoyer au relâchement, à la perte de focus
ou avant un changement de page, même si le reçu du DOWN tarde. Après
`PAGE 2`, attendre `OK PAGE 2` et de nouveaux relevés. Un ancien UP ne retire
aucun nouveau contact. Une perte du client local provoque RELEASE dans le
moteur. L’impulsion expire aussi au plus tard à cinq secondes.

Voir [les règles de conduite des exécuteurs](wing.md). Les essais privés
utilisent une horloge contrôlée, les tubes du moteur et deux rattachements
locaux successifs sans sortie armée.

~~~sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo build --offline --locked -j1
cargo test --offline --locked -j1 --test playback_bank --test wing --test touch_pickup -- --test-threads=1
python3 tests/surface_playbacks.py -v
~~~
