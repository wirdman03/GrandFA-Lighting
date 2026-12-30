# Régler la vitesse d’une séquence en cours

`RATESEQ` accélère ou ralentit une séquence déjà lancée. Choisir un entier de **1 à 400 %**. À 200 %, la séquence joue deux secondes en une seconde. À 50 %, elle joue une demi-seconde. Ramener la vitesse à **100 %** pour retrouver les durées programmées. Utiliser [la pause locale](pause-sequence.md) pour arrêter la progression à l’endroit voulu.

Le geste prend effet au point de lecture courant. Il conserve l’ordre du dernier GO, les priorités, les faders et les autres séquences. Une variation de vitesse peut donc changer quelle source produit l’intensité la plus haute au fil du temps. Elle ne déclenche à elle seule aucun GO, lien de cue ou armement.

## Exemple en conduite

Reprendre l’exemple de [pause](pause-sequence.md) depuis un spectacle vide. La séquence 2 doit avoir démarré avec `GO 2:1`. Sa première cue attend 200 ms, monte à 50 000 en 1 000 ms, puis attend 500 ms avant la suivante. Envoyer uniquement les lignes de commande. Les lignes `OK` représentent les réponses du moteur.

À l’instant du premier départ, lire le jeton de la séquence et demander 150 %.

~~~text
RATEVIEW 2 7
OK RATEVIEW #7 seq=2 cue=1 state=RUNNING token=1:0 rate=100 elapsed_ms=0 fraction=0 transition_ms=1200 follow_ms=1700
RATESEQ 2 150 1:0
OK RATESEQ seq=2 cue=1 state=RUNNING token=1:2 rate=150
~~~

401 ms plus tard sur une horloge simulée, la séquence a joué 601,50 ms. Il reste 598,50 ms de transition et 1 098,50 ms avant la cue suivante en temps de séquence. Les deux décomptes s’affichent à la milliseconde supérieure.

~~~text
RATEVIEW 2 8
OK RATEVIEW #8 seq=2 cue=1 state=RUNNING token=1:2 rate=150 elapsed_ms=601 fraction=50 transition_ms=599 follow_ms=1099
HOLDSEQ 2 ON 1:2
OK HOLDSEQ seq=2 cue=1 state=HELD token=1:3
RATESEQ 2 100 1:3
OK RATESEQ seq=2 cue=1 state=HELD token=1:5 rate=100
HOLDSEQ 2 OFF 1:5
OK HOLDSEQ seq=2 cue=1 state=RUNNING token=1:6
~~~

Le gradateur de cet exemple vaut 20 075 au moment de la pause. Sa position reste celle de 601,50 ms pendant la modification à 100 %. Après reprise, 599 ms suffisent pour terminer la montée. La cue suivante devient éligible après 1 099 ms. En situation réelle, lire chaque jeton affiché et tenir compte du temps écoulé entre les commandes.

## Lire et protéger un réglage

`RATEVIEW séquence requête` fournit un instantané. La séquence va de 1 à 65 535. Le numéro de requête est un entier non signé sur 64 bits renvoyé derrière `#`. Les commandes utilisent des chiffres décimaux. Une erreur de lecture commence par `ERR RATEVIEW #requête`, avec `#0` si le numéro est invalide.

| Champ | Interprétation |
| --- | --- |
| `state` | `RUNNING` tant que la lecture existe, même à la fin du fondu. `HELD` pendant sa pause. `IDLE` à l’arrêt ou si la séquence est inconnue. |
| `token` | Numéro du départ réussi suivi de la génération de l’horloge de cette lecture. |
| `rate` | Pourcentage actuel ou prévu à la reprise. |
| `elapsed_ms`, `fraction` | Millisecondes entières et centièmes de milliseconde joués dans la cue. `fraction=5` ajoute 0,05 ms. |
| `transition_ms` | Temps local restant jusqu’au dernier délai et fondu, parties et corrections relatives comprises. |
| `follow_ms` | Temps local restant jusqu’au départ automatique, transition comprise. `-` si aucune attente ou aucune cue suivante, `0` lorsque l’échéance est atteinte. |

Une lecture inactive n’est jamais créée par la consultation.

~~~text
RATEVIEW 2 9
OK RATEVIEW #9 seq=2 cue=- state=IDLE token=0:0 rate=100 elapsed_ms=0 fraction=0 transition_ms=0 follow_ms=-
~~~

`RATESEQ séquence pourcentage ordre:génération` exige le jeton complet en notation canonique, sans zéros ajoutés. La demande est refusée même à 100 % si la séquence est inactive ou si le jeton a changé. Un taux identique avec un jeton valide laisse la génération intacte. Une vitesse différente ajoute deux à la génération et une bascule de pause ajoute un. Ainsi, une génération impaire indique toujours la pause. `HOLDVIEW` et `DESKVIEW` gardent leur format et leurs décomptes en millisecondes locales.

Après `ERR RATESEQ`, perte d’accusé, changement de spectacle ou de connexion, relire la séquence avant tout nouveau geste. Un jeton n’identifie pas un processus entre deux démarrages. Ne jamais réexpédier automatiquement une commande avec un jeton plus récent.

## Ce qui suit la vitesse

- Les délais, fondus, temps d’attribut ou de partie, couches relatives, `PHASER`, cycles `FREE` et attentes `FOLLOW` de cette lecture utilisent la même horloge. Les temps globaux `TC` et `SYNC1` à `SYNC16` gardent leur allure. Pour ces effets synchronisés, le fondu progresse au taux local vers une cible calculée à l’heure globale.
- La pause gèle l’horloge locale. Un nouveau taux en pause vaut pour la reprise. Les sources externes, le programmeur, la contrepartie d’une fusion, les faders et les masters continuent d’agir.
- Tout nouveau départ réussi de cette séquence conserve son taux et lève la pause. Cela vaut aussi pour un autre GO sur la même cue, `NEXT`, `BACK`, un exécuteur, une télécommande ou un repère de timecode. Le fondu prélève la valeur sortante à sa position exacte. Le départ reçoit un nouvel ordre et une génération nulle. Un départ manuel ou un repère part à zéro. Un départ refusé conserve la lecture en place.
- `STOP` oublie la vitesse dès l’arrêt, même pendant une libération progressive calculée en temps réel. Le prochain départ à froid se fait à 100 %. Une suppression de lecture par le transport a le même effet.
- Le réglage est éphémère. Une modification ou une annulation compatible conserve l’horloge active. Une restauration depuis le seul fichier ne rejoue aucune vitesse. `RATESEQ` et `RATEVIEW` sont exclus du journal, des macros, des lots et des opérations d’invités. La [répétition à trois copies](vitesse-repetition.md) dispose de sa propre horloge et de ses propres jetons.

## Échéances et limites

Chaque milliseconde de temps moteur ajoute exactement autant de centièmes de milliseconde que le pourcentage choisi. L’horloge conserve une position sur 128 bits et une seule échéance déjà franchie. Son coût est constant par lecture, indépendamment du nombre de réglages successifs. Seul l’affichage sature à 18 446 744 073 709 551 615,99 ms. Les phases libres restent calculées modulo leur période complète. Une échéance hors de portée du temps moteur ne déclenche aucun départ anticipé.

Le moteur projette un `FOLLOW` sur la première milliseconde qui atteint le seuil local. Il transmet à la cue suivante le reliquat de cette dernière milliseconde, au plus 3,99 ms locales à 400 %. Par exemple, 17 ms à 137 % prennent 13 ms moteur et laissent 0,81 ms jouée dans la cue suivante. La pause prise au franchissement conserve aussi le reliquat. Un raccourcissement de l’attente pendant la pause peut rendre la cue suivante immédiatement éligible à la reprise.

Une passe du moteur lance au plus un `FOLLOW` par séquence. Elle ne rattrape pas en rafale les départs pendant un retard de rendu. Le reliquat corrige l’arrondi des millisecondes, sans compenser le retard entre une échéance et sa prise en compte. Les échéances concurrentes sont ordonnées par milliseconde moteur puis par numéro de séquence. Un repère de timecode traité dans la même passe prime sur le `FOLLOW` de la même séquence.

## Repères et essais

Le manuel grandMA3 décrit le facteur de vitesse d’une séquence et son affectation possible à un master. [Réglages de séquence, version 2.5](https://help.malighting.com/grandMA3/2.5/HTML/cue_sequence_settings.html) Le réglage peut accélérer ou ralentir les délais et fondus et, selon l’option choisie, la vitesse des effets. [FaderRate, version 2.5](https://help.malighting.com/grandMA3/2.5/HTML/keyword_faderrate.html) Lanterne définit les règles locales ci-dessus et ne propose ici ni master de vitesse partagé ni mémorisation du taux dans le spectacle.

~~~sh
cargo test --offline --locked -j2 --test sequence_rate --test sequence_hold --test long_play
cargo test --offline --locked -j2 --lib engine::hold
~~~

Les essais utilisent une horloge simulée et des canaux DMX 16 bits en mémoire. Ils vérifient notamment 9 001 instants avec variations et pauses, 240 enchaînements à sept vitesses, les collisions de départs, les courbes, les très grandes valeurs et les refus de la réplique. La mesure facultative suivante rend trois séquences de 256 gradateurs, sans périphérique, huit séries de 256 images. La première commande utilise 100 % sur les trois pistes, la seconde 1 %, 137 % et 400 %. Les durées mesurent seulement le calcul des images en mémoire sur la machine utilisée.

~~~sh
cargo test --offline --locked --release -j2 --test sequence_rate -- --ignored --exact render_rate_sample --nocapture
TEST_RATE=1 cargo test --offline --locked --release -j2 --test sequence_rate -- --ignored --exact render_rate_sample --nocapture
~~~
