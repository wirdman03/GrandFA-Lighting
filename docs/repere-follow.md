# Recaler un repère après un FOLLOW

**Rechercher le même repère après un FOLLOW conserve la cue atteinte, sa pause et son fondu.** Son identité dépend de la séquence, de la date du repère et de la cue réellement désignée à cette date. La cue affichée en lecture peut déjà être sa voisine, voire une cue plus lointaine.

## Pendant la conduite

| Geste | Effet au prochain rendu |
| --- | --- |
| Renuméroter la cue du repère, annuler ou rétablir la renumérotation puis rechercher la même date | Le repère déjà consommé ne relance ni la lumière ni ses liens vidéo. |
| Modifier des parties, des temps ou des écritures puis rechercher le même repère | Le fondu conserve ses temps initiaux. Les références de presets actives suivent toujours leur cible. L’attente FOLLOW est relue en direct. |
| Remplacer le repère par une autre cue à la même date, puis revenir à cette date | La nouvelle cible part une fois, même si elle réutilise le numéro d’une cue supprimée. Modifier le repère seul ne lance rien. |
| Placer la même cue à une autre date et franchir ce second repère | Ce nouveau départ est volontaire. |
| Revenir avant le premier repère d’une piste toujours pilotée par la frise | La piste est libérée. Le repère est réarmé pour le prochain passage. Un GO manuel garde la main selon les [règles du timecode](timecode.md). |
| Ouvrir le spectacle sauvegardé | La frise et les séquences sont à l’arrêt. La première recherche peut de nouveau appeler la cue du repère. |

Une recherche ne suspend pas les autres automates. Un FOLLOW qui arrive normalement à échéance peut partir sur la même passe. Si un **nouveau** repère de la même séquence est aussi atteint, il reste prioritaire. Les [temps de partie](parts.md), la [vitesse locale](vitesse-sequence.md) et les [règles de suivi](origine-cues.md) gardent leur sens.

## Cas de répétition

Sur un spectacle synthétique vide sans sortie armée, programmer deux niveaux successifs sur le même gradateur et confier le premier départ à la frise. Attendre que la feuille indique la cue 20 avant la deuxième série.

~~~text
PATCH 1 1 1 DIM16
SELECT 1
SET DIM 11111
STORE 9:10 0
SET DIM 54444
STORE 9:20 0
CLEAR
FOLLOW 9:10 100
TC ADD 100 9:10
TC SEEK 100
~~~

~~~text
HOLDSEQ 9 ON
FOLLOW 9:10 OFF
RATEVIEW 9 1
MOVECUE 9:10 9:11
UNDO
TC SEEK 100
RATEVIEW 9 2
TRACE 1 DIM
~~~

Après le rendu, la seconde lecture indique encore la cue 20 en pause. Le jeton, la position et le mot DMX 54 444 sont inchangés. Dans l’ancienne version, l’annulation corrigeait le numéro de la lecture éclairée mais oubliait le repère antérieur. Le recalage relançait la cue 10 à 11 111. Si le FOLLOW était resté armé, la cue 20 pouvait ensuite repartir elle aussi. L’erreur inverse empêchait le départ d’une nouvelle cue réutilisant le numéro 10 à la même date.

## Contrôle des deux couches

Le parcours à horloge imposée utilise le gradateur et le panoramique sur quatre octets, dont la paire PAN est inversée. Le repère déclenche la cue 10, suivie de la 20 puis de la 30. BLOCK matérialise les liens de la 20. ONLY y change les deux couches du gradateur et rétablit dans la 30 les liens d’origine avec leurs décalages.

| Date du moteur | Résultat attendu |
| ---: | --- |
| 0 ms | DIM vaut 30 000 − 3 000, PAN vaut 10 000. Réglage de la lecture à 137 %. |
| 13 ms | L’attente de 17 ms est atteinte. La cue 20 commence avec 0,81 ms de reliquat. |
| 263 ms | Pause à 343,31 ms locales. La partie 7 a un délai de 250 ms et un fondu de 1 000 ms. DIM vaut 31 866 − 3 187, soit 28 679. Le temps individuel de PAN donne 34 331. |
| 400 à 999 ms | Renumérotation des deux cues, autres durées pour les prochains GO et attente finale de 7 ms. La reliaison du preset absolu fait passer DIM à 29 612 pendant la pause. L’annuler puis la rétablir redonne les deux niveaux. Rechercher le repère ne provoque aucun départ. |
| 1 000 ms | Reprise à 157 %. Les nouveaux temps de partie ne remplacent pas les 1 250 ms de la transition déjà engagée. |
| 1 582 ms | 343,31 + 582 × 1,57 = 1 257,05 ms. La cue 30 part une fois avec 0,05 ms locale. |
| 1 837 ms | Les anciennes références rétablies par ONLY suivent leurs nouvelles valeurs. DIM vaut 10 000 − 1 500, PAN vaut 11 111. |

## Portée et vérifications

Le moteur associe à chaque repère joué l’identité interne, stable dans sa séquence, de la cue appelée. Le contrôle s’effectue au franchissement ou au recalage. Il reste borné à un témoin par séquence pilotée. Le lecteur de frise autonome, sans spectacle associé, continue de comparer la date et le numéro. Aucun champ n’est ajouté aux commandes ou au journal.

Une annulation qui remonte avant la **création** de la cue d’origine retire le témoin de doublon. Une nouvelle branche d’historique pourrait réutiliser à la fois le numéro et le compteur interne. Le moteur conserve le droit de libérer la piste lors d’un retour avant le premier repère. Une suppression annulée alors que la création reste dans l’historique retrouve au contraire la même identité.

Le test du processus privé vérifie le témoin local de 512 octets, les deux TRACE, les jetons, une vraie modification de cible et la reprise à froid. Il allonge les fondus et calcule les niveaux à partir de l’instant réellement lu en pause. Les essais Rust contrôlent les notifications vidéo internes. Aucun de ces contrôles n’atteste une réception par un projecteur ou un logiciel vidéo.

~~~sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=1
export CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0
cargo test --offline --locked -j1 --lib timecode::
cargo test --offline --locked -j1 --test follow_marker --test temps_conduite --test conduite_transition --test parts --test tracking_view --test sequence_rate --test timeline
cargo build --offline --locked -j1 --release --bin lanterne
python3 -B -W error tests/follow_marker_protocol.py
~~~
