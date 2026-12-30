# Identifier les abandons de départs vidéo OSC

Dans la fenêtre **Passerelle OSC** du pupitre, choisis **Rejets**. Le relevé affiche l’heure, les six motifs et l’âge maximal avant traitement. **Actualiser** relit les compteurs. Si la configuration change ou si l’état signale de nouveaux rejets, le pupitre efface le relevé périmé. Aucun départ OSC ne résulte de cette lecture. Une erreur d’envoi réseau est comptée séparément dans la fenêtre principale.

Si `dropped` augmente dans `BRIDGE STATUS`, interroger les compteurs du [pont vidéo](mapper-rearm.md) avant toute nouvelle action. Cette lecture n’ouvre aucun port, n’arme rien et ne rejoue aucun départ. Exemple pour un moteur neuf avec le numéro de requête 41.

```text
BRIDGE METRICS 41
OK BRIDGE METRICS #41 generation=0 dropped=0 full=0 closed=0 stale=0 replaced=0 expired=0 invalid=0 max_age_us=0
```

Employer un entier décimal de 1 à 18446744073709551615, sans signe ni zéro initial, et un seul espace entre les mots. Vérifier le numéro renvoyé. `generation` identifie la dernière configuration publiée. Les compteurs sont cumulés sur la vie du pont, y compris après une coupure, une nouvelle sélection ou un réarmement. Un nouveau processus repart à zéro.

| Compteur | Motif observé |
|---|---|
| `full` | File de 64 appels pleine au moment du dépôt. Le rendu continue sans réessai. |
| `closed` | Le destinataire interne de la file a disparu. La disponibilité de MadMapper est indépendante de ce compteur. |
| `stale` | Génération différente ou retirée, ou édition des paramètres devenue caduque. |
| `replaced` | La séquence a été arrêtée ou un nouveau départ a remplacé celui qui attendait. |
| `expired` | Le délai de 100 ms était strictement dépassé lors d’un contrôle de validité. |
| `invalid` | Échec de l’encodage du numéro vidéo lié à la cue. Les paramètres admis séparément gardent leurs propres contrôles. |

`dropped` additionne les six compteurs lus une fois chacun. Chaque abandon conserve le premier motif rencontré dans l’ordre des contrôles. Un départ peut comprendre plusieurs messages. L’abandon du reste d’une sélection compte une fois, quel que soit le nombre de messages restants. Une cue sans route admise et un départ identique déjà fusionné au sein du même appel ne font pas augmenter le total. Les erreurs d’envoi UDP restent dans `errors` de `BRIDGE STATUS`.

## Interpréter les temps

`max_age_us` indique le plus grand délai observé entre la préparation d’un appel par le rendu et sa présentation au livreur après acquisition du verrou d’envoi. Il inclut les appels rejetés à cette étape. Les appels refusés dès le dépôt n’atteignent jamais ce point. La valeur est exprimée en microsecondes entières, arrondies vers le bas. Le contrôle des 100 ms conserve sa pleine précision.

Un appel présenté en 42 µs peut expirer pendant l’encodage ou entre deux messages. Le maximum ne mesure ni l’émission UDP ni la réception vidéo. Pour étudier une répétition, relever les compteurs avant et après, en conservant le même processus. Les lectures ne suspendent ni le rendu ni les envois. Deux réponses voisines peuvent donc différer pendant l’activité. Pour comparer exactement les totaux, attendre que la file ait été traitée. Le maximum est historique et ne se soustrait pas.
