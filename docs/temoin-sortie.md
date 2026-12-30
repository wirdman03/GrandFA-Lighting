# E7 — Remise unique d’une trame en mémoire

Le banc observe la sortie interne de la passerelle TLS dans le rôle 0. Il
n’ouvre aucun port DMX, ne produit aucun datagramme et n’écrit aucun spectacle.
Le processus Rust décide du bail, du quorum, des commandes et de chaque
`CLUSTER FRAME`. Le témoin peut seulement écarter une réponse déjà obtenue.
Aucun changement du protocole ou des modes de conduite.

## Contrat du consommateur

`tools/frame_witness.py` attend un seul pilote de commandes synchrone, un seul
processus de passerelle de confiance et un seul groupe TLS prévu. Chaque
`request` remplace la réponse précédente et conserve au plus une trame de
512 octets, son heure de départ locale et un jeton opaque. Le numéro augmente
strictement même si la remise échoue. L’heure du moteur ne doit pas reculer.
Le témoin vérifie l’adresse demandée, la taille, le format et les compteurs.

`take` consume le jeton avant de relire `CLUSTER STATUS` sur la même liaison.
Le retour exige le groupe prévu, une source à jour, la même révision engagée,
le même titulaire, la même génération, le même dernier numéro de lot et autant
de répliques prêtes que de copies annoncées. Les identifiants des processus
locaux de liaison doivent être distincts. Ils ne servent pas d’identités TLS.
L’âge total mesuré sur l’horloge monotone locale doit rester inférieur à
100 ms depuis la demande. La relecture complète doit prendre moins que le
reliquat de bail annoncé diminué de 1 ms pour l’arrondi. Un refus, une
révocation ou une erreur de transport ne donne droit à aucun nouvel essai du
jeton. Sur perte de liaison, appeler `discard` et abandonner le témoin. En
recréer un avec le nouveau processus, sans transférer de réponse.

La lecture finale reflète les pertes déjà détectées par Rust. Elle ne rend pas
une éventuelle transmission ultérieure atomique. Chaque lot du banc porte
uniquement l’univers 1. La concurrence entre plusieurs passerelles, le
verrouillage d’un périphérique, le maintien ou l’extinction physique après
coupure et les délais d’un réseau de scène restent à qualifier.

## Parcours réel et résultats locaux

Le spectacle synthétique combine deux séquences sur un DIM16. Chaque remise
vérifie aussi les 510 octets nuls qui suivent les deux octets de niveau.
Le test retarde volontairement la consommation de réponses positives du
moteur. Il ne simule pas une réponse TLS forgée.

| Lots | Événement et observation |
| --- | --- |
| 1 | Le titulaire 1 livre 40000 avec trois copies. Rust refuse le doublon. |
| 2, 3 | La perte du 1 laisse deux répliques. Rust refuse 3. Le 2 est élu, le témoin écarte la réponse 2 de l’ancien titulaire. |
| 4 | Le 1 ne peut plus prolonger le bail ni tout arrêter. Le 2 avance sur la cue suivante et livre 20000 avec deux copies. |
| 5 à 7 | La perte du 3 laisse une seule réplique. Le témoin abandonne 5. Rust refuse 6, l’élection, le renouvellement et 7. |
| 8 à 10 | Les retours successifs des 1 et 3 ne réactivent aucun bail. Rust refuse 8. Élu, le 3 livre 20000 puis 2700 après arrêt de la première séquence. |
| 11, 12 | Le 3 renonce puis est réélu. Même titulaire, même dernier lot et même révision, nouvelle génération. Le témoin écarte 11. Rust refuse 12 avec l’ancienne génération puis accepte 12 avec la nouvelle à 2700. |
| 13, 14 | Après 550 ms sans renouvellement, trois répliques restent prêtes et le bail est échu. Le témoin abandonne 13, Rust refuse 14. Dernier lot accordé 13, dernier livré 12. |

Avec le binaire de version release dans `target/release`, Python 3 et les
outils TLS du [banc de nœuds](noeuds.md), depuis la racine du laboratoire
privé, exécuter les commandes suivantes.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp"
python3 -I -B -S -W error tests/frame_witness_cases.py
python3 -I -B -S -W error tests/frame_output.py
python3 -I -B -S -W error tests/node_gateway.py
python3 -I -B -S -W error tests/reprise_machines.py
```

Les six tests unitaires utilisent des réponses synthétiques et une horloge
injectée pour isoler les seuils, les erreurs de format, les révocations et
l’ordre. Les trois autres parcours ont réussi avec les processus réels sur
127.0.0.1. Le nouveau scénario ferme puis rouvre deux serveurs TLS. La suite
observée est `OK témoin interne, lots 1 4 9 10 12, niveaux 40000 20000 20000 2700 2700`.

## Variante réservée aux quatre invités jetables

Conserver les marqueurs, les identités séparées, les trois liaisons privées et
les gardes de `tests/machine_nodes.py` du banc existant. Inclure dans l’image
les modules habituels du banc et les nouveaux fichiers `tests/frame_output.py`
et `tools/frame_witness.py`. Dans les invités seulement, lancer
`python3 -B -u tests/machine_nodes.py --temoin` sur les rôles 1, 2 et 3 puis,
après leurs trois annonces `REPLICA READY`, sur le rôle 0. Ce dernier coupe et
rétablit ses liens virtuels 1 et 3. Exiger la même série livrée, les comptes
de sessions 2, 1, 2 et quatre sorties réussies. Les parcours sans option et
`--reprise` restent séparés. La reproduction locale ne valide pas les invités.
