# Saut rapide sur un exécuteur

Le saut vise une seule **case absolue** de la page active, y compris hors de la fenêtre visible. Sur la page 1, la première colonne de Wing 2 est `1:16`. Les numéros de rangée 101, 201, 301 et 401 ne sont jamais des alias de la première case. `1:101` désigne la 101ᵉ case, avec sa propre affectation. Voir les [fenêtres de lecture](banques-lecture.md).

| Geste | À l’arrêt | En lecture ou en pause |
| --- | --- | --- |
| `NEXT` | Cue affectée à la case | Cue suivant celle qui joue réellement |
| `BACK` | Refus | Cue précédant celle qui joue réellement |
| `GO` (Goto de la case) | Cue affectée | Retour à la cue affectée, même si elle joue déjà |

Aucune boucle en fin de liste. Une case libre, une autre page ou un groupe de cases ne produit aucun départ. Le [saut de séquence](sauts-rapides.md) s’applique après confirmation avec la même gestion des parties, des modulations, de la pause, du timecode et des autorisations vidéo et MIDI.

## Depuis F3

1. Prépare par exemple `>>> Executor 103` puis valide la ligne. Lanterne relit l’affectation de la case 3 de la page active, y compris si elle se trouve hors du champ affiché. `<<< Executor 1.103` exige la page 1.
2. Vérifie la page, la case, la séquence, la cue en lecture et la destination. Appuie de nouveau sur **Please** ou Entrée pour partir. Cette confirmation supplémentaire appartient à Lanterne. La réponse du moteur seule ne déclenche rien.
3. **Cancel** ou Échap annule et conserve la saisie. Le pupitre ferme la proposition au plus tard à la prochaine actualisation après 2,85 s. Le moteur la refuse après 3 s. Une nouvelle saisie, une nouvelle affectation ou une autre page rendent l’ancienne validation inutilisable.

Dans les [banques de lecture](banques-lecture.md), les quatre rangées visibles d’une colonne concernent une même séquence. Les numéros 103, 203, 303 et 403 de cet exemple se rapportent tous à la case 3. À partir de la centième colonne, utilise toujours la forme explicite `page:case`. Par exemple, `>>> Executor 1:103` vise la **case 103** de la page 1. Un point et un deux-points n’ont donc pas le même sens.

## Relire puis confirmer

Exemple avec la séquence 2 en cue 8.125. La vue constate que la destination voisine est 65535. Le ticket 102 est un exemple de valeur émise par le moteur.

```text
FASTVIEW 10 NEXT 16
OK FASTVIEW #10 NEXT 1:16 2:8.125 8.125:65535 stamp=1 revision=17 ticket=102
FASTEXEC 10 NEXT 1:16 2:8.125 8.125:65535 1 17 102
OK FASTEXEC #10 NEXT 1:16 2:65535
```

- `FASTVIEW <tag> <NEXT|BACK|GO> <case|page:case>` réserve une confirmation locale. La lecture n’agit ni sur les faders ni sur la restitution. La réponse donne la page résolue, la case, l’affectation, le trajet `courante:destination`, le compteur de lecture de la séquence, la révision et le ticket. Seule la cue courante peut être 0, pour indiquer l’arrêt.
- Après vérification, envoyer une fois `FASTEXEC <tag> <op> <page:case> <séquence:affectée> <courante:destination> <compteur> <révision> <ticket>`. Conserver la page explicite, les millièmes et chaque champ de la lecture. Les deux commandes comprennent les numéros fractionnaires directement, sans suffixe `CUES3`.
- Les entiers sont canoniques, avec un seul espace entre champs. Page, case et séquence vont de 1 à 65535. Le tag de requête et le ticket sont des entiers positifs non signés de 64 bits. Le compteur de lecture et la révision peuvent être nuls. Une demande est limitée à 144 octets. La réponse de lecture tient dans 168 octets, préfixe `OK ` inclus, hors fin de ligne.
- Les erreurs portent le verbe et `#<tag>`, ou `#0` pour un tag illisible. Un succès peut être suivi de `event=…` pour la simulation vidéo. Si le moteur répond `ERR FASTEXEC #10 lecture appliquée, …`, la lumière est déjà partie. Après une absence de réponse ou une erreur, relire l’état. Ne jamais répéter automatiquement le saut.

## Durée et retrait

Le ticket expire **3 secondes** après la lecture, selon l’horloge du moteur. La confirmation doit être traitée avant 3 000 ms. Le moteur garde 16 lectures au plus. Une nouvelle lecture valide portant le même tag remplace la précédente. Le couple tag et ticket reconnu est retiré avant la comparaison des champs et le saut.

Le moteur contrôle de nouveau la position, l’affectation, la lecture et la révision dans le même tour que le départ. Un changement de page suivi d’un retour, une nouvelle affectation même identique, une modification du spectacle, un remplacement du moteur de lecture, `RELEASE` et `STOP ALL` périment la confirmation. Un mouvement de la séquence, même vers la même cue, invalide ses gestes précédents. Les autres séquences gardent leurs gestes tant que le contexte demeure valide.

Les tickets appartiennent au processus local. Ils ne donnent aucun droit à distance et ne valent ni comme tickets `WING`, ni comme préparations `LOADCUE`. Les commandes ne sont pas stockées, copiées dans une macro, rejouées par un pair ou transmises aux nœuds.

Les essais `cargo test --offline --locked -j1 --bin lanterne control::fast::tests` emploient une horloge simulée, des trames de 512 octets et un retour vidéo volontairement périmé. Aucun appareil n’est sollicité.
