# Correspondance MTC entre deux postes simulés

Le banc MTC vérifie les quatre cadences pendant au moins trente minutes simulées chacune. Sur **98 078 groupes complets**, les deux récepteurs Lanterne ont retrouvé la position attendue à la huitième partie, y compris au passage de minuit. L’écart cumulé des échéances reste inférieur à une microseconde. Le banc ne mesure ni le pilote MIDI, ni le lecteur vidéo, ni le projecteur.

```sh
cargo test --offline --locked --test mtc_interop -- --nocapture --test-threads=1
```

Tous les instants sont fournis par le test. Aucun port, processus vidéo ou fichier de spectacle n’est nécessaire. Le [générateur](../src/mtc_out.rs) remet chaque message à deux instances du [parseur MIDI](../src/midi_stream.rs), octet par octet. Chaque parseur alimente son propre [décodeur de position](../src/time_inputs.rs). Un récepteur voit les octets à l’échéance locale et l’autre avec un retard fixe de 12 ms choisi pour l’expérience.

## Horloge de référence

Le compteur de contrôle avance d’une image à la fois, avec retenues sur les secondes, minutes et heures. Il saute les numéros 00 et 01 lorsqu’il entre dans une minute non multiple de dix à 29,97 images/s. Il n’utilise aucune fonction de conversion de la sortie ou de l’entrée. Son unité, le tiers de microseconde, représente exactement les quatre périodes de quart d’image. Les calculs utilisent des entiers.

La demande part environ 17 ms après `23:44:58:00`. Le générateur est armé 963 µs après l’instant du relevé. Le premier groupe commence sur la prochaine image absolue de rang pair. Une frise simulée fournit ensuite des relevés à 40 Hz. Leur position arrondie à la milliseconde inférieure produit délibérément un écart fixe de −531 µs. Cet écart, analogue au champ `drift_us` du [protocole](mtc-protocole.md), reste distinct de la dérive des échéances MIDI.

| Cadence | Groupes | Quarts | Intervalle observé entre deux quarts, en µs | Dérive entre premier et dernier quart |
| --- | ---: | ---: | ---: | ---: |
| 24 | 21 601 | 172 808 | 10 416 à 10 417 | −⅔ µs |
| 25 | 22 501 | 180 008 | 10 000 | 0 µs |
| 30 000 / 1 001 avec saut de numéros | 26 975 | 215 800 | 8 341 à 8 342 | 0 µs |
| 30 | 27 001 | 216 008 | 8 333 à 8 334 | −⅓ µs |

Le test vérifie chaque échéance et chaque intervalle, y compris la transition 7 → 0 entre deux groupes. Chaque échéance tombe à l’instant rationnel prévu ou jusqu’à ⅔ µs après cet instant. La dérive du tableau correspond à la différence entre la durée observée et la durée rationnelle entre les mêmes quarts. Son signe dépend des arrondis aux deux extrémités. Aucun écart ne se cumule de quart en quart.

Entre le premier et le dernier début de groupe, il s’écoule exactement 1 800 s aux cadences entières et 1 800,064934 s à la cadence fractionnaire. Chaque essai croise trente changements de minute et un changement de jour. Le décompte fractionnaire omet 54 numéros en 27 changements de minute. La boucle de ses étiquettes dure 86 399,9136 s. Le banc restitue cette durée au calcul de l’écart au passage de minuit. Le signal MTC seul ne transmet aucun numéro de jour.

## Position au moment de la réception

Les huit messages `F1` d’un groupe portent l’étiquette du début de sa première image. À la réception de la partie 7, **sept quarts** se sont écoulés depuis cet instant nominal. En marche avant, Lanterne ajoute deux images, donc **huit quarts**, puis convertit la position à la milliseconde inférieure. L’écart à cet instant vaut un quart moins la perte de précision en millisecondes, l’arrondi de l’échéance et le délai de transport.

| Cadence | Perte maximale de précision de la position | Écart à réception directe | Écart avec 12 ms de retard |
| --- | ---: | ---: | ---: |
| 24 | ⅔ ms | +9,750 à +10,416 ms | −2,250 à −1,584 ms |
| 25 | 0 ms | +10,000 ms | −2,000 ms |
| 30 000 / 1 001 | 14/15 ms | +7,408 à +8,341 ms | −4,592 à −3,659 ms |
| 30 | ⅔ ms | +7,666 à +8,333 ms | −4,334 à −3,667 ms |

Un signe positif indique une avance sur la position de la frise à l’arrivée de la partie 7. Les deux récepteurs décodent le même numéro malgré leurs délais différents. Ces mesures concernent le seul instant où la position devient disponible. Un lecteur qui conserve la valeur jusqu’au prochain groupe et un lecteur qui extrapole entre deux groupes peuvent afficher des images différentes.

## Coupures, erreurs et reprise

- **Ordre des parties.** Le banc retire chaque quart à tour de rôle et permute chaque paire voisine. Le premier groupe incomplet reste sans résultat. Le premier groupe complet suivant donne la bonne position. La relecture des octets dans l’ordre inverse vérifie aussi le décodeur en marche arrière, sans avance de deux images. Le générateur fonctionne uniquement en marche avant.
- **Doublons.** À 25 images/s, la partie 0 de `00:00:00:24` reçue à 0 puis 45 ms pouvait se combiner aux parties 1 à 7 de `00:00:01:01` reçues de 90 à 150 ms. Cette combinaison renvoyait 1 400 ms, avec 280 ms d’avance sur les 1 120 ms du deuxième groupe s’il avait été complet. Le décodeur mesure maintenant les 50 ms d’expiration depuis la dernière progression. Un doublon à 48 ms laisse valable une partie nouvelle à 49 ms. À 50 ms, l’assemblage précédent expire. Le scénario vérifie aussi un trou de huit messages à chaque indice, dans les deux sens. Après expiration, une nouvelle partie 0 ou 7 peut initier un groupe. Le protocole n’identifie pas les copies anciennes qui réapparaîtraient alors comme un nouveau départ.
- **Interruption de l’émetteur.** Avant chacune des huit parties, le banc simule un refus immédiat, une admission ensuite révoquée, un retard atteignant le demi-quart, une perte explicite de référence, un saut de la frise ou une absence de mesure de 250 ms. L’état `Lost` empêche tout rattrapage. Seule une reprise explicite ouvre une nouvelle génération en partie 0. Un ancien défaut ne coupe pas cette génération. Le récepteur voit seulement les octets effectivement transmis. Il ne reçoit aucune notification de l’état interne du maître.
- **Localisation à l’arrêt.** Les messages complets SysEx désignent l’image qui contient la position demandée, sans avance. Le contrôle couvre les deux côtés des seize changements de minute jusqu’à minuit et la première frontière d’image du nouveau jour. Des octets temps réel intercalés laissent le message intact. Une localisation valide interrompt un assemblage partiel. Les heures, minutes, secondes et images impossibles, dont les numéros omis, sont refusées.

## Ce qui reste à mesurer avec la vidéo

Le [guide de sortie MTC](mtc-sortie.md) précise les références MIDI et SMPTE ainsi que le réglage documenté par MadMapper 5.6.6 pour un film en pause. Ce banc ne présume aucune compensation du lecteur, aucune prise en charge du saut de numéros et aucune réaction particulière à la perte du signal. Il ne faut pas reporter les écarts du tableau comme réglages de correction.

Pour qualifier un couple lecteur et afficheur, comparer sur une vidéo à images numérotées la position demandée, l’image visible après acquisition et le temps de présentation réel. Distinguer la première localisation, la marche continue, le passage de minute en 29,97, minuit et la reprise après coupure. Les compteurs locaux d’admission ne confirment aucune de ces étapes à distance.
