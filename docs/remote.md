# Télécommandes MIDI et OSC du banc local

Une liaison associe une commande physique simulée à une action de conduite. Les messages sont fournis à Lanterne sous forme d’octets hexadécimaux. Le moteur calcule le retour d’état à la demande. Ces commandes n’ouvrent aucun port MIDI, matériel ou réseau. Les deux protocoles servent ici à piloter la lumière. Une cue dotée d’un [lien vidéo](madmapper.md) conserve le déclenchement habituel du pair simulé.

## Exemple complet

Cet extrait s’applique à une session vide. Une note commande la première cue, le contrôleur 7 son fader et un bouton OSC à l’adresse `/stop` l’arrête.

```text
PATCH 1 1 1 DIM
SELECT 1
SET DIM 65535
STORE 1 0
CLEAR
ASSIGN 1:1 1:1
REMOTE BIND 1 42 NOTE 1 60 GO 1:1
REMOTE BIND 2 42 CC 1 7 EXEC 1 MOVE
REMOTE BIND 3 43 OSC 2F73746F70 B STOP 1
REMOTE IN 42 MIDI 903C7F
REMOTE IN 42 MIDI 803C00
REMOTE FEEDBACK 1
REMOTE IN 42 MIDI B0077F
REMOTE IN 42 MIDI B00740
REMOTE STATE 2
REMOTE IN 43 OSC 2F73746F700000002C540000
REMOTE IN 43 OSC 2F73746F700000002C460000
```

La note lance la cue une seule fois. Le relâchement laisse la lecture active. Le retour de la liaison 1 vaut alors `REMOTE RETURN 42 MIDI 903C7F`. Le premier CC rejoint le fader en haut de course. Le second amène la séquence à 33 026 sur 65 535, soit 129 sur le premier canal DMX calculé. Le message OSC vrai arrête la séquence. Le message faux réarme le bouton.

## Définir les liaisons

| Commande | Comportement |
|---|---|
| `REMOTE BIND id source NOTE canal note action` | Écoute une note précise. Canal de 1 à 16, note de 0 à 127. |
| `REMOTE BIND id source CC canal contrôleur action` | Écoute un contrôleur de 0 à 119 sur le canal indiqué. |
| `REMOTE BIND id source OSC chemin_hex type action` | Attend une adresse OSC littérale, avec un seul argument du type déclaré. |
| `REMOTE UNBIND id` | Retire une liaison et son éventuelle impulsion. |
| `REMOTE LIST` | Rend les liaisons triées sous la forme `id@source@entrée@action`. Par exemple `1@42@NOTE:1:60@GO:1:1`. |

L’identifiant de liaison va de 1 à 64. Réutiliser un identifiant remplace sa liaison après validation. La source, de 1 à 65 535, distingue deux contrôleurs simulés qui emploient les mêmes adresses. Une même entrée ne peut avoir deux liaisons sur une source. Pour OSC, cette règle s’applique même si les types diffèrent.

Les adresses OSC distinguent les majuscules des minuscules. La valeur `chemin_hex` encode les caractères de l’adresse seule, sans terminaison ni alignement. Par exemple `/Go` devient `2F476F` et `/go` devient `2F676F`. Le chemin doit occuper de 2 à 96 octets ASCII, commencer par une barre oblique et comporter des segments non vides. Les espaces, jokers et expressions de sélection sont refusés.

### Modifier une liaison à partir de la liste affichée

Pour éviter qu’un opérateur écrase une liaison réaffectée pendant sa saisie, conserver la révision de la liste. Voici un exemple sur un moteur neuf, sans spectacle.

```text
REMOTE LIST 10 CUES3
OK REMOTE LIST #10 revision=0 count=0
REMOTE EDIT 11 0 BIND 1 42 NOTE 1 60 EXEC 1 GO
OK REMOTE EDIT #11 BIND 1 revision=1
REMOTE LIST 12 CUES3
OK REMOTE LIST #12 revision=1 count=1 1@42@NOTE:1:60@EXEC:1:GO
REMOTE EDIT 13 1 UNBIND 1
OK REMOTE EDIT #13 UNBIND 1 revision=2
```

Le ticket positif identifie la demande. La révision et le nombre de liaisons viennent du même relevé. Contrôler le ticket, le compte exact et l’ordre croissant des numéros avant d’utiliser un numéro libre. Une lecture plus récente d’une seule ligne ne remplace pas une liste complète.

Le moteur compare la révision avant l’écriture. Le reçu confirme le ticket, l’opération, le numéro et la révision suivante. Un refus demande une nouvelle lecture. Si la sauvegarde échoue après modification, le message `ERR commande appliquée` indique que le changement est déjà actif. Ne pas effectuer de nouvel envoi automatique. Le journal conserve uniquement `REMOTE BIND` ou `REMOTE UNBIND`, sans ticket. Les commandes courtes demeurent accessibles en console.

### Actions autorisées

| Action | Effet et retour actif |
|---|---|
| `GO s:c` | Lance la cue existante. Le voyant indique si cette cue est en lecture. Le numéro de séquence implicite vaut 1. |
| `STOP s` | Arrête la séquence. Le voyant s’allume lorsqu’elle est arrêtée. |
| `NEXT s`, `BACK s` | Passe à la cue suivante ou précédente. Le voyant signale qu’un déplacement est possible dans le sens choisi. |
| `EXEC case GO`, `EXEC case STOP` | Commande la cible de la case sur la page active. GO suit la cue, STOP suit l’arrêt de sa séquence. |
| `EXEC case DOWN FLASH`, `EXEC case DOWN SOLO` | Maintient une impulsion tant que la touche reste enfoncée, avec une limite de cinq secondes. Le voyant suit l’impulsion de cette liaison. |
| `EXEC case MOVE` | Pilote le fader de la séquence après capture. Le retour donne le niveau réel. Les CC et les types OSC I et F sont acceptés. |

Les cases vont de 1 à 8. Une liaison peut être préparée avant l’affectation d’une case. La commande vers une case vide échoue. La cible des impulsions est celle de la page au moment de l’appui. Les ordres de lancement ou d’arrêt prennent la main sur le suivi de la séquence par le timecode. Une entrée distante ne peut exécuter ni une commande libre, ni une macro, ni une modification du spectacle.

## Signaux et retours

`REMOTE IN source MIDI hex` accepte exactement trois octets. Une note commence avec une vélocité non nulle. Un Note Off, quelle que soit sa vélocité, ou un Note On de vélocité zéro la relâche. Un CC commandant un bouton est enfoncé à partir de 64. En fader, la plage 0 à 127 est convertie par arrondi en 0 à 65 535. Les numéros 120 à 127 sont réservés aux messages de mode de canal. Le statut implicite entre messages n’est pas pris en charge. [MIDI Association, messages MIDI 1.0](https://midi.org/summary-of-midi-1-0-messages) et [AMEI, tableau II](https://amei.or.jp/midistandardcommittee/MIDI1.0.pdf#page=105).

`REMOTE IN source OSC hex` accepte un message complet de 108 octets au maximum. L’adresse et la chaîne de type sont terminées et complétées par des octets nuls jusqu’au multiple de quatre. Les valeurs numériques sont en ordre réseau. Les types doivent correspondre à la liaison. Les paquets groupés, les arguments supplémentaires et les octets résiduels sont refusés. [Spécification OSC 1.0](https://opensoundcontrol.stanford.edu/spec-1_0.html).

| Type de liaison | Type sur le fil | Interprétation du banc |
|---|---|---|
| `I` | `,i` | Entier signé 32 bits limité à 0–65 535. Une valeur non nulle enfonce un bouton. Les retours de bouton valent 0 ou 1. |
| `F` | `,f` | Flottant 32 bits fini entre 0 et 1 inclus. Seuil du bouton à 0,5. Arrondi sur 16 bits pour les niveaux. |
| `B` | `,T` ou `,F` | Vrai ou faux sans donnée après la chaîne de type. Le type OSC `,b` correspond à un bloc binaire et est refusé. |

La réponse d’entrée contient `id` et `edge`. `DOWN` signale le premier appui, `HOLD` une répétition sans déclenchement, `UP` un relâchement. Une entrée valide mais impossible à exécuter, par exemple NEXT en fin de séquence, garde l’appui en mémoire. Il faut relâcher la touche avant de réessayer. Une erreur de format ou de type ne modifie aucun appui.

`REMOTE STATE id` renvoie `source`, `held` pour le niveau haut reçu, `available` pour la présence de la cible ou la possibilité d’avancer, `active` pour le voyant ou la capture du fader et `level` entre 0 et 65 535. La présence d’une case ne garantit ni une intensité dans la cue ni une place libre pour une impulsion.

`REMOTE FEEDBACK id` construit une ligne `REMOTE RETURN source MIDI hex` ou `REMOTE RETURN source OSC hex`. Le retour emploie le même canal ou la même adresse et le même type que la liaison. Réinjecter cette ligne complète produit `REMOTE IGNORED RETURN` sans action. L’identification du retour repose sur le sens indiqué par le banc. Une future passerelle devra conserver cette séparation. Un message réétiqueté `IN` est traité comme une nouvelle entrée.

## Vérification de la cible du simulateur

Commencer par `REMOTE LIST`, puis demander `REMOTE STATE 1 9` pour la liaison 1 et la requête 9. Le moteur de conduite fournit le descripteur de la liaison, la page et la cible de l’exécuteur, et la révision du spectacle dans le même relevé. Exemple de bouton simulé sur une liaison NOTE de la source 42.

```text
REMOTE STATE 1 9
OK REMOTE STATE #9 id=1 source=42 held=0 available=1 active=0 level=0 route=1@42@NOTE:1:60@EXEC:1:DOWN:SOLO page=1 target=1:1 revision=7
REMOTE TEST 11 7 1 1 1:1 42 MIDI 903C7F
OK REMOTE TEST #11 id=1 edge=DOWN
REMOTE UP 42 NOTE 1 60
```

Le numéro de requête est un entier positif sur 64 bits sans zéro initial. Vérifier que le descripteur correspond à la ligne de la liste. Reprendre la révision, le numéro de liaison, la page, la cible et la source dans cet ordre. Pour une action directe, les deux champs de page et cible valent `- -`. Un exécuteur libre donne le numéro de page et la cible `-`, sans autoriser de départ. Les commandes de pas NEXT et BACK gardent leur comportement relatif à la lecture au moment du geste.

Le moteur compare la révision et les coordonnées de l’exécuteur à l’instant de traiter le message. Il contrôle aussi la source, l’adresse, le protocole et le type. Ainsi, un changement de page intervenu sans édition du spectacle peut provoquer un refus. Une réponse composée de `ERR REMOTE TEST #11` et du motif demande de vérifier l’état avant tout nouvel appui. Un échec de confirmation vidéo peut survenir **après** le départ lumière. Ne pas répéter l’ordre automatiquement. Les numéros de requête servent à reconnaître les réponses et ne rendent pas une répétition inoffensive.

Pour afficher l’état et son retour ensemble, utiliser `REMOTE STATE 1 9 FEEDBACK`. Le moteur ajoute au relevé numéroté les octets qu’il a calculés à partir du même niveau. Par exemple, un contrôleur MIDI CC 7 du canal 1 à 32 768 sur 65 535 produit `feedback=MIDI B00740`. À 32 767, il produit `feedback=MIDI B0073F`. Le retour contient l’adresse et le type OSC pour une liaison OSC.

Le pupitre contrôle le descripteur, l’état, le niveau et le paquet avant d’activer les gestes. Un ancien `REMOTE RETURN` sans ticket ne peut pas compléter le relevé. La lecture du retour ne consomme aucun départ lumière ou vidéo. Les formes sans `FEEDBACK` restent disponibles.

L’ancien `REMOTE IN` reste un message d’entrée brut. Un `REMOTE STATE` sans numéro de requête garde sa réponse courte. Les vérifications d’écran appartiennent au protocole de conduite et ne remplacent pas les règles d’acquisition des entrées physiques. Le relâchement reste possible à l’adresse d’origine sur la même session.

`python3 -B tests/remote_test_protocol.py` couvre la réaffectation de SOLO vers une cue vidéo, son annulation puis son rétablissement, les changements de page, une case libre et la capture de fader. La simulation n’ajoute aucune donnée au journal.

## Appuis, capture et déconnexion

- Les appuis simultanés restent indépendants, y compris plusieurs touches ou surfaces visant la même case. Le moteur limite à 32 les impulsions locales et distantes actives ensemble. La répétition d’un appui ne prolonge pas les cinq secondes.
- `PICKUP` indique que le fader physique doit rejoindre le niveau actuel. `MOVE` confirme l’égalité ou le franchissement de ce niveau par deux mesures d’une même liaison sur la même page. Une autre surface qui déplace le fader oblige à reprendre la capture sur cette séquence. Les séquences indépendantes conservent leurs mesures. Le niveau piloté reste transitoire.
- `REMOTE UP id` relâche la liaison actuellement affectée à ce numéro.
- Pour une touche dont l’affectation peut changer en cours d’appui, conserver sa source et son adresse initiales. `REMOTE UP source NOTE canal note`, `REMOTE UP source CC canal contrôleur` ou `REMOTE UP source OSC chemin_hex type` libèrent uniquement cette commande physique, même après suppression ou déplacement de la liaison. Pour OSC, l’ancien type I, F ou B reste accepté si la liaison change de type sur ce même chemin. Répéter le relâchement est sans effet. Le geste annule la capture de cette commande sans déplacer le fader ni lancer la nouvelle cible.
- `REMOTE RELEASE source` réinitialise les appuis et la capture de la source, en conservant les niveaux de séquence déjà atteints. `RELEASE page:case` libère les impulsions de la case d’origine. Une réaffectation de case a le même effet. Le bouton maintenu doit encore revenir au niveau bas.
- `RELEASE`, également envoyé par le serveur de session Unix à la perte du pupitre, réinitialise toutes les touches et captures. `STOP ALL` arrête aussi les lectures. Voir les [exécuteurs](wing.md).
- Seuls `BIND` et `UNBIND` du groupe `REMOTE` entrent dans le journal. `UNDO` et `REDO` abandonnent les impulsions et les échantillons de capture. Ils conservent le souvenir des touches enfoncées pour bloquer une répétition, même si une liaison est provisoirement retirée ou change de type OSC. Le relâchement reconnu d’une entrée retirée donne `id=0 edge=UP`. Au maximum 128 entrées hautes sont mémorisées, anciennes adresses comprises. En cas de saturation, relâcher les touches ou réinitialiser la source concernée. Le chargement d’un spectacle repart sans commande distante active.

## Vérification et choix d’implémentation

```sh
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked --test remote --test wing
cargo clippy --offline --locked --test remote -- -D warnings
```

Les essais à horloge simulée vérifient les 128 valeurs de CC dans les deux sens, les octets OSC et leur alignement, les retours réinjectés, les actions refusées, la perte de contrôle, la saturation, les annulations et la capture entre plusieurs surfaces. Les tests de ce module utilisent les valeurs DMX calculées et les identifiants vidéo demandés. Aucune validation sur périphérique physique n’est déduite de ces essais.

Le [manifeste de rosc](https://github.com/klingtnet/rosc/blob/master/Cargo.toml) indique une double licence MIT ou Apache-2.0 et les dépendances `nom`, `byteorder` et, par défaut, `time`. La bibliothèque [midi-msg](https://github.com/AlexCharlton/midi-msg/blob/master/Cargo.toml) est sous licence MIT avec notamment `micromath`. Le moteur conserve une implémentation ciblée originale en Rust standard, limitée aux messages complets décrits ici. Aucun de ces composants n’est intégré ou redistribué.
