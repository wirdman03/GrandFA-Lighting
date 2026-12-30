# Compensation des positions externes

Lanterne peut avancer ou retarder la position qui pilote les cues, les courbes `TC LEVEL` et les motifs `CYCLE … TC`. Chaque famille de sources possède son propre réglage sur le poste. La valeur initiale est 0 ms.

| Source | Utilisation |
|---|---|
| MTC | Quarts d’image du port MIDI choisi ou de `TC MTC` |
| LTC | Entrée ligne armée ou blocs PCM de `TC LTC` |
| ART | Flux ArtTimeCode armé ou trame de `TC ART` |
| SYNC | Position simulée de `TC SYNC` |

Le réglage est commun aux ports et aux flux d’une même famille. En changeant de convertisseur ou d’interface, vérifier sa valeur. Les horloges internes, le tempo, les impulsions MIDI Clock et les effets libres conservent leurs propres temps.

## Régler le poste

1. Mesurer le décalage sur une transition connue. Si la lumière est en retard de 35 ms en lecture avant, essayer **+35 ms**. Une compensation positive avance dans le sens de lecture. Une compensation négative retarde.
2. Arrêter le lecteur et retirer tout maître de temps. `TC STOP` arrête la référence et réarme la frise à zéro. Les lectures de cues déjà lancées peuvent continuer.
3. Lire les réglages du poste. Vérifier que `editable=1`. Choisir une famille puis une valeur entière de −5 000 à +5 000 ms. Saisir 0 pour supprimer une correction.
4. Vérifier la réponse puis, si nécessaire, réarmer volontairement la source et vérifier la transition. Le réglage seul n’ouvre aucun port et ne lance aucune cue.

La lecture est toujours permise. L’écriture exige `STOPPED` et l’absence de maître, y compris avant sa première position valide. Un maître MTC ou Clock, une conduite MCLOCK, une entrée LTC armée ou un flux ArtTimeCode armé verrouille les quatre réglages. Une simple écoute LTC de contrôle sans armement reste compatible avec un réglage. La pause, une recherche immobile, la marche arrière et la perte de référence maintiennent le verrouillage. Une autre référence ne prend pas la main par cette commande.

Les valeurs appartiennent au processus local. Elles survivent à `TC STOP`, `STOP ALL`, à une annulation, à un rétablissement et aux éditions ordinaires. Une nouvelle session ou un chargement complet les réinitialise. Elles ne figurent dans aucun spectacle v1 ou v2, dans aucun lot de programmation ni dans le journal transmis aux répliques. Un poste de relève doit être réglé séparément.

## Commandes de l’opérateur local

```text
TC LATENCY 10
OK TC LATENCY #10 generation=0 mode=STOPPED active=- motion=- raw_ms=- position_ms=0 mtc_ms=0 ltc_ms=0 art_ms=0 sync_ms=0 revision=8 editable=1
TC LATENCY 11 SET 8 0 MTC +35
OK TC LATENCY #11 generation=1 mode=STOPPED active=- motion=- raw_ms=- position_ms=0 mtc_ms=35 ltc_ms=0 art_ms=0 sync_ms=0 revision=8 editable=1
```

- `TC LATENCY tag` donne l’état instantané du lecteur et les quatre corrections en millisecondes.
- `TC LATENCY tag SET révision génération source ms` vérifie la révision du spectacle et la génération du réglage local. Reprendre les deux nombres de la dernière lecture. Une écriture valide augmente uniquement la génération, de 1. Une valeur identique ou une génération épuisée est refusée.
- Le tag, la révision et la génération sont des entiers décimaux non signés de 64 bits. La commande occupe au plus 128 octets ASCII sur une seule ligne. La valeur signée comporte de un à quatre chiffres avec un signe ASCII facultatif.
- `ERR TC LATENCY #tag raison` signale un refus. Le tag vaut 0 si la requête ne permet pas de le lire. Toute réponse manquante ou périmée demande une relecture avant une nouvelle écriture. Aucun réglage refusé ne modifie le décodage en cours.
- `active` identifie la famille du dernier échantillon qui pilote encore le lecteur. `motion` vaut FORWARD, REVERSE ou LOCATE. `raw_ms` indique la dernière position décodée avant compensation et extrapolation. Ces trois champs valent `-` sans référence de position attachée, notamment après pause manuelle ou retrait du maître. L’état `LOST` peut conserver la dernière référence tant qu’elle reste attachée.
- `position_ms` est la position utilisée à l’instant de lecture, comme dans `TC STATUS`. Les accusés `TC MTC`, `TC LTC` et `TC ART` conservent la position brute du message. Les diagnostics de périphérique conservent aussi les temps d’origine.

Seul le canal local de commande du moteur accepte ce réglage. Les macros, les propositions de collaboration, les commandes de réplique, les liaisons de télécommande MIDI ou OSC et les éditions de points de la frise ne donnent pas cette autorité. Les appels directs de la bibliothèque Rust travaillent sur une seule instance sans révision de spectacle fournie par le pupitre. Leur forme est `TC LATENCY tag SET génération source ms`, avec une réponse sans les champs `revision` et `editable`. Le pupitre exige toujours les deux contrôles.

## Sens, sauts d’images et passage à minuit

Le moteur part de la dernière position décodée. Il ajoute le temps écoulé dans la limite de 250 ms et la compensation signée, puis applique le sens de lecture. La formule utilise une seule saturation finale entre 0 et 18 446 744 073 709 551 615 ms.

| Cas | Position utilisée |
|---|---|
| Marche avant | brut + écoulé + compensation |
| Marche arrière | brut − écoulé − compensation |
| Localisation complète MTC SysEx | position absolue immobile |

À la réception d’une position de 400 ms, +35 ms donne donc 435 ms en avant et 365 ms en arrière. À 40 ms avec une correction de −100 ms en avant, la position reste à zéro pendant 60 ms. Un repère à zéro est déjà atteint pendant cette période. La correction ne crée aucun temps négatif avant le début du spectacle.

Les [décodeurs MTC et LTC](time_inputs.md) traitent d’abord les cadences fractionnaires, les numéros omis en drop-frame et, pour les quarts d’image MTC en avant, l’avance conventionnelle de deux images. La correction locale s’ajoute ensuite une seule fois. Le mouvement opposé et les recherches complètes MTC gardent leurs propres conventions.

Le décodeur reconnaît le retour à zéro de ses étiquettes. La compensation seule ne fabrique aucun changement de jour. À 25 images/s, la dernière image avant minuit vaut 86 399 960 ms. Une avance de 60 ms donne 86 400 020 ms. Ce n’est qu’à la réception de l’étiquette suivante de 0 ms que la position revient à 60 ms. En arrière, l’étiquette de fin de journée après celle de zéro entraîne le saut inverse. Une frise avec des événements au-delà de la durée du jour peut donc les franchir avant le retour réel à zéro. `TC SYNC` accepte des millisecondes absolues sans limite de jour.

Une position répétée de la même source dans le même sens ne renouvelle pas la présence du signal. Deux étiquettes brutes distinctes restent distinctes même si elles donnent toutes deux zéro après correction. Après 250 ms sans progression valide, la frise se fige. La surveillance physique peut ensuite retirer la source. Une perte ne provoque ni passage spontané à l’horloge interne, ni application d’un nouveau réglage.

Les repères suivent les [règles de la frise](timecode.md). Un saut passe directement au dernier repère applicable de chaque séquence. Un échantillon en retard sur l’extrapolation ne répète pas une cue franchie. Un retour effectif avant le repère permet un nouveau déclenchement lors du prochain passage. Une pause ou un retrait du maître fige la position déjà corrigée. La reprise interne ne l’ajuste pas une seconde fois. Les corrections ne modifient ni les temps de fondu ni la cadence de rendu.

## Vérification locale

```sh
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked --test latency --test time_inputs --test timing --test timeline --test pattern
cargo test --offline --locked --lib timecode
cargo test --offline --locked --bin lanterne control::timeline
cargo test --offline --locked --bin lanterne control::line_time
```

Les essais utilisent une horloge simulée, des messages MIDI synthétiques, du PCM biphase construit en mémoire, des trames ArtTimeCode fournies au décodeur et des niveaux DMX lus en mémoire. Ils ne mesurent ni la latence de bout en bout d’un équipement, ni le délai d’affichage d’un projecteur vidéo.
