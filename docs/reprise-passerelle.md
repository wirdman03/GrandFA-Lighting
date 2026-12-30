# Reprendre une répétition après la perte de la passerelle

**Après une coupure, repartir à l’arrêt depuis un spectacle vérifié.** Les [trois récepteurs TLS](noeuds.md) peuvent rester à l’écoute. Chaque liaison perdue met fin à sa réplique passive et à son état de lecture. Aucun récepteur ne devient passerelle. Lancer une nouvelle répétition demande trois nouvelles sessions vierges et une nouvelle élection.

## Conduite à tenir

1. Suspendre le suivi de la répétition, écarter les commandes en attente et conserver les fichiers du spectacle. Une réponse absente à une édition, à un `GO` ou à une publication laisse le résultat incertain. Éviter toute répétition automatique de cet ordre.
2. Relancer la passerelle avec les trois associations prévues. Vérifier l’identité du groupe et `CLUSTER STATUS`. Au démarrage, `active=false`, `ready=0`, `owner=-` et `serial=-`. Aucune connexion aux récepteurs n’est ouverte à ce stade.
3. Examiner les [sauvegardes](stockage.md) disponibles et charger volontairement la bonne version. Le banc utilise `LOAD` sur le dernier `SAVE` confirmé. Relire les éléments réellement modifiés, notamment les adresses du patch. Si le résultat reste incertain, garder la répétition arrêtée.
4. Demander `CLUSTER START TLS` suivi du groupe complet. Vérifier `ready=3`, `current=true`, `source` égal à `primary`, `owner=-` et `output=INTERNAL`. Si un récepteur est encore occupé, attendre la fermeture de sa session précédente et vérifier son état. Ne jamais forcer sa prise de contrôle.
5. Désigner explicitement un titulaire et utiliser la génération entière rendue par `CLUSTER ELECT`. Vérifier l’état initial avant de donner un ordre de lecture. Dans le banc, la première trame de contrôle est à zéro. Un spectacle comportant des valeurs par défaut peut présenter d’autres niveaux à l’arrêt.

Une remise en route crée une nouvelle [répétition](cluster.md). Le ralliement `CLUSTER JOIN` sert à remettre une copie à jour **tant que la même passerelle et son historique existent**. Une nouvelle passerelle ne reconstitue ni le fondu en cours, ni les commandes volatiles de l’ancienne répétition.

## Où l’édition peut-elle se perdre ?

Le pupitre modifie son journal avec une révision attendue. La commande `SAVE` conserve le spectacle sur le disque du poste. La commande `CLUSTER SYNC` publie en mémoire l’état courant vers les répliques. Ces trois opérations ont des confirmations distinctes.

| Dernière étape attestée | Conséquence |
|---|---|
| Refus explicite `PATCHEDIT` pour révision périmée | La modification n’a pas été effectuée. Relire la révision et l’état avant toute nouvelle décision. |
| Édition acceptée | Le bail est retiré. La source de la répétition reste en retard. Les nouvelles élections, lectures et trames sont refusées jusqu’à synchronisation. |
| `PREPARE` validé par les répliques, dernier fragment des trois retours retenu | Les répliques ont préparé les octets. La passerelle n’a pu valider aucune de ces voix. |
| `COMMIT` appliqué par les trois répliques, acquittements retenus | La majorité a été obtenue en mémoire. L’opérateur n’a reçu aucun résultat de `SYNC`. |
| Nouveau processus | La reprise se fait à partir du journal choisi sur disque. Les deux dernières situations sont indiscernables pour le pupitre s’il n’a reçu aucune réponse. |

Même après un `COMMIT` appliqué partout, seule une version sauvegardée ou récupérée peut être rechargée. Le vote seul ne crée pas de sauvegarde. Si la [conservation sur une réplique](copies-noeud.md) était activée, étudier aussi son journal et la version précédente avant de choisir le spectacle de redémarrage. Le nombre de lignes du journal, la révision locale `primary`, la source copiée `source` et le numéro de publication `commit` ont des sens distincts. Un `LOAD` dans un moteur neuf donne ici `primary=1`, même avec neuf ordres enregistrés. Le nouveau `START` donne `source=1` et `commit=1` sur les trois répliques. Pour comparer le contenu au-delà d’un redémarrage, vérifier le journal et les niveaux au lieu de se fier au numéro seul.

## Générations et doublons

Sur une passerelle configurée avec `--journal-links`, l’entier non signé `generation` garde son format décimal sur 64 bits. Lors du démarrage du moteur, les 48 bits de poids fort viennent du générateur du système (`getentropy` sur macOS et Linux, `BCryptGenRandom` sur Windows). Le préfixe nul ou un échec du générateur font refuser ce lancement. L’identifiant est produit par le moteur lui-même, y compris avec exactement les mêmes arguments, sans écrire dans la configuration ou le spectacle. Il est public. L’authentification des pairs repose toujours sur les [liaisons TLS](liaison-noeud.md).

Les 16 bits de poids faible comptent les élections réussies de 1 à 65 535. Au plafond, toute élection supplémentaire est refusée jusqu’au redémarrage du moteur. `STOP` puis `START` dans le même processus conservent ce compteur et le dernier numéro de lot. Un changement de processus génère un autre préfixe et remet les lots à zéro, avec `serial=-` avant la première trame. L’ordre numérique de deux générations de processus différents est sans signification. Avec des tirages indépendants et uniformes, la collision entre deux préfixes non nuls reste possible, avec une probabilité de 1 / (2⁴⁸ − 1) par paire. Ce mécanisme ne fournit aucune unicité durable.

Un ancien `EXEC`, `RENEW`, `RESIGN` ou `FRAME` est refusé dès que la génération diffère, même si le même titulaire a été élu. Le numéro de lot protège `FRAME` contre une seconde restitution dans le même processus. Deux `EXEC` valides sur le bail courant restent deux commandes. Les révisions d’édition sont locales à l’instance. Ne jamais renvoyer une ancienne file d’ordres après reconnexion. Le mode de répétition local sans TLS conserve sa numérotation déterministe.

## Vérification isolée

Depuis la racine du projet, avec Rust, Python et OpenSSL disponibles localement, le banc utilise un répertoire jetable sous `.tmp`.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked --bin lanterne cluster::
cargo test --offline --locked --test quorum --test journal_node
cargo build --offline --locked --release
python3 -I -B -S -W error tests/gateway_recovery.py
```

Le test de reprise limite les écoutes à `127.0.0.1` sur des ports attribués par le système. Les trois paires de certificats sont jetables. Il vérifie aussi le refus d’une passerelle concurrente. Une barrière dans les récepteurs d’essai retient le dernier fragment d’une réponse validée sur chaque liaison. Seul le processus Rust de la première passerelle est interrompu à cet instant. Le banc vérifie la fermeture des trois anciens enfants et l’absence de réponse à `SYNC`. Il conserve les mêmes récepteurs et les mêmes arguments pour le redémarrage.

Le spectacle programme deux gradateurs 16 bits. Un seul `MOVESET` permute les adresses. Les traces complètes des trois répliques doivent être identiques, du premier `STATUS` vierge aux octets du journal, aux révisions et aux dates des lectures et trames. Après la reprise, un seul `GO` est admis par réplique. Le banc compare les 512 octets de chaque trame et refuse tout lot présenté une deuxième fois.

| Interruption | Journal choisi par `LOAD` | Quatre premiers octets après le nouveau `GO` |
|---|---|---|
| `PREPARE` après sauvegarde | 9 ordres, permutation incluse une fois | `AB CD 12 34` |
| `COMMIT` après sauvegarde | 9 ordres, permutation incluse une fois | `AB CD 12 34` |
| `COMMIT` sans sauvegarde de la permutation | 8 ordres, état précédent | `12 34 AB CD` |

Un dernier cycle `STOP`, `START` et élection dans le même processus vérifie la conservation du dernier lot, le changement de génération et l’absence de toute lecture ou trame implicite. La restitution testée est interne au laboratoire. L’essai ne traite ni la perte du disque, ni la succession automatique de passerelles, ni le basculement d’une sortie physique.

## Changement de titulaire pendant une trame

Avant d’accepter un lot, la passerelle vérifie à la fois qui en a la charge et à quel instant il a été calculé. Même si les 512 octets coïncident, une copie qui répond avec l’heure du lot précédent ne confirme pas la nouvelle présentation. Un lot refusé avant validation reste disponible pour le prochain titulaire. Ce comportement s’applique au témoin interne.

Avec le moteur compilé en mode release et un dossier `.tmp`, lancer `python3 -I -S -B -W error tests/gateway_handoff.py`. Le scénario utilise la passerelle et trois processus de réplique. Des tubes privés relient les processus à la place des liaisons TLS. Une file d’ordres représente deux opérateurs. Aucun port n’est ouvert.

- Le titulaire 1 fournit l’ancienne réponse, avec la bonne intensité. Les deux candidatures sont déjà dans la file. Seul le 2 prend la main. Il présente le lot 42 et le 1 revient sans reprendre le contrôle.
- Après retrait du 3, le titulaire 2 perd le dernier octet de sa réponse. Avec une seule voix, toute élection échoue. Après retour du 2, le 1 peut de nouveau être élu et présenter le lot 43. Le test relit la cue maintenue, sa vitesse, les commandes périmées et les valeurs fines sur les canaux 1 et 512.
- Le remplacement du processus impose une nouvelle vérification du journal et un départ volontaire. Les anciens identifiants n’autorisent ni présentation ni commande.

### Retour du troisième poste après expiration

Un poste qui finit de se synchroniser peut voter. Ce retour ne renouvelle pas le droit d’émettre. Le scénario rapide exige que les deux retours aboutissent dans le bail courant. Il mesure la durée de chaque `JOIN` et le temps restant avant et après.

Le scénario retardé renouvelle le droit du 1, puis impose au relais du 3 une attente de 580 ms. Cette attente dépasse les 500 ms du bail et reste dans la fenêtre de connexion. La passerelle reçoit en une écriture le renouvellement, le retour de la copie, trois commandes de l’ancien titulaire, un état et deux candidatures. Après rattrapage, les trois copies sont prêtes mais aucune ne possède le droit d’émettre. La présentation, l’arrêt et le renouvellement périmés doivent être refusés. Le 3 peut ensuite être élu une seule fois, conserve la cue maintenue à 157 % et présente le lot 43 en entier. Le lot 42 déjà rendu reste interdit. Les trois copies doivent annoncer les mêmes 512 octets et le même instant.

Le test Rust `cargo test --locked --offline --test gateway_boundary` traite séparément la reprise depuis un point de contrôle de confiance. Pour 499, 500 et 501 ms de bail écoulé et pour une trame âgée de 1, 99 ou 100 ms, il essaie les 120 ordres de présentation, renouvellement, coupure et double candidature possibles au même instant. Il compare la décision et le titulaire après chaque événement, puis les droits après le retour du 1 et le redémarrage. Sur 1 080 combinaisons, seules les 120 présentations encore fraîches qui précèdent la coupure avant expiration sont admises. Cette horloge simulée ne mesure pas le temps de propagation entre machines.
