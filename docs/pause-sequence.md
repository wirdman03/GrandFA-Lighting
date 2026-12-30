# Suspendre et reprendre une séquence

`HOLDSEQ 2 ON` suspend le déroulement de la séquence 2. `HOLDSEQ 2 OFF` le reprend au même point. Les autres séquences continuent. **La sortie DMX peut encore évoluer pendant la pause** sous l’effet d’une autre séquence, des horloges partagées, d’une entrée ou des réglages du pupitre.

## Exemple de conduite

Depuis un spectacle vide, préparer un gradateur 16 bits et deux cues. La première attend 200 ms, monte à 50 000 en 1 000 ms, puis attend encore 500 ms avant la suivante.

~~~text
PATCH 1 1 1 DIM16
SELECT 1
SET DIM 50000
STORE 2:1 1000 200
SET DIM 10000
STORE 2:2 0
FOLLOW 2:1 500
CLEAR
GO 2:1
~~~

Avec le premier lancement du spectacle, 600 ms exactement après le GO, les échanges suivants illustrent la pause. Les lignes commençant par `OK` sont les réponses du processus.

~~~text
HOLDVIEW 2 8
OK HOLDVIEW #8 seq=2 cue=1 state=RUNNING token=1:0 elapsed_ms=600 transition_ms=600 follow_ms=1100
HOLDSEQ 2 ON 1:0
OK HOLDSEQ seq=2 cue=1 state=HELD token=1:1
HOLDVIEW 2 9
OK HOLDVIEW #9 seq=2 cue=1 state=HELD token=1:1 elapsed_ms=600 transition_ms=600 follow_ms=1100
~~~

Le projecteur reçoit 20 000. Sur cet exemple sans autre source, cette valeur persiste pendant toute la pause. Pour reprendre, envoyer le jeton du dernier relevé.

~~~text
HOLDSEQ 2 OFF 1:1
OK HOLDSEQ seq=2 cue=1 state=RUNNING token=1:2
~~~

La montée se termine 600 ms plus tard. Après 1 100 ms de reprise, la première passe de rendu arrivée à l’échéance lance la cue 2 à 10 000.

## Lire l’état et protéger un geste du pupitre

`HOLDVIEW séquence requête` fournit un relevé ponctuel. `HOLDSEQ séquence ON|OFF [ordre:génération]` demande explicitement l’état voulu. Les séquences et les cues vont de 1 à 65 535. Le numéro de requête, les composantes du jeton et les temps en millisecondes sont des entiers non signés sur 64 bits. Les entrées numériques de ces deux commandes acceptent de 1 à 20 chiffres décimaux, sans signe.

| Champ | Sens |
| --- | --- |
| `state=RUNNING` | Cue active, y compris après la fin du fondu. |
| `state=HELD` | Cue active dont l’horloge locale est suspendue. |
| `state=IDLE` | Aucune cue active, même si une libération progressive est en cours. |
| `token` | Ordre de lancement du GO puis génération de la pause locale. |
| `elapsed_ms` | Temps de lecture depuis ce GO, hors pauses. |
| `transition_ms` | Reste jusqu’à la fin du plus long ensemble délai et fondu, toutes pistes absolues et relatives confondues. |
| `follow_ms` | Reste total, transition comprise, avant le départ automatique. `-` en l’absence d’attente ou de cue suivante. `0` signifie que l’échéance locale est atteinte. |

Une séquence inconnue ou à l’arrêt donne une réponse sans créer de séquence ni modifier la sélection.

~~~text
HOLDVIEW 77 10
OK HOLDVIEW #10 seq=77 cue=- state=IDLE token=0:0 elapsed_ms=0 transition_ms=0 follow_ms=-
~~~

Un départ réussi produit un nouvel ordre et une génération zéro. Chaque changement réel incrémente la génération, impaire pendant la pause, paire en lecture. Répéter le même état est sans effet. Avec jeton, le contrôle intervient **avant** ce test. Un jeton dépassé entraîne `ERR HOLDSEQ lecture modifiée, relire HOLDVIEW` même si l’état demandé est déjà affiché. Sans jeton, la commande agit sur la lecture en cours à sa réception. Aucune pause ne peut être préparée sur une séquence inactive.

Pour une vue opérateur, associer chaque relevé à sa requête et à sa séquence, envoyer le jeton affiché, puis relire l’état après un rejet. Écarter les anciens relevés après remplacement du spectacle ou reconnexion. Les numéros de lancement peuvent recommencer dans un autre moteur. Les erreurs de lecture commencent par `ERR HOLDVIEW #requête`, avec `#0` en l’absence de requête valide. Le format de `SHEET` reste inchangé et une cue suspendue y figure toujours comme active.

## Ce qui se passe pendant la pause

- Les délais et fondus, les effets `PHASER`, les cycles `FREE` et les corrections signées de la séquence suivent son temps local. Une nouvelle piste suspendue avant son délai reste en attente. Une piste déjà présente conserve le point de départ prévu pendant ce délai.
- Les cibles des cycles `TC` et `SYNC1` à `SYNC16` restent à l’heure de leur référence. Avec un fondu arrêté à 40 %, le calcul continue d’utiliser 40 % du chemin vers la cible **actuelle**. Les niveaux pilotés par `TC LEVEL` continuent également.
- Les séquences en pause concourent toujours selon leurs priorités, leur ordre de lancement et leurs modes de fusion. Une reprise conserve cet ordre. Un changement de fader, de master ou de priorité prend effet selon les règles habituelles. Les propriétaires de la base et de la correction peuvent différer. `TRACE 1 DIM` permet de les identifier.
- Le programmeur, les impulsions `FLASH` et `SOLO`, les entrées et leurs délais de perte ou de retour continuent. `RELEASE` libère les contacts. La pause de lecture se commande séparément.

Un `GO` réussi remplace la lecture suspendue, même sur la même cue. `NEXT`, `BACK`, les exécuteurs, les télécommandes et `MM GO` utilisent le même chemin de lancement. Le moteur prélève directement les valeurs précédentes avec le temps local arrêté et les gains actuels. Un nouveau fondu prend ainsi son départ sans avancer artificiellement l’ancienne cue ni réappliquer le fader à un niveau déjà pondéré. Un lancement refusé conserve la pause.

`STOP 2 1000` arrête la lecture immédiatement et libère ses contributions sur 1 000 ms de temps réel. La pause disparaît. `STOP ALL` arrête aussi les autres séquences et le transport. `TC PAUSE` et `TC STOP` pilotent le transport partagé. Un repère de timecode peut remplacer une cue suspendue. Une recherche avant le premier repère peut retirer la lecture que ce transport contrôlait. La pause locale ne reprend pas la main sur le timecode.

## Départs automatiques et sorties de cue

La durée de transition est fixée au GO. Une modification de `CUE_TIME` prendra effet au prochain lancement. En revanche, l’attente `FOLLOW` et l’existence d’un successeur sont relues pendant la conduite. Si l’attente est raccourcie au point d’être déjà échue pendant la pause, la séquence devient éligible dès la reprise. Elle garde sa place après les séquences dont l’échéance réelle était antérieure.

Le moteur trie les départs automatiques par échéance sur l’horloge de rendu, puis par numéro de séquence. Il en exécute au plus un par séquence et par passe. Un repère de timecode pour la même séquence dans cette passe a priorité. Il n’y a ni rattrapage en rafale ni retour implicite au début.

Les commandes de pause et de lecture d’état ne produisent aucun départ de cue, de vidéo MadMapper ou de message MIDI. Les notifications `take_launch` et `take_mapper_cue` restent liées au lancement effectif. Un `FOLLOW` déjà dû peut donc produire le départ **suivant** dès la première passe après `OFF`.

## Sauvegarde, annulation et références

Ces deux commandes sont volatiles. Elles n’altèrent ni la révision du spectacle ni les piles d’annulation et de rétablissement. Elles sont exclues des macros, de `BATCH` et des actions directes d’une liaison `REMOTE`. `RESUME` conserve son usage de récupération de fichier.

Les modifications compatibles, `UNDO` et `REDO` conservent la lecture et sa pause lorsque la cue active et ses dépendances sont toujours identifiables. Une renumérotation de la même cue conserve le jeton. Si l’annulation retire la cue active, la lecture s’arrête. Rétablir la cue dans le spectacle ne relance rien. Les sauvegardes v1 et v2 se rechargent à l’arrêt.

Le jeton de pause est indépendant du repère `playback` de `REFS` et `REFPLAN`. Suspendre ou reprendre une cue ne change ni ses liens, ni leur nombre, ni l’ordre de son lancement. La revue d’un [lot de presets](presets-lots.md) reste utilisable tant que son contexte reste valable. `TAKE` continue de lire la valeur fixe du programmeur. Modifier la définition d’un preset lié peut donc modifier immédiatement le rendu, y compris pendant la pause.

## Références et vérification

Le manuel grandMA3 2.5 décrit l’interruption des délais, des fondus et des phasers. [Play Back Cues](https://help.malighting.com/grandMA3/2.5/HTML/cue_playback.html) La commande de pause y permet de demander explicitement l’état actif ou inactif. [Pause Keyword](https://help.malighting.com/grandMA3/2.5/HTML/keyword_pause.html) Lanterne définit ses propres commandes, son jeton de contrôle et les règles ci-dessus pour les horloges partagées et les reprises.

`cargo test --offline --locked --test sequence_hold` utilise des temps simulés et des trames en mémoire. Les tests comparent les canaux DMX et leurs propriétaires, les déclenchements, les échéances concurrentes, les limites de temps et les sauvegardes. Un essai compare 1 500 demandes de pause ou reprise à un second moteur qui avance exclusivement du temps joué. Aucun périphérique ni socket n’est nécessaire.
