# Retour d’un nœud pendant la répétition

**Avant de compter une voix de retour, la passerelle vérifie les ordres rejoués, les départs automatiques signalés et les horloges des séquences actives.** Une image DMX figée peut être identique à 157 % et à 158 %. La différence devient visible à la reprise. Deux départs successifs d’une cue statique peuvent eux aussi donner les mêmes 512 octets.

Cette fonction concerne la [répétition à trois processus](cluster.md), avec ses copies locales ou ses [liaisons TLS](noeuds.md). Toutes les commandes de ce guide restent dans le circuit de répétition. L’indication `output=INTERNAL` identifie ce circuit.

## Quand une réplique revient

1. Lire `CLUSTER STATUS`. Vérifier la révision courante avec `current=true`, les copies à jour dans `ready`, le titulaire dans `owner` et la génération dans `generation`. Avec une seule voix, le bail est retiré. Aucune présentation de trame ni nouvelle élection n’est possible.
2. Sans titulaire actif, rallier le numéro absent avec `CLUSTER JOIN 3`, par exemple. Si la conduite est en cours, utiliser **Rallier** dans la fenêtre du titulaire ou la procédure ci-dessous. Une nouvelle connexion prend la place de l’ancienne. La passerelle rejoue les publications engagées et les commandes acceptées dans leur ordre d’origine, avec leurs dates d’origine.
3. Relire le statut après le retour. Si le spectacle a changé, publier la nouvelle version avec `CLUSTER SYNC` une fois la majorité disponible. Un retour ne crée et ne prolonge aucun bail. Si le titulaire a perdu son autorité, il faut élire explicitement un titulaire à jour avec `CLUSTER ELECT n`. Un nœud redevenu titulaire reçoit une autre génération.
4. Vérifier la [pause et la vitesse](vitesse-repetition.md) avec `CLUSTER RATEVIEW titulaire génération séquence requête`. Comparer la cue, le temps écoulé, sa fraction et le taux. Reprendre une pause uniquement sur décision de l’opérateur avec `CLUSTER EXEC titulaire génération HOLDSEQ séquence OFF jeton`, en utilisant le jeton frais. Demander le prochain lot avec un numéro strictement supérieur au dernier `serial`.
5. Si la réponse indique « rattrapage incomplet, copie retirée », consulter le statut. La copie n’a pas été admise. Vérifier sa version, son état et le délai de transfert avant une nouvelle tentative. Les autres voix ne récupèrent pas un bail déjà perdu.

## Rallier sans interrompre le titulaire

Le [pupitre](cluster-ui.md) continue de demander le renouvellement toutes les 200 ms et, si le suivi est actif, les trames à 5 Hz. Le bail reste limité à 500 ms. Un démarrage de processus qui prend une seconde peut donc réussir sans interrompre le suivi. Une liaison qui ne permet plus les renouvellements fait perdre le bail.

Avec le titulaire 1, la génération 9 et le poste 3 à rejoindre, la première commande est `CLUSTER RALLY 3 1 9 0`. Chaque réponse commence par `OK CLUSTER RALLY poste ticketReçu ticketSuivant étape` puis reprend tous les champs de `STATUS`. Vérifier les identifiants et l’état des deux copies présentes. Pour continuer, remplacer le dernier argument par le ticket suivant. Par exemple, après le préfixe `OK CLUSTER RALLY 3 0 17 CONNECT`, envoyer `CLUSTER RALLY 3 1 9 17`. Une réponse terminale porte 0 en ticket suivant. Le 0 de départ ouvre une nouvelle tentative.

| Étape | Condition | Action |
|---|---|---|
| `CONNECT` | Processus privé lancé, contrôle de la nouvelle connexion | Interroger à nouveau avec le ticket suivant. |
| `REPLAY` | Relecture des publications et ordres, puis des ajouts reçus en cours de route | Continuer la conduite et les interrogations. |
| `READY` | Historique à jour et dernière relecture validée | Vérifier la présence de la troisième voix. |
| `FAILED` | Réponse inexacte, incomplète ou trop tardive | Contrôler les deux voix restantes avant un nouvel essai. |

Un ticket n’est accepté qu’une fois pour la même tentative, le même poste, le même titulaire et la même génération. Renvoyer `RENEW` reste indispensable. Un relevé `RALLY` ne prolonge jamais le bail. Un poste en préparation reste en dehors des envois de la majorité, des votes et des numéros de trame. Le retrait d’un poste, une édition qui retire le bail, un changement de titulaire ou l’arrêt de la répétition invalide la tentative.

La connexion dispose de six secondes pour prouver un état vierge. Dès l’ouverture de la relecture, le budget de deux secondes couvre la préparation locale, tous les compléments d’historique, les contrôles du journal, des niveaux et des horloges et la dernière interrogation. Les ajouts reprennent exactement au premier ordre non relu, en conservant les pages partielles et l’index des départs automatiques. Un reçu arrivé à temps mais consulté après la limite ne rend pas la voix éligible. La commande synchrone `JOIN` garde son comportement antérieur.

## Limites de la restitution

Un accusé `EXEC` du [processus passif](journal-node.md) reprend les numéros de publication et la date. Il ne contient pas la vitesse obtenue ni l’ordre de lancement. Auparavant, une copie qui reconstituait un mauvais taux pouvait confirmer les mêmes accusés et le même `STATUS`. Dans le cas reproduit avec une faute simulée, cette copie redevenait éligible et présentait la même trame pendant la pause. Seule une consultation ultérieure de la vitesse détectait l’écart.

Après le rejeu, la passerelle demande à la copie les horloges de toutes les séquences actives de la référence, dans l’ordre des numéros. La date retenue est celle de la dernière opération de lecture consignée, même lorsque le ralliement prend du temps. Chaque réponse doit correspondre en entier, y compris la cue, l’ordre de départ, la génération qui porte l’état de pause, le taux, les centièmes de milliseconde et les temps restants. Le statut final doit toujours confirmer le bon instantané, l’absence de préparation en attente et l’horloge du rejeu.

Ces comparaisons ne font pas avancer FOLLOW, ne donnent aucun jeton de geste et ne consomment aucun numéro de trame. Elles partagent avec l’historique la même enveloppe de transfert de deux secondes. La connexion TLS initiale conserve son contrôle distinct. Les sondes de conduite gardent leur délai de 40 ms et l’âge limite des trames reste de 100 ms. Un rattrapage lent peut laisser expirer un bail de 500 ms.

## Lecture des grandes listes

Jusqu’à seize séquences actives, chaque horloge fait l’objet d’une lecture interne `RATEVIEW`. À partir de dix-sept, la passerelle envoie les numéros explicitement par pages de seize avec `RATEPAGE 1`. La dernière page contient tous les numéros restants, même s’il n’en reste qu’un. Le nombre de vérifications demeure le même. Un seul aller-retour suffit pour une page.

Exemple de dernière page pour deux séquences, à la révision 2, tentative 4, au curseur de 900 ms.

~~~text
RATEPAGE 1 2 4 900 7 65535
OK RATEPAGE 1 2 4 900 7@3@1@0@100@25@0@75@- 65535@1@2@3@157@10@50@20@45
~~~

La réponse reprend la version, la révision, la tentative, la date et une ligne compacte par numéro demandé. Chaque ligne reprend le numéro de séquence suivi des huit champs de `RATEVIEW` séparés par `@`. Dans cet exemple, la cue 1 de la séquence 65 535 est en pause (génération impaire) à 157 %. Le temps local écoulé vaut 10,50 ms, la transition restante 20 ms et le délai jusqu’à la prochaine cue 45 ms. Le tiret en dernière position signale l’absence de FOLLOW.

Chaque page attend de 1 à 16 numéros de 1 à 65 535, strictement croissants. Les nombres doivent être en décimal, sans signe ni zéro initial superflu. Une publication ou un curseur différent, une préparation en cours, une séquence absente, un doublon, un changement d’ordre ou un seul champ différent entraîne le refus de toute la copie. La réponse entière tient dans la limite de 4 096 octets, y compris avec les compteurs maximaux.

## Départs terminés et séquences supplémentaires

Après les horloges et avant le statut final, la passerelle exige une réponse exacte à la lecture interne versionnée `PLAYMARK 1`. Exemple pour la révision 2, la tentative 4 et le curseur de lecture à 900 ms.

~~~text
PLAYMARK 1 2 4 900
OK PLAYMARK 1 2 4 900 3 1
~~~

Le moteur a consommé trois départs et garde une séquence active. Un redépart de la même cue ou un FOLLOW réussi incrémente le premier nombre. Une pause et un changement de vitesse n’en consomment aucun. L’arrêt retire la lecture courante du deuxième nombre et conserve le premier. Le marqueur reste obligatoire quand la référence n’a plus aucune lecture active.

Les deux comptages complètent les horloges individuelles. Une copie qui restitue toutes les lectures attendues et en détient une de plus échoue sur le nombre de séquences. Un unique GO supplémentaire déjà terminé, ou un départ manquant, échoue sur le total. Les compteurs seuls laissent passer deux erreurs qui se compensent et un changement de fader masqué. La lecture des ordres ci-dessous complète ces contrôles. La comparaison des trames et la [majorité](quorum.md) restent nécessaires à chaque présentation.

Cette requête de la [réplique passive](journal-node.md) ne change ni son horloge ni son journal. La publication doit être engagée, sans préparation en cours et avec le curseur exact. La version est le chiffre `1`. Révision, tentative, curseur et total sont des entiers décimaux de 0 à 2⁶⁴ − 1. Le nombre de lectures actives reste au plus égal au total et à 65 535. Les champs numériques de cette extension sont sans signe ni zéro initial superflu.

## Ordres de lecture et prises de fader

- La copie remplace un départ `GO 9:2` et un relâchement par un relâchement et un départ `GO 9:1`. La séquence 9 est ensuite arrêtée et relancée normalement. Les deux copies ont consommé trois départs et gardent deux lectures actives aux mêmes temps. La nouvelle vérification les distingue dès la première page.
- Une séquence à 50 000 masque une seconde séquence dont le fader est à 12 000, rejoué à 12 001 sur une copie. L’ancienne passerelle acceptait le retour et les trois copies annonçaient 50 000. À l’arrêt de la première séquence, la majorité gardait 12 000 et la copie erronée donnait 12 001. La passerelle vérifie désormais le niveau demandé et la prise du fader avant de rendre la voix.

Pendant `JOIN`, la passerelle lit chaque groupe de huit `EXEC` ou `TICK` acceptés, avant qu’un neuvième puisse effacer le premier. La réplique ne conserve que la page en cours. La dernière lecture est obligatoire après `PLAYMARK` et avant le statut, y compris sans aucun ordre. Les publications ordinaires `PREPARE` et `COMMIT` gardent la continuité du compte. Une synchronisation froide `SYNC` du protocole passif recommence à zéro. Le `CLUSTER SYNC` du pupitre reste une publication par préparation et engagement.

~~~text
ORDERPAGE 1 2 4 900
OK ORDERPAGE 1 2 4 900 3 EXEC@2@4@700@GO@9:1@9:1 EXEC@2@4@750@EXEC@1@MOVE@65535@C1 TICK@2@4@900@1
~~~

La requête porte la version 1, la révision engagée, l’identifiant de tentative et le curseur exact en millisecondes. La réponse les reprend puis fournit le nombre total d’ordres acceptés et la page courante, dans l’ordre d’exécution. Chaque ligne de la page porte le verbe, sa propre publication et sa date. Les arguments de `EXEC` sont les mots autorisés effectivement acceptés sur le canal de répétition. S’y ajoute un seul résultat.

- `9:1` désigne une séquence et sa cue au départ effectif, y compris pour `NEXT`, `BACK` ou un exécuteur.
- `C1` signifie que le mouvement a pris le fader. `C0` signale un mouvement sans prise.
- `-` indique l’absence de prise ou de départ signalé.
- Pour `TICK`, le dernier nombre indique combien de départs automatiques le moteur a signalés pendant ce pas.

La passerelle compare les mots et leur ordre exacts, même pour deux événements au même instant. Les mots d’un ordre occupent au plus 400 octets avec leurs séparateurs. Les compteurs et les champs de requête utilisent la même syntaxe décimale que `PLAYMARK`. Un refus de commande ne consomme aucune place dans la page.

### Départs automatiques entre deux ordres

Juste après chaque `TICK` ayant produit des départs, la passerelle compare les couples séquence et cue dans leur ordre d’émission. Elle le fait avant de rejouer une commande ultérieure, même si celle-ci va arrêter toutes les séquences.

~~~text
AUTOPAGE 1 2 4 900 0
OK AUTOPAGE 1 2 4 900 0 3 1 9:2
~~~

Le dernier champ de la requête est le rang initial à partir de zéro, par multiples de 256. Les deux nombres après l’écho sont le rang cumulé du `TICK` parmi tous les ordres et la taille totale de sa liste. Ici, le troisième ordre a déclenché uniquement la cue 2 de la séquence 9. La liste porte sur le dernier pas, jusqu’à 65 535 destinations. La réplique oublie ces destinations dès l’ordre de lecture suivant, une présentation `FRAME` ou un nouvel engagement. La lecture ne déclenche aucun nouveau départ. L’ordre des repères de frise, y compris sur la dernière page incomplète, compte autant que celui des FOLLOW.

### Portée du contrôle

Les modalités de vote restent identiques. Une seule réponse absente, en retard, incohérente ou non comprise retire la copie candidate. Les autres copies et l’historique accepté restent en place. Un bail peut toujours arriver à échéance pendant le retour. Le délai commun de deux secondes inclut la préparation des contrôles et leur transfert, après la connexion initiale. Chaque réponse reste dans les 4 096 octets, saut de ligne compris.

La passerelle réserve au plus 4 194 304 couples séquence et cue aux départs automatiques d’une même répétition, soit 16 Mio de données utiles supplémentaires. Si le plafond est dépassé, la répétition en cours continue. Tout nouveau ralliement échoue jusqu’à un arrêt explicite de la répétition et à son redémarrage. Ces contrôles ne redemandent aucun journal de spectacle et ne contiennent ni nom de cue, ni cible vidéo, ni clé de liaison. Le détail du désaccord reste hors des diagnostics du pupitre.

Ces lectures comparent les ordres de la réplique à l’historique de la passerelle. Elles vérifient les départs signalés par le moteur, les temps et les prises, sans certifier l’intégralité de sa mémoire. Une erreur commune de calcul, un changement interne sans ordre, un départ sans piste que le moteur ne signale pas individuellement ou une réponse volontairement fausse peuvent échapper à la comparaison. Le marqueur de départs et les comparaisons de trames conservent leur rôle. Toute sortie physique reste exclue du circuit de répétition.

**Mettre à jour la passerelle, les deux relais de chaque liaison et les répliques avant d’envisager une relève.** Le démarrage à froid, les messages historiques et la vérification des [identités TLS](liaison-noeud.md) sont inchangés. Un démarrage réussi ne garantit donc pas la compatibilité du ralliement. La nouvelle passerelle refuse `JOIN` si un ancien moteur ou relais ne comprend pas `ORDERPAGE 1`, `PLAYMARK 1`, `AUTOPAGE 1` lorsque des départs automatiques sont à vérifier, ou `RATEPAGE 1` au-delà de seize séquences. Elle écarte aussi une réponse absente, périmée, tronquée ou divergente. Elle ne réessaie pas avec un protocole antérieur. Le diagnostic rappelle de vérifier la compatibilité, les lectures et le délai. Une ancienne passerelle continue d’effectuer uniquement les vérifications dont sa version dispose.

La [vérification de la conduite avant une relève](election-contenu.md) ajoute la lecture du contenu engagé et des univers complets à la même position pour `JOIN` et `ELECT`. Elle exige `SHOWCHECK 1` sur les deux relais et les répliques. Une élection requiert aussi la relecture des horloges actives, du marqueur de lecture et de la dernière page d’ordres. Pendant la conduite, chaque page pleine est déjà comparée avant son remplacement.

## Regroupement des ordres de retour

La passerelle réduit le nombre d’allers-retours lors de `JOIN`. Huit `EXEC` successifs d’une même publication peuvent former une page complète. Un paquet `EXECGROUP 1` remplace alors huit transmissions et la lecture intermédiaire `ORDERPAGE 1`. Il reprend les huit enregistrements acceptés dans sa réponse. La dernière lecture `ORDERPAGE 1` reste obligatoire, y compris pour une dernière page de huit ordres. La dernière page est rejouée individuellement si elle termine l’historique.

Le regroupement commence à un rang multiple de huit. Il s’arrête face à un pas d’horloge `TICK`, une publication ou une page incomplète. Dans ces cas, les ordres de la page concernée sont rejoués un par un. Il reste impossible de franchir une telle limite pour remplir un paquet. Les ordres émis par l’opérateur pendant la répétition gardent leur accusé individuel. Les contrôles des départs automatiques, des horloges, des compteurs et du dernier statut sont inchangés.

### Format et limites

Une requête contient la version, la révision engagée, le numéro de tentative, le compte cumulé avant la page et huit ordres de lecture. Chaque ordre commence par sa date en millisecondes. Les mots sont séparés par `@`. La réponse contient le même préfixe, le compte cumulé après la page puis les huit enregistrements de lecture au format `ORDERPAGE`, dans leur ordre d’exécution.

~~~text
EXECGROUP 1 2 4 8 100@GO@1 100@GO@2 100@GO@3 100@GO@4 101@GO@5 101@GO@6 101@GO@7 102@GO@8
OK EXECGROUP 1 2 4 8 16 EXEC@2@4@100@GO@1@1:1 EXEC@2@4@100@GO@2@1:2 EXEC@2@4@100@GO@3@1:3 EXEC@2@4@100@GO@4@1:4 EXEC@2@4@101@GO@5@1:5 EXEC@2@4@101@GO@6@1:6 EXEC@2@4@101@GO@7@1:7 EXEC@2@4@102@GO@8@1:8
~~~

Le moteur exige une publication active sans préparation en cours, le compte exact déjà atteint et des dates non décroissantes depuis le curseur local. Les horodatages égaux restent autorisés. Les compteurs de l’enveloppe sont des entiers décimaux sans signe ni zéro superflu. Les arguments des ordres conservent la syntaxe historique et leurs zéros initiaux. Chacun tient dans les 400 octets de la version précédente, séparateurs compris. Les limites calculées pour huit ordres et les entiers les plus longs sont de 3 451 octets à l’aller et 3 947 au retour, saut de ligne compris. L’en-tête reste limité à 4 096 octets. Chaque relais débite neuf échanges de son budget, y compris pour les réponses de taille réduite.

Les ordres restent appliqués dans l’ordre d’origine sur la copie candidate. En cas d’échec au milieu de la page, cette copie est retirée et son état transitoire abandonné. Aucun vote, nouvelle tentative ou renvoi sous une forme antérieure n’a lieu. Une relève avec ces groupes exige la version compatible de la passerelle, des deux relais et de la réplique. L’ancienne passerelle conserve ses vérifications et ses délais.

### Durée de la relève

Le délai de transfert reste de deux secondes, y compris pour les contrôles. Le bail reste de 500 ms. Une relève correcte qui consomme le reste du bail peut rétablir une voix et laisser le poste sans titulaire. Lire le statut puis élire explicitement un titulaire à jour avant de demander une nouvelle trame. La passerelle ne prolonge pas un bail pendant le retour.

## Départs et publications en conflit

- Avant majorité, une préparation annulée consomme son identifiant. Une autre tentative de même révision reçoit un nouvel identifiant. Une ancienne réponse ou préparation ne peut pas voter à sa place. Seules les publications engagées sont rejouées au retour.
- Après un message « lecture consignée, bail perdu pendant la confirmation », **ne pas renvoyer le GO**. L’ordre est déjà dans l’historique de la passerelle. Chaque nouvelle copie le rejoue une fois en interne. Rallier les copies, élire de nouveau puis vérifier l’état. Deux GO valides envoyés volontairement sur le même bail produiraient deux départs.
- Le retour d’une ancienne copie ne rétablit ni son élection ni ses gestes périmés. La garantie suppose que la passerelle est restée en vie. Pour un arrêt du processus central, consulter la [reprise de passerelle](reprise-passerelle.md).

## Vérification locale

`python3 -I -B -S -W error tests/gateway_rally.py` intercale 25 ordres puis une trame après le début de la relecture. Le test altère le dernier octet du second contrôle, dépasse le délai d’admission malgré les renouvellements, puis met en route une copie retardée de 580 ms. Il vérifie le retour à trois voix, le refus des anciens tickets et la fin de la tentative après retrait, changement de titulaire et arrêt.

`python3 -I -B -S -W error tests/gateway_handoff.py` utilise la relève progressive pendant les lectures et impose aussi une expiration sans renouvellement pendant une ancienne commande synchrone. L’option `--direct` conserve les deux essais nominaux avec `JOIN`. Ces deux programmes fonctionnent sur des tubes privés. L’essai chiffré en boucle locale utilise des processus distincts avec `tests/cluster_rejoin.py`.

Le scénario de retour lance trois copies par tubes puis trois répliques privées sur `127.0.0.1` avec certificats d’essai jetables. Une fois la liaison authentifiée, le banc simule des erreurs dans le canal local vers le processus passif. Il change une vitesse de 157 % à 158 %, puis simule sur une autre tentative un départ supplémentaire de la même cue. Le banc ajoute aussi une séquence à zéro sur la seule copie, ajoute ou retire un départ déjà terminé et simule un relais incompatible puis une perte de réponse. Les réponses proviennent du véritable moteur. Le test vérifie le retrait de chaque copie en désaccord avant vote, les refus de générations périmées, le retour du troisième nœud, une reprise à 231 %, les 512 octets sur deux univers et l’absence de déclenchement vidéo.

Un autre contrôle retarde la réponse d’un nœud de 550 ms en pleine vérification d’une page de lectures. Les trois copies sont alors d’accord, mais le bail de 500 ms a expiré. Le test exige l’absence de titulaire et un temps restant nul. Aucun renouvellement, envoi de trame ou ancien geste ne doit être accepté. Après une nouvelle élection, la pause, la vitesse et les 512 octets concordent et la numérotation des trames reprend.

Une préparation annulée est ensuite représentée avec son ancien identifiant. Le test exige son refus, puis la publication avec un identifiant neuf. Il perd les trois accusés après acceptation d’un GO et vérifie le nombre d’ordres et l’identité de ce départ sur chacune des trois répliques reconstituées. Enfin, sur 33 séquences, il altère uniquement la dernière, vérifie le refus après deux pages conformes et une page divergente d’une ligne, puis vérifie le retour avec les trois pages correctes.

Le scénario des ordres simule les deux écarts décrits plus haut, y compris avant la perte du premier groupe de huit. Il vérifie également le refus de la dernière page divergente, d’un retour vide sans contrôle, d’un FOLLOW différent juste avant un arrêt général et d’une cible différente au dernier rang d’une frise de 257 départs. Le test déterministe couvre les dates, la résolution des cibles, les deux prises possibles, les bornes des compteurs et les nouvelles publications.

Depuis la racine du projet, avec Rust, Python et OpenSSL déjà disponibles.

~~~sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --locked --offline -j2 --bin lanterne cluster::
cargo test --locked --offline -j2 --test cluster_groups --test cluster_orders --test cluster_rate --test journal_node --test quorum --test sequence_rate --test sequence_hold
cargo build --locked --offline -j2 --release --bin lanterne
python3 -B -W error tests/node_transport.py
python3 -I -B -S -W error tests/cluster_orders.py
python3 -I -B -S -W error tests/cluster_groups.py
python3 -I -B -S -W error tests/cluster_rejoin.py
python3 -I -B -S -W error tests/cluster_rejoin.py --scale 512
python3 -I -B -S -W error tests/cluster_rejoin.py --scale 2048
~~~

L’option `--scale N` accepte de 2 à 2 048 séquences, dont la dernière porte le numéro 65 535. Elle rend le bail avant le ralliement, vérifie que le nombre d’ordres et le dernier lot n’ont pas changé, élit le nœud revenu puis compare le niveau figé. La durée affichée inclut l’ouverture et la vérification de la copie sur le poste d’essai. Elle ne prédit pas le temps de reprise sur un réseau de spectacle.

À 2 048 séquences, le test rejoue plus de 2 048 ordres puis contrôle les horloges en 128 lectures groupées. Dans ce scénario, 256 échanges `EXECGROUP` permettent de vérifier les 2 048 départs. Les trois ordres suivants restent individuels et font l’objet de la dernière lecture `ORDERPAGE` après le marqueur et avant le statut final. Auparavant, sur un Mac sous charge, la limite de transfert a été atteinte après 1 958 des 2 048 lectures individuelles. Le regroupement réduit les échanges. Les commandes enregistrées sont toujours rejouées dans leur ordre d’origine. Mesurer sur les postes prévus. Un dépassement du délai retire la copie et ne doit jamais être traité comme un vote.

Pour vérifier les regroupements avec un bail en cours, lancer `python3 -I -B -S -W error tests/cluster_groups.py --scale 2048`. Les trois retours mesurés emploient le même historique initial et une trame de plus après chaque retour. Le test vérifie les comptes, le maintien du taux à 157 %, les octets et le refus des anciennes générations. Il affiche la durée et le temps restant du bail à chaque passage. Un retour réussi peut s’accompagner de son expiration.

Pour une comparaison locale, fournir le chemin d’un moteur d’essai de la version intermédiaire avec `ORDERPAGE 1` et sans `EXECGROUP 1`. L’option `--ancien moteur` du banc des groupes vérifie les deux sens de compatibilité. L’option `--compare 2048 moteur` mesure trois retours avec les commandes individuelles, puis trois retours avec groupes. Elle utilise les mêmes relais et la même simulation sur boucle locale dans les deux cas. La réduction affichée concerne seulement les médianes observées sur le poste d’essai.
