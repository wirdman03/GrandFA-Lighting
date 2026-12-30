# Vérifier une sortie MTC avec un lecteur ALSA indépendant

Le compteur `quarters` du [transport](mtc-protocole.md) indique les quarts admis par Lanterne. Pour vérifier leur arrivée, le banc rapproche quatre observations dans un invité Linux jetable.

- `MTCOUT STATUS` et `MTCOUT DIAG` identifient le segment, la référence, les admissions, l’âge maximal et le dernier défaut.
- `MIDI STATUS` compte les messages remis localement, leurs octets, les abandons et les erreurs de cette ouverture.
- Les deux terminaux indiquent dans `/proc/asound` les octets émis et reçus par le noyau. Ils restent présents lors de la réouverture de la sortie.
- Un processus distinct lit le terminal opposé par libasound. Il conserve les octets et date chaque retour de lecture avec l’horloge monotone de l’invité. Il reste ouvert pendant les coupures.

Le [montage ALSA](midi-retrait-alsa.md) emploie exclusivement le contrôleur virtuel Linux de l’invité, sans connexion USB ni carte réseau. Les deux terminaux sont dédiés au timecode d’une vidéo fictive. Aucun son, lecteur vidéo ou périphérique physique n’intervient. Le banc ne demande aucune politique de temps réel.

## Parcours d’une cadence

1. Ouvrir la sortie 7 et lancer la frise à 59 571 ms. Confirmer un premier segment, traverser le changement de minute et relever son diagnostic avant `MTCOUT OFF`. Une écriture peut déjà être engagée au moment du [retrait](mtc-retrait.md).
2. Fermer la sortie et la rouvrir avec la même clé en génération 2. Vérifier le refus des anciens ordres. La frise s’immobilise à 60 060 ms. Une demande portant une autre position doit être refusée.
3. Confirmer un unique repérage complet de dix octets. Refuser sa répétition avec l’ancienne génération. À 29,97 images/s, le repérage indique exactement `00:01:00:02` et vaut `F0 7F 7F 01 01 40 01 00 02 F7`. Le repérage laisse la sortie MTC désarmée.
4. Relancer la frise, autoriser explicitement le segment 3, refuser un ancien arrêt et vérifier la partie 0 de la première image paire disponible. Un saut à 1 500 ms retire la sortie MTC. Une confirmation de départ antérieure au saut échoue. Le lecteur reste actif jusqu’après fermeture de la sortie.

À chaque étape de retrait ou de repérage, l’essai attend au moins 125 ms avant de rapprocher les compteurs et les données du lecteur. Cette observation bornée ne garantit pas le silence ultérieur d’une autre interface. Une perte conserve son diagnostic et son verdict même si le segment suivant réussit. Aucun essai ne reprend automatiquement le segment perdu.

Les contrôles de grille et du diagnostic ne nécessitent aucun périphérique. Exécuter `python3 -B tests/alsa_mtc_checks.py` depuis la racine pour les lancer seuls.

## Relire les mesures

Chaque segment dure environ 1,08 s. La cible `target_1s` compte toutes les échéances strictement antérieures à une seconde depuis la position du START. Le temps restant couvre intégralement la dernière limite. `missing_1s` compte les quarts manquants de cette cible, `tail_1s` les quarts réellement lus au-delà. Tous les quarts supplémentaires sont contrôlés. `bounds` indique le nombre dont la limite était certainement passée avant la demande de coupure, puis le maximum qui pouvait être dû à son acquittement.

Les dates des messages n’interviennent pas dans le calcul de l’origine. Pour un relevé de position entière `p` en millisecondes demandé à `a` et reçu à `b`, l’origine de la frise appartient à l’intervalle ouvert à gauche `(a − (p + 1) ms, b − p ms]`. La relecture intersecte ces intervalles sur la même lecture interne à vitesse nominale. Les dates sont en nanosecondes. `epoch_range_ns` donne l’incertitude restante. Le calcul indépendant des échéances utilise des tiers de microseconde, puis arrondit chaque échéance absolue à la microseconde supérieure. Le compteur de contrôle est limité aux deux premières minutes.

| Cadence | Première valeur interdite |
|---|---:|
| 24 | 5 209 µs |
| 25 | 5 000 µs |
| 29,97 avec saut de numéros | 4 171 µs |
| 30 | 4 167 µs |

Pour chaque quart, le lecteur retient la date de lecture de son dernier octet. Plusieurs messages lus ensemble gardent la même date. `--quarters` affiche les lignes `Q génération rang date_ns retard_min_ns retard_max_ns résultat`, rang à partir de zéro. Les dates de collecte ultérieure sur la console ne remplacent jamais celles du lecteur.

- `source_ok` exige une lecture continue, sans perte, rejet, erreur ni admission manquante. Les remises doivent correspondre aux admissions. Le premier segment doit traverser le changement de minute.
- `reader_ok` exige une lecture par quart admis, dans l’ordre et au bon contenu. L’intervalle entier du retard doit rester entre zéro inclus et la première valeur interdite exclue. Les résultats `EARLY`, `LATE` et `UNCERTAIN` échouent tous. Les lectures trop incertaines ne sont pas imputées au pilote.
- `after_ack` compte les lectures postérieures à la réponse d’arrêt ou de saut. Une lecture tardive seule n’établit pas l’instant de l’écriture. `pending_seen` signale un témoin de retrait observé dans une réponse.
- `kernel_tx_rx_total` compte les octets cumulés sur les deux ouvertures, avec le repérage. `driver_quarters` exclut ce message complet. `diag` conserve le dernier relevé avant coupure, qui peut précéder la dernière admission.

Une perte `LEASE / OUTPUT` après admission peut notamment provenir du contrôle d’âge sur le travailleur ou d’un retour temporaire de l’écriture non bloquante. Ces compteurs ne permettent pas de conclure à une cause unique. Les horaires du lecteur comprennent aussi le chemin USB virtuel et le réveil du processus de mesure.

## Reproduire hors ligne

Préparer le noyau standard, les paquets vérifiés et le lanceur ARM64 isolé du [banc ALSA](midi-retrait-alsa.md#reproduire-hors-ligne). L’extraction du noyau est commune aux deux bancs. Depuis la racine du projet, choisir une seule cadence parmi `24`, `25`, `29.97` et `30`, dans un dossier d’essai neuf.

```sh
B=tests/alsa_mtc
python3 -B "$B/test_grid.py"
RATE=29.97
python3 -B "$B/bench.py" "$RATE" "$MOTEUR" "$SHA" "$ESSAIS/$RATE.gz" --kernel "$NOYAU" --debs "$PAQUETS"
```

Vérifier la mémoire et le stockage disponibles avant chaque démarrage. Utiliser au maximum un invité à la fois avec deux processeurs virtuels et 1 536 Mio, sans disque, partage, réseau externe, périphérique USB ni interface audio de l’hôte. Démarrer `$NOYAU/vmlinuz-6.12.117+deb13-arm64` avec l’initramfs créé et `console=hvc0 loglevel=4 panic=1 quiet rdinit=/init`. Conserver toute la console dans `$ESSAIS/$RATE.log` et attendre l’arrêt. Ne jamais exécuter les programmes de l’invité sur l’hôte.

```sh
python3 -B "$B/measure.py" "$RATE" "$SHA" "$ESSAIS/$RATE.log" --quarters
python3 -B "$B/refusals.py" "$RATE" "$SHA" "$ESSAIS/$RATE.log"
```

`measure.py` renvoie 0 pour deux segments conformes, 1 pour un échec mesuré et 2 pour une preuve invalide ou incomplète. Le contrôle hors ligne `refusals.py` exige une capture assez longue pour modifier ses observations. Il refuse 32 altérations et vérifie trois cas de retard ou d’incertitude à octets constants. Il conserve le code 1 d’une mesure négative. Garder chaque échec avec son empreinte et les conditions de charge.

Cette fenêtre courte complète le [banc en mémoire](mtc-banc.md) et les [changements de cadence simulés](mtc-transitions.md). Elle ne qualifie ni l’endurance, ni la synchronisation visuelle de MadMapper, ni un système physique.

## Relever le défaut du pilote

Avec un moteur qui accepte [le diagnostic du pilote](mtc-diagnostic-pilote.md), ajouter `--driver` à la construction et aux deux relectures. L’option demande `MTCOUT DIAG 14 DRIVER` et `MTCOUT DIAG 37 DRIVER` aux mêmes instants du scénario. L’image contient la variante correspondante du script invité. Son empreinte est contrôlée à la relecture. Ne pas utiliser l’option pour les anciennes captures. Le lecteur refuse une réponse incomplète, un moteur incompatible ou un mélange des deux modes.

```sh
python3 -B "$B/test_driver.py"
python3 -B "$B/bench.py" "$RATE" "$MOTEUR" "$SHA" "$ESSAIS/$RATE.gz" --kernel "$NOYAU" --debs "$PAQUETS" --driver
# Après arrêt de l’invité isolé et capture de sa console
python3 -B "$B/measure.py" "$RATE" "$SHA" "$ESSAIS/$RATE.log" --driver --quarters
python3 -B "$B/refusals.py" "$RATE" "$SHA" "$ESSAIS/$RATE.log" --driver
```

Dans `diag`, trois tirets sur le fil donnent trois valeurs `null` en JSON. La cause reste inconnue. Les cinq constats possibles ne sont admis que sur une sortie perdue à l’étape `LEASE` avec le défaut `OUTPUT` et au moins un quart admis. Une lecture tardive du client ne suffit pas pour conclure à une expiration chez le pilote.

Le banc ne transporte qu’une suite ordonnée de quarts. Il soustrait le repérage du second segment et vérifie sur les deux terminaux les octets de toute la suite reçue. Le premier quart non remis porte l’indice `driver_index`, à partir de zéro. Sa partie `driver_part` vaut cet indice modulo huit. `later_admissions` compte les quarts admis après lui avant la coupure. La partie `part` et l’âge `age_us` restent ceux du dernier contrôle du générateur. Deux parties de même numéro peuvent appartenir à des cycles différents.

Un refus `IO` exige aussi un état de port `FAULT` avec motif et la fermeture du descripteur de sortie. Si l’écriture a été partielle ou que les compteurs ne concordent pas, la preuve complète manque. Le mode détaillé conserve les seuils, les deux segments et les verdicts du banc. Il porte le contrôle des altérations de 32 à 40 cas, en plus des trois contrôles temporels.

## Encadrer la lecture de la position à la nanoseconde

L'option `--grid` ajoute la variante `MTCOUT STATUS n GRID` aux neuf lectures pendant chaque segment actif. Les lectures à l’arrêt gardent le format historique. Le code du moteur ne sort aucun horodatage absolu et ne change ni la fréquence ni le délai admissible. Fournir les mêmes options aux trois scripts. Les vérifications rejettent une image ou un journal d'un autre mode. Les anciens relevés restent lisibles avec leurs options d'origine.

```sh
python3 -B tests/alsa_mtc_checks.py
python3 -B "$B/bench.py" "$RATE" "$MOTEUR" "$SHA" "$ESSAIS/$RATE.gz" --kernel "$NOYAU" --debs "$PAQUETS" --driver --grid
# Exécuter l’image dans l’invité isolé décrit plus haut, puis relire sa console.
python3 -B "$B/measure.py" "$RATE" "$SHA" "$ESSAIS/$RATE.log" --quarters --driver --grid
python3 -B "$B/refusals.py" "$RATE" "$SHA" "$ESSAIS/$RATE.log" --driver --grid
```

La frise doit avancer à vitesse nominale sans repositionnement entre deux échantillons d’un segment. Dans l'invité, le contrôleur appelle à l’instant A et lit la réponse à B. L'âge G de la graduation entière et la durée S de la sonde finissent au même instant, situé entre A + S et B. Pour la position P en millisecondes, la date de position zéro est donc comprise entre `A + S − G − 1 000 000 × P` et `B − G − 1 000 000 × P`. Les temps sont exprimés en ns. Aucune hypothèse de symétrie de l'aller-retour. Aucune heure de réception MIDI ne sert à aligner l’origine.

Le lecteur recoupe ces bornes avec celles des positions entières. Il refuse une durée interne supérieure à B − A, un âge qui atteint S + 1 ms, une intersection vide ou une réponse incomplète. Il conserve la largeur grossière `coarse_range_ns` et le nombre `coarse_uncertain` calculés sur les mêmes octets. Il vérifie chaque quart avant et après resserrement. Un retard ou une avance déjà démontrés doivent conserver leur verdict. Seuls les cas indéterminés peuvent changer. La résolution de la représentation ne donne aucune garantie sur la précision physique.
