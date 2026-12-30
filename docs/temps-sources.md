# Reprendre la main pendant un fondu

Quand **Prog Time** est actif, répéter la même cible fixe laisse progresser
le fondu. Désactiver **Prog Time** laisse aussi le mouvement se terminer.
Pour imposer la cible immédiatement, désactiver ce temps puis ressaisir la
valeur. `Fixture 1 At 0` agit alors comme `SET DIM 0` sur la tête 1 déjà
sélectionnée, y compris si le premier zéro est encore en cours de fondu.

La reprise concerne uniquement les attributs et les couches effectivement
écrits. Une sélection seule, une saisie en aveugle ou un lot refusé
préservent les fondus du direct. Une correction relative ou une séquence
`SUPER` peut encore modifier le résultat. Une saisie simple conserve
`PARK`. Un lot publié par remplacement du modèle retire les maintiens,
comme indiqué dans les [règles de repérage](reperage.md). Vérifier
`TRACE 1 DIM` pour connaître le propriétaire et la correction.

## Vérification en mémoire

`tests/time_sources.rs` simule un projecteur de fond et une lyre. La
séquence 11 en HTP de priorité 65 conserve sa durée. Une reprise LTP 22
de priorité 145 utilise **Exec Time** sur le fond et les temps individuels
de la lyre. Un repère vidéo de cue est vérifié au départ. L’entrée vidéo
simulée fournit deux octets sur les canaux 511 et 512 de l’univers 9.

| Instant | Action observée |
|---|---|
| 225 ms | La vidéo prend le fond. |
| 400 ms | La séquence de fond change sous la reprise. |
| 445 à 845 ms | La vidéo revient au mélange courant après perte. |
| 500 à 775 ms | Un maintien masque le retrait de la reprise puis la saisie. |
| 845 à 900 ms | Le réarmement rejette un ancien compteur et attend une paire complète. |
| 965 et 1 040 ms | Annuler puis rétablir la saisie pendant la montée vidéo. |
| 1 520 ms | La seconde perte a terminé son retour sur le fond. |

Les calculs indépendants vérifient les deux gradateurs, la correction
signée, les octets inversés du panoramique et les autres canaux de la
trame. Le test compare aussi une réouverture du journal enregistrée
pendant le maintien. Une autre série avance l’horloge jusqu’à la limite
de 64 bits pendant une pause de séquence.

```sh
cargo test --offline --locked --test time_sources
```

Cet essai vérifie le moteur local et les données du spectacle. Il ne
qualifie ni la cadence du transport ni la réception par MadMapper.
