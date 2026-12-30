# E7 · Réplique passive du spectacle

`lanterne --journal-node` démarre une réplique vide. Elle reçoit ses ordres sur l’entrée standard et renvoie ses réponses sur la sortie standard. Le parent possède les deux canaux et fournit les dates. La réplique ne lance aucun service, n’ouvre aucun fichier de spectacle et n’envoie rien à un appareil, au réseau ou à MadMapper.

Le mode local facultatif [de conservation](copies-noeud.md) s’active au démarrage par `--keep` et un chemin de copie validé. Aucun chemin de fichier ne circule dans le protocole. Les opérations hors ligne `--inspect` et `--restore-copy` se terminent sans ouvrir de session.

La bibliothèque expose `lanterne::journal_node::serve(reader, writer)` pour les mêmes échanges en mémoire. Chaque appel commence sans révision, sans préparation et avec une horloge à zéro. Aucun état ne survit à la fermeture des canaux. La [passerelle à trois voix](quorum.md) gère les connexions, les majorités et le droit d’émettre. Pour les sauvegardes sur disque, consulter [la réplication](replication.md).

## Échanges avec la passerelle

Chaque ordre commence par une ligne ASCII imprimable de **4 096 octets maximum, LF compris**. Les mots sont séparés par des espaces. Les verbes sont en majuscules. Les champs du protocole sont des entiers décimaux non signés sur 64 bits. La paire `R I` désigne la révision du journal et l’identifiant de la tentative de publication. La date `T` est exprimée en millisecondes.

| Ordre | Réponse de succès |
|---|---|
| `PREPARE R I N` puis N octets | `OK PREPARE R I N` puis les N octets vérifiés |
| `COMMIT R I` | `OK COMMIT R I` |
| `ABORT R I` | `OK ABORT R I` |
| `SYNC R I N` puis N octets | `OK SYNC R I N` puis les N octets vérifiés |
| `EXEC R I T ordre` | `OK EXEC R I T` |
| `RATEVIEW R I T S` | `OK RATEVIEW R I T S cue ordre génération taux temps fraction transition follow` |
| `TICK R I T` | `OK TICK R I T` |
| `FRAME R I T U` | `OK FRAME R I T U HEX` |
| `STATUS` | `OK STATUS committed=R:I pending=R:I clock_ms=T` avec `-` pour une version absente |
| `QUIT` | `OK QUIT` puis fermeture |

Chaque ligne se termine par LF. Pour les deux ordres de transfert, leur contenu commence immédiatement après le LF de l’en-tête et la lecture suivante commence après exactement N octets. Aucune ligne vide supplémentaire ne sépare les messages. La réplique vide son tampon de sortie après chaque réponse complète.

Exemple de requêtes pour engager un spectacle vide dont le journal occupe 17 octets, puis consulter son état.

```text
PREPARE 7 18 17
LANTERNE 1
END 0
COMMIT 7 18
STATUS
QUIT
```

Réponses attendues dans le même ordre.

```text
OK PREPARE 7 18 17
LANTERNE 1
END 0
OK COMMIT 7 18
OK STATUS committed=7:18 pending=- clock_ms=0
OK QUIT
```

## Validation et publication

Le corps est le texte UTF-8 exact de `Session::encode()`, limité à **32 Mio**. La réplique reconstruit le spectacle par `Session::decode`, réencode le journal puis compare chaque octet. Une enveloppe de sauvegarde disque et une conversion des fins de ligne sont refusées même si leur décodage réussit. La passerelle doit vérifier intégralement le corps retourné et son en-tête avant de compter la voix de la réplique. L’identifiant reste un compteur attribué par la passerelle.

- `PREPARE` garde le nouveau spectacle séparé du spectacle actif. La première révision est libre. Chaque préparation suivante vise la révision active plus un. L’identifiant doit dépasser tous ceux déjà acceptés, y compris ceux d’une tentative annulée. Une seule préparation est admise. La répétition de la même paire et des mêmes octets est acceptée.
- `COMMIT` installe la préparation correspondante. Le moteur reprend les lectures compatibles avec `inherit_live` à la dernière date acceptée. Les impulsions momentanées ne sont pas réarmées. Une répétition visant la révision déjà active est acceptée en l’absence de nouvelle préparation.
- `ABORT` abandonne uniquement la préparation désignée et laisse son identifiant consommé. La même révision peut être proposée avec un nouvel identifiant. Un ancien ordre ne peut pas résoudre cette nouvelle tentative.
- `SYNC` installe directement un spectacle à l’arrêt. La réplique accepte un saut vers une révision et un identifiant strictement supérieurs, ou la répétition exacte du journal actif. Si une préparation existe, seul un `SYNC` identique à celle-ci est accepté. Pour installer une autre version, le parent doit d’abord résoudre la préparation ou rouvrir une réplique vide. Une répétition de `SYNC` efface aussi le direct.

Un journal refusé après réception complète laisse les versions précédentes intactes. Les refus sont signalés par une seule ligne `ERR message`. Un en-tête illisible ou trop long, des champs de transfert invalides, une taille supérieure à la limite ou un corps tronqué entraînent ensuite la fermeture du canal. Une erreur du système pendant la lecture, l’écriture ou la vidange du tampon remonte au parent. Le parent doit retirer toute connexion incertaine du vote. Il lui revient aussi de borner les délais d’attente sur les canaux.

## Lecture et comparaison des trames

Seule la paire engagée accepte `EXEC`, `TICK`, `FRAME` et `RATEVIEW`. Les dates doivent être croissantes ou égales, y compris après `SYNC`. Un ordre refusé ne fait pas avancer cette horloge. Utiliser la même date et le même ordre de traitement sur toutes les répliques.

`EXEC` applique une seule commande de lecture parmi les formes suivantes.

```text
GO adresse
NEXT séquence
BACK séquence
STOP
STOP ALL
STOP séquence [fondu_ms]
TC PLAY
TC PAUSE
TC STOP
TC SEEK position_ms
EXEC touche GO
EXEC touche STOP [fondu_ms]
EXEC touche MOVE niveau
EXEC touche MOVE niveau séquence:cue niveau_actuel contact
EXEC touche FLASH durée_ms
EXEC touche SOLO durée_ms
RELEASE [page:touche]
HOLDSEQ séquence ON|OFF [ordre:génération]
RATESEQ séquence taux ordre:génération
```

Les gardes `ordre:génération` de cette liste sont internes. La passerelle traduit le [jeton de répétition](vitesse-repetition.md) du pupitre après vérification. `RATEVIEW` est un relevé séparé, absent de la liste des ordres `EXEC`. Il projette la séquence S à la date T sans avancer le curseur. La cue vaut zéro à l’arrêt. Une génération impaire indique la pause. Le taux est en pour cent, les temps en millisecondes et la fraction en centièmes de milliseconde. Un FOLLOW absent vaut `-`.

Par exemple, `EXEC 7 18 250 EXEC 1 FLASH 300` déclenche la touche 1 pendant 300 ms. La fonction publique `journal_node::volatile` contrôle les formes et les limites des mots. Le parent recompose la ligne avec un espace entre ces mots. Le moteur vérifie ensuite les plages, les adresses et la présence des objets. Les commandes d’édition, les macros, l’accès aux sorties et le pilotage distant sont exclus.

`TICK` avance la conduite avec `Engine::drive`. Les déclenchements vidéo sont consommés localement et ne donnent lieu à aucun message externe. `FRAME` calcule la trame de l’univers demandé, présent dans le patch et compris entre 1 et 32 768. Le champ `HEX` contient exactement 1 024 caractères hexadécimaux majuscules pour les 512 canaux dans l’ordre. Cette lecture ne déclenche aucune nouvelle cue de conduite. Pour observer les effets d’une échéance, envoyer `TICK` avant `FRAME` à la même date.

**Après une reconnexion, comparer aussi les trames.** Une réplique rattrapée par `SYNC` peut partager le journal actif tout en ayant perdu une lecture, une position temporelle ou un fader temporaire. Le parent doit rétablir un état de lecture commun et en vérifier le résultat avant de confier la sortie à cette copie. Une commande de lecture répétée est exécutée de nouveau. Après une réponse perdue, éviter de répéter aveuglément une commande relative comme `NEXT`. Le processus ne garantit ni conservation du direct après un arrêt ni décision de majorité autonome.

## Vérifications en mémoire

```sh
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked --test journal_node
cargo clippy --offline --locked --test journal_node -- -D warnings
```

Les essais fragmentent les en-têtes et les corps, limitent les écritures à cinq octets, contrôlent chaque vidange du tampon et simulent des ruptures de canaux. Ils vérifient aussi les changements de révision pendant un fondu, les tentatives annulées, les horloges régressives, les bornes de taille, la dernière adresse DMX et la différence entre journal rattrapé et lecture effectivement rétablie. Ils s’exécutent sans matériel.
