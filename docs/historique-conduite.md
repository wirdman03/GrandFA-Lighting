# Préparer une annulation en conduite

Le [mode d’emploi](historique-ui.md) distingue l’annulation immédiate et la préparation avec décision différée. Les deux utilisent le même lecteur de journal, le même ordre de commandes et le même remplacement de révision. La préparation ne crée pas de sauvegarde ou de point de retour.

## Exemple de dialogue

Pour annuler cinq opérations depuis la révision 72, une demande peut se dérouler ainsi. Les nombres de fin de ligne sont des numéros de demande du pupitre. Le ticket vient du moteur.

```text
HISTORY PREPARE UNDO 72 5 41
OK HISTORY #41 PLAN ticket=493 state=BUILDING op=UNDO revision=72 count=5
HISTORY POLL 72 493 42
OK HISTORY #42 PLAN ticket=493 state=READY op=UNDO revision=72 count=5
HISTORY COMMIT 72 493 43
```

La dernière réponse suit le format habituel de `UNDO HISTORY` ou `REDO HISTORY`. Pour abandonner, envoyer `HISTORY CANCEL 493 44` à la place de la dernière ligne. La réponse attendue est `OK HISTORY #44 CANCEL ticket=493`. Les erreurs commencent par `ERR HISTORY` et le numéro de demande précédé de `#`. Une erreur de sauvegarde automatique après application indique la nouvelle révision. Dans ce cas, la modification en mémoire est acquise et le ticket est consommé.

- Les nombres sont des entiers décimaux canoniques non signés. Révision sur 64 bits, distance positive sur 32 bits, ticket et numéro de demande strictement positifs sur 64 bits. Le premier reçu indique toujours `BUILDING`. Un `POLL` doit avoir donné `READY` avant toute publication.
- Une nouvelle préparation ne remplace jamais une préparation active. La révision et le ticket sont vérifiés au retrait du résultat. Une autre commande ayant déjà modifié le spectacle rend le ticket périmé. La publication traverse ensuite la barrière de révision du moteur. Le ticket est à usage unique.
- Le fil d’édition extrait les lignes du passé et la pile des rétablissements. Le fil auxiliaire reconstruit la révision sans port ni fichier, consulte l’abandon entre les commandes, puis conserve le résultat au plus jusqu’à 120 secondes après le début de la préparation. Sans confirmation, il détruit lui-même la copie. Une commande individuelle en calcul peut encore finir. Le retour en arrière ne déclenche pas une deuxième conduite.
- Le pupitre consulte l’état environ deux fois par seconde, sans demande concurrente. Un changement de page, de distance, de moteur ou une confirmation périmée impose une nouvelle revue. L’abandon explicite attend un reçu. Un simple rappel d’espace de travail n’émet aucune commande d’historique.

## Vérifications

Le [banc du moteur](../src/control/history_stage.rs) suspend la reconstruction, puis exécute GO, STOP et la consultation de l’historique avant de la débloquer. Les tests vérifient aussi l’abandon, l’expiration sans lecteur, les réponses prématurées et une modification suivie de son annulation.

Sur Mac ARM64, le journal synthétique de 100 000 réglages DIM16 et quatre commandes initiales a permis d’annuler et de rétablir 129 opérations. Deux passages sur le moteur de travail ont donné les résultats suivants, en millisecondes. Chaque durée comprend ses échanges locaux. L’acceptation comprend une lecture de révision. Le délai de disponibilité part du début de la demande et comprend aussi GO et STOP. Le dernier intervalle comprend la publication, la relecture de révision et le refus vérifié d’un second usage. Ces chiffres ne sont pas des délais garantis sur un spectacle de complexité différente.

| Sens | Acceptation | GO et STOP cumulés | Disponibilité | Publication et contrôles |
|---|---:|---:|---:|---:|
| Annulation | 2,080 | 1,168 | 21,582 | 26,546 |
| Rétablissement | 3,338 | 0,109 | 29,986 | 26,350 |
| Annulation | 1,623 | 2,280 | 20,667 | 26,113 |
| Rétablissement | 3,101 | 0,141 | 30,470 | 26,345 |

Le parcours avec pupitre masqué suit le résultat du moniteur DMX, la soumission unique, la reprise et la révocation après édition concurrente. Les cas de l’interface incluent une sélection modifiée puis rétablie avant le traitement des deux événements.
