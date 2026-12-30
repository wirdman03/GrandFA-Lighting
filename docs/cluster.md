# Répétition à trois processus

Ce guide décrit le mode local par défaut. Un [lancement avec trois liaisons TLS](noeuds.md) permet également de préparer des répliques distantes. Chaque réplique ne reçoit que le journal et des commandes de répétition.

La commande **CLUSTER START** ouvre trois exemplaires passifs du moteur reliés par des tubes au processus principal. La passerelle compare tous les octets du [journal reconstruit](journal-node.md) avant d’accepter une voix. Seule la passerelle peut présenter une trame de répétition. Les processus n’ont ni témoin réseau ni commande vidéo. La conduite du pupitre et le laboratoire de redondance restent indépendants.

La répétition vérifie le vote, le rattrapage, le calcul et le retrait du droit de présenter une trame. Les trois processus utilisent le même disque, le même système et la même horloge. La perte du processus principal reste une panne commune. Le journal de répétition se perd à son arrêt. Utiliser les [sauvegardes](stockage.md) pour le spectacle.

## Exemple sur un spectacle neuf

```text
PATCH 1 1 1 DIM16
SELECT 1
SET DIM 4660
STORE 1 0
CLEAR
CLUSTER START
CLUSTER STATUS
```

Vérifier que trois copies sont à jour puis effectuer les opérations suivantes en moins de 500 ms, en adaptant le numéro de génération à la réponse de ELECT.

```text
CLUSTER ELECT 1
CLUSTER EXEC 1 1 GO 1
CLUSTER FRAME 1 1 1 1
CLUSTER CUT 1
CLUSTER ELECT 2
CLUSTER FRAME 2 2 2 1
CLUSTER JOIN 1
CLUSTER FRAME 2 2 3 1
CLUSTER STOP
```

Les trois images commencent par `1234` et les réponses indiquent successivement trois, deux et trois copies concordantes. La première et la dernière colonne de FRAME identifient respectivement le détenteur et l’univers demandé. Le numéro de série désigne un seul échantillon. Il doit dépasser celui de toutes les trames déjà présentées par cette passerelle. Le test de répétition exécute les échanges au rythme voulu.

## Contrat de l’opérateur

| Commande après CLUSTER | Effet |
|---|---|
| `START`, `STATUS`, `STOP` | Démarrer avec le journal courant et les lectures à l’arrêt, afficher l’état, ou fermer les processus. Aucun bail automatique. |
| `SYNC` | Publier les éditions du pupitre en une nouvelle révision contiguë du journal de répétition. Le numéro de la source reste distinct. Une annulation peut raccourcir le journal. Une publication identique sans nouvelle édition garde la révision. |
| `CUT n`, `JOIN n` | Retirer un des trois processus ou créer une nouvelle incarnation. Le rattrapage rejoue dans l’ordre les publications et les opérations de lecture horodatées. |
| `RALLY n titulaire génération ticket` | [Rallier la copie manquante pendant la conduite](retour-noeud.md#rallier-sans-interrompre-le-titulaire). Commencer avec le ticket 0, continuer avec celui du reçu. Les lectures et renouvellements restent indépendants. |
| `ELECT n`, `RENEW n génération`, `RESIGN n génération` | Obtenir un bail, le renouveler avant expiration ou le rendre. Le détenteur doit être à jour, avec une majorité de deux copies. |
| `RATEVIEW n génération séquence requête` | [Lire le temps et la vitesse d’une séquence](vitesse-repetition.md) et obtenir une garde de répétition pour `RATESEQ` ou `HOLDSEQ`. |
| `EXEC n génération commande` | Lancer un ordre de lecture dans la répétition. Voir la [liste limitée](journal-node.md). Une erreur après enregistrement d’un ordre précise si la lecture a déjà été consignée. |
| `FRAME n génération série univers` | Avancer le timecode et les enchaînements à la date du prélèvement, puis présenter les 512 octets en hexadécimal si les copies et la référence concordent. |

Une modification du spectacle retire immédiatement le bail et exige SYNC. Le relâchement global ou la déconnexion du pupitre retire aussi le bail. Un chargement ou une restauration ferme la répétition. STOP puis START conservent le dernier numéro de lot et les plafonds de génération durant la vie du moteur. Les ordres de répétition ne sont jamais enregistrés dans le spectacle.

Une réponse incorrecte ou trop lente retire le nœud. Le délai d’une copie est limité à deux secondes pour le transfert et à 40 ms pour la sonde. Une trame âgée de 100 ms ou davantage est refusée. L’expiration ou la perte de majorité interdit la présentation. Le fil de rendu n’attend jamais ces échanges. Le fil de commande peut attendre une copie. À défaut de majorité avant publication, la proposition est annulée. Après majorité, le journal engagé reste la référence même si une copie disparaît pendant la confirmation. Voir les [règles de majorité](quorum.md).

Chaque instantané est limité à 32 Mio. Le budget comptable de l’historique vaut 64 Mio, en comptant les journaux, les commandes et un forfait par entrée. Cette limite concerne l’historique et ne mesure pas la mémoire de l’ensemble des moteurs. Le système refuse les ajouts au-delà de cette limite. Les enchaînements programmés avancent au prélèvement et les effets continus sont échantillonnés selon l’heure monotone de la passerelle. Aucun paquet DMX externe ne sort de la répétition.

## Preuve locale

`cargo test --locked --offline --test quorum --test journal_node` puis `cargo build --locked --offline --release` et `python3 -B tests/cluster.py`. Sur macOS, le test suspend successivement un suiveur et le maître parmi les enfants créés pour ce test. Il vérifie aussi le rejet d’anciens jetons, l’absence de double publication, la continuité d’un fondu sur deux univers, le changement de journal, les limites temporelles et l’absence de déclenchement vidéo. Tous les canaux auxiliaires sont locaux.
