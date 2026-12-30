# Réattribuer un message MIDI dans plusieurs cues

En répétition, un contrôleur associé à MadMapper peut changer de numéro, de canal ou de sortie logique. Vérifie les affectations dans le logiciel destinataire. Lanterne peut corriger les messages enregistrés dans le spectacle. L’aperçu ne sonde aucun périphérique et ne prouve aucun résultat dans MadMapper.

## Exemple

Dans les cues 2:2 et 1:1, le CC 20 du canal 1 de la sortie 7 doit devenir le CC 30 du canal 2 de la sortie 8. Demande d’abord l’aperçu.

```text
MCPLAN 2 7 CC 1 20 8 2 30 2:2 1:1
OK MCPLAN #2 revision=8 kind=CC from=7:1:20 to=8:2:30 state=READY changed=2 2:2@CHANGE@5@45 1:1@CHANGE@3@33
```

Les deux rangs sont 5 et 3. Chacun conserve sa valeur, respectivement 45 et 33. Si le résultat correspond à l’intention, confirme la révision indiquée avec les mêmes arguments dans le même ordre.

```text
MCCHANGE 3 8 7 CC 1 20 8 2 30 2:2 1:1
OK MCCHANGE #3 revision=9 changed=2
```

Le premier nombre identifie la demande. Seule la confirmation ajoute la révision juste après ce numéro. Viennent ensuite la sortie source, le type, le canal et le numéro source, puis la sortie, le canal et le numéro de destination. Le type est commun aux deux liaisons.

- De 1 à 64 adresses distinctes `séquence:cue` sont requises. Les sorties logiques vont de 1 à 65 535, les canaux de 1 à 16 et les rangs de 1 à 16. Tous les entiers sont en décimal sans signe ni zéros initiaux. Le numéro de demande est positif sur 64 bits. Une commande tient dans 1 024 octets ASCII.
- `CC` accepte les contrôleurs 0 à 119. La valeur reste entre 0 et 127. `NOTE` conserve la vélocité et le moteur recalcule le relâchement associé. `PC` désigne un changement de programme, sans valeur supplémentaire. Les notes et programmes vont de 0 à 127.
- Chaque mot `séquence:cue@état@rang@valeur` décrit une cue demandée. Le dernier champ vaut zéro pour un programme. Le compteur `changed` dénombre les lignes `CHANGE` candidates, y compris si un autre rang bloque le lot.

## Quand l’aperçu bloque une modification

Seul `READY` ouvre une confirmation. Avec `INVALID`, aucune ligne ne sera appliquée. `MISSING` indique une cue absente. `ABSENT` indique qu’aucun rang de la cue ne correspond à la source exacte. `MULTIPLE` indique plusieurs occurrences, même si leurs valeurs diffèrent. Le moteur renvoie alors le rang et la valeur à zéro. Traite ces rangs individuellement avant de recommencer. `COLLISION` indique que la destination existe déjà dans la cue, quelle que soit sa valeur. `LIMIT` indique un dépassement des 16 messages par sortie et par cue, une note comptant pour deux.

`ARMED` indique qu’un plan de départ MIDI est encore enregistré sur au moins une des deux sorties, même si le périphérique est devenu indisponible. Retire explicitement le plan concerné et recommence l’aperçu. La vérification des deux sorties est répétée lors de l’application. Une nouvelle revue remplace la précédente. Une tentative de confirmation, une modification du spectacle, un changement d’armement ou une reconfiguration de sortie invalide la revue.

## Après la confirmation

La correction conserve les rangs et les autres messages. Aucun port ne s’ouvre et aucune cue ne redémarre. Comme pour une édition individuelle, la nouvelle révision retire **tous** les plans de départ MIDI, y compris sur les autres sorties. Vérifie les rangs avec `MCVIEW` puis revois les plans avant tout nouvel armement. Un nouvel armement ne rejoue pas une cue déjà active.

Une seule opération `UNDO` ou `REDO` couvre le lot. Le journal conserve une entrée `BATCH` de 1 à 64 commandes `MCSET` homogènes, avec un corps de 4 096 octets maximum. Sa relecture reconstruit et vérifie chaque rang, valeur et adresse avant application. La saisie manuelle de ces lots et leur utilisation dans les macros restent interdites. **Les versions antérieures sans prise en charge de ces lots ne pourront pas relire un spectacle qui en contient.** Conserve une sauvegarde avant la première réattribution si un retour à une ancienne version doit rester possible.
