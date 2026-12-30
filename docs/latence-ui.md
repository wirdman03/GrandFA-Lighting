# Compenser le décalage du timecode

Dans **Vues → Compensation du timecode…**, choisis la famille qui fournit les positions à la frise. La fenêtre consulte le moteur dès son ouverture. Afficher une source, saisir une valeur et rappeler un espace de travail laissent le transport et les ports dans leur état actuel.

## Caler une transition

1. Repère la même transition dans la référence et sur le rendu. Si la lumière arrive 35 ms trop tard, essaie **+35 ms**. Si elle arrive 35 ms trop tôt, essaie **−35 ms**.
2. Arrête le timecode et retire les maîtres de temps dans leurs vues respectives. Attends l’indication **Réglage disponible**. L’arrêt du timecode ne coupe pas nécessairement les cues déjà lancées.
3. Sélectionne la ligne voulue à gauche. La valeur à droite de cette ligne est celle du moteur. Pour préparer une correction, saisis un entier entre −5 000 et +5 000 ms, ou utilise les pas de 1, 10 et 100 ms. Pour un nombre négatif, utilise le signe moins du clavier.
4. Lis l’exemple à 10 000 ms sous le champ. **Zéro** prépare la suppression du décalage. **Valeur actuelle** abandonne la saisie et recopie le réglage du moteur. Un astérisque repère chaque proposition locale, conservée quand tu passes d’une ligne à l’autre.
5. Choisis **Préparer…**, vérifie la famille ainsi que les deux valeurs, puis **Confirmer**. Attends la mention de confirmation et vérifie le réglage appliqué sur la ligne.
6. Réarme volontairement la source dans sa propre vue et contrôle à nouveau la transition. Vérifie aussi un repère proche du début de la frise.

Une correction positive avance **dans le sens de lecture**. Sur une étiquette de 400 ms, +35 ms donne 435 ms en avant et 365 ms en arrière. Un repérage fixe MTC utilise la position absolue. Les commandes d’annulation et de rétablissement du spectacle conservent ces réglages. Pour revenir à la valeur précédente, saisis-la et confirme-la.

| Ligne | Positions concernées |
|---|---|
| MTC | Quarts d’image MIDI Time Code. Le décodeur tient déjà compte de l’avance conventionnelle de deux images en avant. |
| LTC | Signal audio de l’entrée ligne armée ou échantillons du banc de simulation. |
| ART | Flux ArtTimeCode armé ou trame fournie au décodeur. |
| SYNC | Position simulée avec `TC SYNC`. |

La correction s’applique aux repères de cues, aux courbes de niveau et aux motifs calés sur le timecode. Elle est commune à tous les ports de la famille choisie. L’horloge interne, le tempo et les impulsions MIDI Clock gardent leur propre temps. Pour envoyer un tempo à MadMapper, consulte le [guide du tempo MIDI](tempo-ui.md).

## Lire la frise pendant une répétition

La partie droite suit la référence utilisée par le moteur, indépendamment de la ligne choisie à gauche. Le bandeau indique l’état du lecteur, la source et le sens si le moteur dispose d’une position externe.

- **Dernière position brute décodée** indique la dernière étiquette complète reçue. Un tiret signale l’absence de référence attachée.
- **À réception** donne la position après correction au moment de cette étiquette, avant l’écoulement du temps.
- **Position utilisée par la frise** donne l’instant retenu par le moteur au relevé. Il inclut jusqu’à 250 ms de progression après la dernière étiquette. L’écart avec le temps brut ne mesure donc pas la latence du projecteur ou de MadMapper.

Par exemple, une étiquette LTC de 400 ms en arrière avec un réglage de −10 ms place d’abord la frise à 410 ms. Sans autre position valide, la frise se fige à 160 ms après 250 ms. **Source perdue** signale ce gel. Le moteur peut ensuite détacher la référence. La fenêtre ne bascule pas sur une autre source.

Les durées apparaissent en heures, minutes, secondes et millièmes, ainsi qu’en millisecondes entières. Une correction ne fait jamais passer sous zéro. Le compteur peut dépasser 24 heures avant la réception effective d’une étiquette de minuit.

## Comprendre un verrou ou un refus

Un réglage exige un lecteur à l’arrêt et un poste sans maître réservé. La pause, le repérage fixe, la lecture, la marche arrière et la perte de signal maintiennent le verrou. Si la frise est déjà arrêtée, vérifie les [entrées MIDI](ports-midi-ui.md), la [conduite LTC](ltc-ui.md), le [flux ArtTimeCode](osc-ports.md) et le [tempo partagé](tempo-ui.md). Un maître peut être réservé avant sa première position. Une écoute LTC de contrôle seule reste compatible avec le réglage.

**Annuler** ou **Échap** interrompt une confirmation encore en attente, y compris pendant sa dernière relecture. Changer de ligne, masquer ou désactiver la fenêtre, rappeler une disposition et laisser passer 20 secondes annulent également cette confirmation. Après transmission de la modification, il faut attendre son accusé puis effectuer, si nécessaire, une nouvelle correction.

La vue relit l’état toutes les 400 ms environ. Elle masque un relevé vieux de plus de 1,25 seconde et bloque les modifications. À la confirmation, une nouvelle lecture vérifie le contexte. Le moteur contrôle à son tour la révision du spectacle, la génération des réglages et le verrouillage à l’application. Un refus, un accusé incomplet ou un silence de 4 secondes ne déclenche jamais un deuxième envoi du réglage. Utilise **Relire** et vérifie la ligne concernée avant de recommencer.

Les valeurs confirmées restent propres au processus du moteur, y compris après fermeture de la fenêtre et arrêt du timecode. Un nouveau processus ou un chargement complet repart de zéro. La déconnexion et le remplacement du spectacle effacent les propositions locales. Règle séparément un poste de relève.

## Vérification isolée

Avec le moteur optimisé dans `target/release`, les deux scripts utilisent des dossiers de spectacle provisoires sous `.tmp`.

```sh
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
python3 -B tests/latency_protocol.py
python3 -B tests/latency_ui.py
```

Ils vérifient notamment les quatre familles de sources sur données synthétiques, la perte de référence, l’annulation, les conflits pendant la confirmation, les codes DMX sur 16 bits et le rechargement du spectacle. Les fenêtres Tk restent masquées. Aucun port physique ni projecteur n’est sollicité. Le [contrat du moteur](latence.md) détaille les commandes et les calculs.
