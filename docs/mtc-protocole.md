# Sortie MTC depuis la conduite

Le [panneau](mtc-ui.md) et le terminal utilisent le même [générateur](mtc-sortie.md). La sortie est désarmée au démarrage. Le port choisi doit déjà être ouvert pour la durée de la session. Un affichage de l’état n’ouvre aucun port, ne parcourt pas les appareils et ne transmet rien à un périphérique.

## Vérifier les données avant d'envoyer

Lire `MIDI STATUS n` et `MTCOUT STATUS n` avec un numéro de requête positif. Les numéros, révisions et générations sont des entiers décimaux non signés sur 64 bits. Conserver l’identifiant hexadécimal exact de la sortie ouverte, son numéro logique et sa génération. Relire les deux états à la confirmation. Les commandes acceptent les fréquences `24`, `25`, `29.97` avec saut de numéros et `30`.

```text
MTCOUT STATUS n
MTCOUT STATUS n GRID
MTCOUT DIAG n
MTCOUT DIAG n DRIVER
MTCOUT START n port bail cle cadence generation transport
MTCOUT LOCATE n port bail cle cadence generation transport position_ms
MTCOUT RESUME n generation transport
MTCOUT OFF n generation
MTCOUT OFF
```

- `STATUS n GRID` ajoute en fin de réponse deux durées en nanosecondes. `grid_age_ns` part du début de la milliseconde du rendu utilisée pour la position. `probe_ns` part de la demande interne de cette lecture. Les deux s'arrêtent au même instant. Le [lecteur de laboratoire](mtc-alsa.md#encadrer-la-lecture-de-la-position-à-la-nanoseconde) les utilise uniquement en lecture nominale. Aucune de ces durées ne mesure la transmission physique. Sans `GRID`, le format reste inchangé.
- `transport` change après une commande de position, vitesse ou lecture. Une recherche à la même position invalide aussi la confirmation précédente. Une lecture qui avance naturellement garde sa révision.
- `START` exige une frise interne en lecture à vitesse nominale, une sortie libre et la génération MTC de l’état arrêté. La position provient d’une nouvelle lecture dans le moteur. L’heure affichée sur le poste peut donc avoir avancé depuis la confirmation.
- `LOCATE` exige la position exacte de la frise arrêtée ou en pause. Il émet un seul message complet et laisse la sortie désarmée. Relire l’état avant toute autre demande, même après un échec du pilote.
- `RESUME` reste réservé à une émission perdue sur la même sortie. Le moteur ouvre un nouveau segment à la position courante. Il abandonne les quarts précédents. Un changement de port exige un nouvel armement explicite.
- `OFF` avec génération protège une émission plus récente. La forme sans argument coupe la sortie MTC courante avant la prochaine consultation du moteur et répond avec le numéro zéro. Dans les deux cas la frise et le port restent disponibles.

### Arrêt et démarrage à froid

- Pour `OFF`, le numéro de demande et la génération éventuelle sont contrôlés avant toute modification. Le moteur retire le droit d'émettre sous le verrou qui protège cette génération, puis réveille le fil. Le compte rendu demande ensuite la position de la frise. Un défaut de réponse du rendu ne réarme aucune sortie. Une écriture déjà passée au pilote peut encore se terminer. Une ancienne réponse ne coupe jamais un nouveau segment.
- Au premier `START`, le moteur vérifie la demande, prépare le fil de l'horloge sans réserver le port, puis relit la position. L’horloge part de cette seconde mesure. Les 250 ms disponibles se comptent depuis le premier relevé. Un changement de transport, un recul de la date ou un relevé tardif invalide la préparation. Une fois le fil disponible, les démarrages suivants utilisent le chemin ordinaire.
- Le [banc en mémoire](mtc-banc.md) contrôle séparément le premier départ, la remise au pilote et les retards pendant la lecture. La durée des essais de lecture ne mesure pas celle de l’ouverture physique d’un port.

## Lire le résultat

```text
OK MTCOUT STATUS #12 state=OFF generation=0 port=- lease=- rate=- source=STILL transport=0 position_ms=0 quarters=0 losses=0 max_late_us=0 drift_us=- fault=-
```

Les acquittements de commande portent le verbe demandé et le même jeu de champs. La consultation facultative `DIAG` a son propre format. `OFF`, `RUNNING` et `LOST` décrivent l’émission. `STILL`, `PLAY` et `BLOCKED` décrivent la frise. `quarters` compte les admissions locales. `drift_us` indique l’écart entre la position du moteur et celle attendue sur la grille temporelle. Un compteur de quarts qui augmente ne permet pas de déduire l’état d’un logiciel vidéo distant. Un refus associé à une demande valide commence par `ERR MTCOUT verbe #n`.

La boucle de rendu propose une mesure horodatée sans attendre le fil MIDI. Le fil MIDI génère les échéances précises, y compris entre deux rendus. Il distingue la milliseconde de la mesure et l’instant d’admission en microsecondes. Le garde-fou de 250 ms est armé dès la première mesure. Un abandon de la source, une position incompatible, un retard ou un refus du pilote interrompent l’émission. La perte maintient le port réservé pour l’opérateur jusqu’à reprise ou arrêt. Aucun rattrapage en rafale.

Un changement de vitesse ou de maître est refusé tant que la sortie est réservée. Pause, lecture, recherche, arrêt de frise, arrêt général, retrait du port, détachement du poste ou chargement à froid coupent l’émission. Aucun envoi MTC ne figure dans le journal du spectacle et une réouverture ne réarme rien.

## Situer une interruption

Demander `MTCOUT DIAG n` pendant la lecture ou en état `LOST`, **avant la reprise ou l’arrêt**. La lecture ne transmet aucun quart, ne réarme pas le port et ne remet pas les compteurs à zéro. Comme `STATUS`, elle peut constater la perte d’un bail ou une source devenue incompatible. Le numéro de requête est un entier positif. La réponse conserve une seule ligne.

```text
OK MTCOUT DIAG #71 state=LOST generation=1 port=7 lease=1 rate=25 transport=2 limit_us=5000 admitted=467 near=0 part=3 age_us=5733 peak_us=5733 handoff_us=10 stage=CHECK fault=LATE
```

Dans cet exemple simulé, le générateur a admis 58 groupes complets et les parties 0, 1 et 2 du suivant. La partie 3 est arrivée au contrôle 733 µs au-delà de la limite. Elle n’a pas été proposée au port. La simulation reprend le nombre d’admissions et le retard final du [banc de trente minutes](mtc-banc.md). Les temps intermédiaires et les 10 µs de remise sont des valeurs synthétiques.

La [lecture étendue du pilote](mtc-diagnostic-pilote.md) s’obtient en ajoutant `DRIVER` après le numéro. Elle conserve la ligne précédente et ajoute toujours trois champs. Le suffixe `driver=- driver_part=- driver_age_us=-` signifie qu’aucun constat exploitable du pilote n’est disponible. Le format historique reste inchangé.

Le moteur peut publier le premier refus du fil de sortie si le segment a admis un quart et se retrouve en état `LOST` à l’étape `LEASE` avec le défaut `OUTPUT`. Par exemple, `driver=EXPIRED driver_part=2 driver_age_us=5210` indique que la partie 2 était déjà hors délai à la vérification du pilote. Des parties suivantes peuvent avoir été admises entre-temps. Le compteur `admitted` ne permet donc pas à lui seul de déduire la partie refusée. L’âge est celui du contrôle avant appel. Il reste à `-` si le contrôle précède l’échéance. Le témoin appartient au segment de départ et ne garde ni la sortie ni le droit d’écrire. Une reprise ne réutilise jamais un ancien constat.

Les champs `state`, `generation`, `port`, `lease`, `rate` et `transport` ont le sens de `STATUS`. Le pupitre doit les comparer avant de rapprocher deux réponses. Une interrogation peut précéder un changement d’état ou une reprise. Écarter les réponses incompatibles. Les anciennes versions peuvent refuser `DIAG` sans rendre `STATUS` indisponible.

| Champ | Interprétation pour le segment courant |
|---|---|
| `limit_us` | Premier retard interdit, respectivement 5 209, 5 000, 4 171 et 4 167 µs à 24, 25, 29,97 et 30 images/s. Zéro si la cadence est inconnue. |
| `admitted` | Nombre de quarts admis localement. Une écriture ultérieure peut encore échouer. |
| `near` | Parmi les admissions, nombre de contrôles ayant déjà consommé au moins la moitié du délai autorisé. La moitié est arrondie à la microseconde supérieure. Ce compteur ne change aucun seuil. |
| `part`, `age_us` | Partie 0 à 7 et retard sur l’échéance absolue au dernier contrôle, y compris lors d’un refus. Tous deux valent `-` avant le premier contrôle de quart. |
| `peak_us` | Plus grand retard au contrôle, refus compris. Les réveils anticipés et l’expiration de la référence seule ne comptent pas. |
| `handoff_us` | Durée maximale observée entre l’heure du contrôle et le retour de la tentative de remise à la file. Inclut le calcul et les interruptions éventuelles du fil. Ne mesure ni l’écriture matérielle ni la réception vidéo. |

Ces mesures repartent de zéro sur un nouvel armement, une reprise, un arrêt ou un repérage. `STATUS` conserve, comme auparavant, ses totaux d’admission, pertes et retard maximal lors de `RESUME`. Une ancienne génération refusée ne réinitialise rien. Le dernier contrôle reste visible en cas de perte. L’absence de retard connu ne prouve pas la bonne réception vidéo.

| `stage` | `fault` | Point de constat |
|---|---|---|
| `-` | `-` | Aucun défaut constaté. |
| `CHECK` | `LATE` | Le quart était déjà périmé au contrôle par le générateur. |
| `SUBMIT` | `OUTPUT` | La remise immédiate du quart a été refusée, par exemple si le délai a expiré entre le contrôle et l’admission. |
| `LEASE` | `OUTPUT` | La sortie a été constatée indisponible hors de cette tentative, notamment après une admission. |
| `LOCATE` | `OUTPUT` | La remise du repérage à l’arrêt n’a pas été confirmée. Ne pas répéter automatiquement. |
| `SOURCE` | `REFERENCE` ou `JUMP` | Référence absente, incompatible ou incohérente. Le contrôle de fraîcheur précède celui de l’âge du quart. |
| `CLOCK` | `REGRESSION` ou `OVERFLOW` | Régression ou limite du calcul temporel. |

Le point de constat ne désigne pas la cause système. Par exemple, `CHECK` n’isole pas une attente du minuteur d’une suspension du fil. Après un défaut, corriger la cause et demander explicitement une reprise ou arrêter le transport. Un envoi déjà engagé dans un pilote peut se terminer.

## Coût de la surveillance

Le rendu tente de consulter le transport sans attendre. Si le verrou est libre, il vérifie immédiatement la référence et révoque le bail à la première anomalie. Le minuteur ou l’éditeur libère ensuite ce bail. L’état de perte ou d’arrêt est capturé après révocation. Pour une commande de démarrage, le minuteur reçoit sa notification avant que l’éditeur ne construise le texte de la réponse. L’éditeur formate également les réponses de lecture sur une copie de taille fixe, une fois le verrou relâché.

Si le verrou est pris, un canal préalloué peut conserver douze relevés de lecture. À 40 Hz, le délai de surveillance de 250 ms couvre dix intervalles. Les deux places supplémentaires absorbent des variations de cadence. Chaque relevé garde sa génération, sa position et l’heure de la mesure. Les contrôles suivants en traitent au plus douze à la fois, dans l’ordre, avant d’utiliser une mesure plus récente. Une mesure qui révèle un saut de position coupe le bail dès son contrôle, même si la suivante est cohérente. Si la source est arrêtée, incompatible ou si le canal est plein, le rendu révoque immédiatement le bail de cette génération sans attendre le minuteur. Un ancien relevé ou un ancien avis de perte ne peut affecter une reprise. Les contrôles d’absence à 250 ms et de cohérence à 1 ms restent inchangés.

Ce canal ne reçoit aucun octet MIDI. Un quart déjà engagé dans le pilote peut s’achever. Aucun quart n’est mis en réserve pour rattraper une interruption. Le diagnostic ajoute des compteurs de taille fixe et une lecture de temps monotone après chaque tentative de remise. La vérification des relevés n’ajoute ni réveil ni attente active. Le minuteur consulte un compteur avant de lire le canal. Les échéances absolues, la cadence de rendu et les limites des pilotes restent identiques. Une suspension au-delà du délai entraîne encore une perte. Ces protections ne qualifient pas une demi-heure de lecture sans coupure.

## Réveil du premier quart

Au `START` et après une reprise explicite `RESUME`, la première partie 0 reste fixée à la première image de rang pair à partir de la position de référence. L’attente peut approcher 84 ms à 24 images/s. Si la position est déjà alignée, le premier quart est immédiatement dû. Le fil MIDI vérifie à chaque réveil l’heure monotone, le bail et la validité de la référence.

Pour limiter l’effet d’un réveil tardif après une longue attente, le fil demande un réveil intermédiaire 12 ms avant l’échéance lorsqu’il reste au moins 16 ms. En dessous de 16 ms, il attend un tiers de la durée restante jusqu’à ce qu’il reste au plus 4 ms, puis il vise l’échéance elle-même. Cela représente au maximum cinq attentes bloquantes avant la première partie, hors interruptions du système et notifications de commande. Une fois le premier quart admis, le fil vise directement les échéances habituelles.

Par exemple, à 25 images/s et à la position 1 ms, la première image de rang pair est à 80 ms. Un réveil demandé à 67 ms après le relevé et retardé de 8,332 ms laisse encore 3,668 ms avant l’échéance de 79 ms. Un retard réel de 5 ms ou plus **sur l’échéance** fait toujours passer la sortie en `LOST`. La protection ne garantit aucun délai d’ordonnancement et ne déplace jamais la position. Aucune donnée périmée n’est envoyée et aucune nouvelle tentative n’est engagée sans ordre de reprise.

## Essais sans matériel

Le [banc de correspondance](mtc-interoperabilite.md) compare les échéances, les étiquettes et la position reconstituée sur trente minutes simulées à chaque cadence. Il inclut des pertes et des redémarrages.

```sh
cargo test --locked --offline --bin lanterne mtc
cargo test --locked --offline --test mtc_driver --test mtc_out
cargo build --release --locked --offline
mkdir -p .tmp
python3 -B tests/mtc_protocol.py
python3 -B tests/mtc_send_ui.py
```

Pour isoler les vérifications de diagnostic et de révocation, sans lancer le minuteur réel ni solliciter de périphérique, utiliser aussi la commande suivante.

```sh
cargo test --locked --offline -j2 --bin lanterne -- \
  midi_hub::mtc::checks::diagnostic_ midi_hub::mtc::checks::collision_ \
  a_bad_reference_revokes --test-threads=1
```

L’essai de concurrence force une collision avec le verrou à chaque relevé de 40 Hz. Auparavant, les mesures disparaissaient. La série à 24 images/s perdait sa référence à 250 000 µs malgré une lecture continue. Une pause entre deux bons relevés pouvait aussi passer inaperçue. Le scénario corrigé injecte quatre retards successifs en boucle, de zéro à une microseconde avant le refus. Sur 960, 1 000, 1 200 et 1 200 quarts simulés aux cadences respectives de 24, 25, 29,97 et 30 images/s, le décodeur retrouve les 545 positions attendues. La remise est simulée sur un bail mémoire. Un autre essai vérifie l’arrêt depuis un deuxième fil pendant une admission.

Ce résultat reproduit un conflit d’accès à la frise. Il ne mesure pas sa fréquence sur un poste réel. Le retard de 5 733 µs du [banc précédent](mtc-banc.md) dépasse toujours la limite de 5 000 µs à 25 images/s. Sa reproduction s’arrête après 467 quarts admis avec `CHECK` et `LATE`.

Ces tests vérifient les quatre cadences, les contrôles juste avant et à la limite, les refus immédiats et différés, l’expiration de référence, la reprise volontaire et la conservation de la réponse pendant que les échéances avancent. Les autres essais portent sur un générateur à temps simulé, des doubles de pilotes, le terminal et une fenêtre masquée. L’acquisition et la latence réelle de MadMapper 5.6.6 restent à vérifier avant toute utilisation en spectacle.
