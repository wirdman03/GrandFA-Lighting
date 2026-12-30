# Sortie MTC après interruption

La sortie reprend au quart 0 de la première image paire disponible à la position
confirmée. Un réveil programmé avant `OFF` peut encore survenir. Le transport
consulte alors l’échéance du segment courant. Il ne complète jamais une série
interrompue et ne rattrape aucun quart en retard au-delà de la limite.

## Matrice à horloge simulée

À 131 ms, les 16 couples de cadences, reprises à cadence identique comprises,
croisent les deux colonnes suivantes. Les temps sont absolus en microsecondes
depuis le début de la lecture à la position zéro.

| Images/s | Réveil restant de la cadence précédente | Premier quart du nouveau segment |
| --- | ---: | ---: |
| 24 | 135 417 | 166 667 |
| 25 | 140 000 | 160 000 |
| 29,97 drop-frame | 133 467 | 133 467 |
| 30 | 133 334 | 133 334 |

- À chaque changement, le test intercale le réveil restant parmi les nouveaux
  réveils, même en cas de coïncidence. Il vérifie deux séries de huit quarts,
  leur génération, les échéances absolues et les deux octets de chaque message.
  Un ancien ticket révoqué et un signalement d’erreur périmé restent sans effet.
- Pour 25 vers 30, si le premier réveil arrive seulement à 140 000 µs, le retard
  atteint 6 666 µs pour une limite exclusive de 4 167 µs. La sortie passe en
  perte sans émettre. Une reprise explicite à 141 ms attend 200 000 µs pour
  l’image 6. Le même essai vers 29,97 attend 200 200 µs. La perte reste comptée.
- Les 16 couples sont aussi vérifiés après un saut à 60,060 s. Le saut révoque
  le ticket. Après arrêt, une écriture encore engagée bloque le réarmement.
  Sa fin ne redémarre rien. Le repérage explicite émet une seule trame SysEx
  de dix octets et laisse la sortie désarmée. En drop-frame, la position
  correspond à `00:01:00:02`. Après démarrage explicite, deux séries complètes
  décrivent les images 2 et 4 de cette minute dans les quatre cadences.

## Reproduction et portée

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=1
cargo test --offline --locked -j1 --bin lanterne midi_hub::mtc::checks::transitions
```

Les trois tests couvrent 34 scénarios, soit 544 quarts après réarmement et
16 repérages. Les quarts sont capturés au moment où le transport les propose à
la sortie. Les SysEx sont relus sur le port mémoire. Le test simule le retour
d’une écriture engagée. Il ne mesure ni le réveil système ni le délai d’un
pilote et ne peut pas confirmer la réception sur un appareil externe.
Voir aussi [le banc MTC](mtc-banc.md) et [le retrait de la sortie](mtc-retrait.md).
