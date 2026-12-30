# Perte du processus passerelle sur quatre machines jetables

Ce parcours complète [le banc de partitions](noeuds.md) et la
[reprise depuis une sauvegarde](reprise-passerelle.md). Le rôle 0 perd
brutalement le processus Rust de la passerelle. Son système, son répertoire de
spectacle temporaire et les trois autres machines restent en fonctionnement.
Chaque invité possède sa pile TCP et son horloge. Le banc ne compare pas les
horloges locales. Il vérifie les horodatages transmis par la passerelle.

Le [témoin de sortie](temoin-sortie.md) exerce un autre incident sur les mêmes rôles. Une approbation reçue peut devenir périmée pendant que le consommateur attend. Ce parcours relit le bail et les participants juste avant chaque remise.

## Préparer les quatre invités

Reprendre les images sans disque, marqueurs de rôle, cartes virtio, associations
TLS privées et trois chemins isolés décrits dans [la relève sur quatre
machines](noeuds.md#relève-sur-quatre-machines-virtuelles). Aucun pont, montage
partagé, accès Internet ou périphérique de scène. Inclure dans chaque image le
moteur, les outils et ces quatre fichiers de la même version sous `/app/tests` :

- `node_gateway.py` et `machine_nodes.py`
- `gateway_recovery.py` et `reprise_machines.py`

Dans les invités uniquement, lancer le parcours optionnel avec les assertions
Python actives. Démarrer le rôle 0 après les trois messages `REPLICA READY`.

~~~sh
cd /app
LANTERNE_MACHINES=peers-disposable python3 -B -u tests/machine_nodes.py --reprise
~~~

Sans option, le scénario de partitions reste indépendant et les deux nouveaux
imports ne sont pas nécessaires. Ne pas mélanger les deux parcours dans une
même série de quatre invités.

## Critères de réussite

1. Créer deux gradateurs, sauvegarder les huit ordres initiaux, permuter leurs
   adresses et sauvegarder la révision 9. Contrôler les deux fichiers octet par
   octet, en-tête et CRC32 compris. Revenir au patch initial par une édition
   inverse non sauvegardée. La révision 10 est publiée sur les trois répliques.
2. Élire le rôle 1, lancer la cue et valider les 512 octets du lot 7 commençant
   par `12 34 AB CD`. Vérifier le titulaire et le temps de bail restant, puis
   envoyer `SIGKILL` au seul processus Rust enfant de ce test. Exiger le code
   de terminaison correspondant et la fin de son flux, sans STOP ni démission.
3. Vérifier de nouveau les deux journaux. Un moteur neuf avec les mêmes
   associations doit être inactif, sans titulaire ni numéro de lot. Demander
   `LOAD` puis explicitement `START TLS`. Les trois répliques doivent présenter
   des sessions vierges puis le contenu du dernier SAVE, sans ordre de lecture.
4. Réélire volontairement le rôle 1 pour isoler l’effet du changement de
   génération à numéro de titulaire identique. Rejeter les anciens `FRAME`,
   `EXEC`, `RENEW` et `RESIGN`. Vérifier que ces refus n’ont consommé aucun lot,
   changé le titulaire ni ajouté d’ordre. Faire démissionner le rôle 1 avec
   le nouveau bail, puis élire le rôle 2. Écarter l’ancien titulaire, même
   lorsqu’il présente la génération courante du rôle 2.
5. Contrôler une trame entièrement noire, puis un unique GO du rôle 2 et une
   trame commençant par `AB CD 12 34`, le reste à zéro. Refuser la répétition
   du lot. Vérifier les journaux une dernière fois. Chaque serveur doit
   compter deux enfants terminés normalement et valider toutes leurs réponses,
   dont les deux journaux publiés, les confirmations d’élection à l’arrêt et
   les trois trames. Exiger la réussite des quatre invités.

## Vérification locale et limites

Avec un moteur privé sous `target/release/lanterne`, ces deux tests utilisent
uniquement des ports éphémères sur `127.0.0.1` et des associations temporaires.

~~~sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp"
python3 -I -B -S -W error tests/reprise_machines.py
python3 -I -B -S -W error tests/gateway_recovery.py
~~~

La boucle locale vérifie la logique de reprise. Elle ne qualifie pas les
quatre VM. La panne du parcours distribué survient après un engagement et
une trame confirmés. Les interruptions pendant PREPARE ou COMMIT restent
couvertes par le deuxième test local, avec une barrière commune aux trois
récepteurs. Aucune conclusion sur une coupure électrique, une perte de disque
ou un transfert automatique des sorties physiques.
