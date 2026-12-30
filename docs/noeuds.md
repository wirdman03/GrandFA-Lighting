# Répétition sur trois nœuds

Lanterne permet de vérifier sur trois répliques passives les octets produits par une séquence, de simuler la perte d’un nœud et de le rallier en cours de lecture. Le pupitre affiche le résultat du vote. Seule la passerelle tient le bail, l’ordre des éditions et l’horloge. Son arrêt termine cette répétition. La sortie reste interne. Aucun projecteur, appareil MIDI ou logiciel vidéo n’est piloté par une réplique.

**Partager le journal permet aux trois destinataires d’en lire le contenu complet.** N’utiliser que des machines de confiance et des spectacles dont le partage est autorisé. Chaque poste doit disposer de la même version de Lanterne. Le [guide des liaisons](liaison-noeud.md) détaille la séparation et la protection des fichiers privés. Le suivi de développement sur téléphone est indépendant de cette fonction.

Le [guide de reprise de la passerelle](reprise-passerelle.md) précise quelle révision est récupérable après un arrêt brutal et pourquoi une ancienne génération ne doit jamais servir à une nouvelle élection.

Les récepteurs restent en mémoire par défaut. Pour conserver le dernier engagement sur un poste, suivre [la procédure de conservation et de comparaison](copies-noeud.md) avant l’écoute. Cette option nécessite une identité approuvée et un dossier privé dédié.

## Préparer les fichiers

Le tableau indique le préfixe des commandes ci-dessous selon la distribution. La création hors ligne des identités demande OpenSSL en ligne de commande. Les appels au moteur pour la réception et le pilotage utilisent un exemplaire compilé.

| Installation | Préfixe |
|---|---|
| Sources, après `cargo build --release --offline --locked` | `python3 -I -B -S tools/nodes.py` |
| Linux | `lanterne-noeuds` |
| macOS, depuis le dossier contenant l’app | `./GrandFA.app/Contents/MacOS/Lanterne --nodes` |
| Windows, depuis le dossier contenant le pupitre | `.\GrandFA-CLI.exe --nodes` |

Exemple pour trois processus sur une même machine de laboratoire. Préparer un répertoire privé vide, distinct de celui du spectacle. Ici `A`, `B` et `C` sont trois dossiers neufs créés par la commande. Vérifier la disponibilité des ports. En cas de conflit, créer l’association sur un autre port.

```sh
lanterne-noeuds creer A 1 127.0.0.1 18601 --jours 1
lanterne-noeuds creer B 2 127.0.0.1 18602 --jours 1
lanterne-noeuds creer C 3 127.0.0.1 18603 --jours 1
lanterne-noeuds verifier A/passerelle/liaison.json B/passerelle/liaison.json C/passerelle/liaison.json
```

Sur plusieurs machines, choisir à la création l’IPv4 privée de chaque destinataire, puis transférer à chacun son seul dossier `noeud` par un moyen adapté. Conserver à la passerelle ses trois dossiers `passerelle`. Une adresse, un port ou une identité différents changent le groupe. Comparer l’identifiant de groupe complet avec la valeur conservée lors de la préparation. La vérification est locale et n’ouvre aucune connexion.

## Recevoir et conduire la répétition

Dans trois terminaux distincts, lancer chacun des récepteurs avec son propre fichier. Sur l’ordinateur récepteur, adapter le chemin au dossier remis à ce poste.

```sh
lanterne-noeuds ecouter A/noeud/liaison.json
lanterne-noeuds ecouter B/noeud/liaison.json
lanterne-noeuds ecouter C/noeud/liaison.json
```

Ouvrir ensuite le pupitre sur un dossier de spectacle existant avec les trois associations. L’exemple suppose un dossier de laboratoire nommé `essai`.

```sh
lanterne-noeuds pupitre essai A/passerelle/liaison.json B/passerelle/liaison.json C/passerelle/liaison.json
```

1. Charger ou créer le spectacle d’essai. Ouvrir la [répétition](cluster-ui.md) et vérifier le préfixe du groupe et les adresses. Un moteur déjà ouvert garde ses liaisons d’origine. Un autre groupe bloque le panneau. Pour reprendre, utiliser les associations du moteur.
2. Cliquer sur **Démarrer**. Comparer les trois destinations et le groupe complet. Un refus laisse toutes les connexions fermées. Après accord, la passerelle exige trois sessions authentifiées et vierges avant la première copie.
3. Désigner un titulaire et lancer une cue dans la répétition. Observer les niveaux à 5 Hz. **Couper** rompt une seule liaison. En dessous de deux copies conformes le contrôle est retiré. **Rallier** crée une session vierge, rejoue l’historique et contrôle l’état. Il faut désigner de nouveau le titulaire si le bail a expiré.
4. Après modification du spectacle, arrêter le suivi et utiliser **Synchroniser** pour publier une nouvelle copie. Lancer ou rallier une réplique reste une action explicite. Il n’y a aucun remplacement silencieux par un processus local.
5. Choisir **Arrêter les copies**, puis fermer les écoutes avec Ctrl+C sur les récepteurs. Fermer le panneau de répétition chiffrée actif demande aussi l’arrêt des copies. La perte de la connexion du pupitre au moteur local, le chargement d’un autre spectacle et QUIT libèrent les liaisons.

En mode `terminal`, saisir la commande `CLUSTER START TLS` suivie de l’identifiant complet indiqué au démarrage. Le reste du [protocole CLUSTER](cluster.md) demeure identique. `CLUSTER STATUS` indique le groupe et le transport. Les PID correspondent aux relais locaux. Aucun certificat, argument de lancement ou adresse de destination ne provient du journal. Les options de transport sont fixées lors de la création du moteur. Les relais récupèrent leurs identités dans leurs fichiers privés et vérifient à nouveau l’empreinte de la configuration à chaque connexion.

### Si le départ est refusé

Le message donne les numéros de tous les nœuds qui n’ont pas confirmé
leur état initial à temps. Vérifie les lignes correspondantes dans la
liste des trois destinations. Contrôle que la bonne écoute est démarrée,
qu’elle est libre et que la configuration choisie est toujours la même.
Un numéro manquant ne permet pas de distinguer une écoute occupée, une
réponse tardive ou un refus de liaison. La passerelle ferme les trois
liaisons sans copier le spectacle. Après vérification, relance le départ.

Le test de liaison change la deuxième
configuration dans le laboratoire et vérifie que le message désigne
uniquement le nœud 2. Le test de concurrence
occupe les trois récepteurs et vérifie que les trois numéros apparaissent.
Le message n’inclut aucun chemin, certificat ou identifiant de groupe.

## Limites et tests

La passerelle attend au maximum 6 s pour la confirmation de l’état initial et 2 s pour un lot de publication ou de rattrapage. Les copies reçoivent une même requête en parallèle. Les sondes de lecture disposent de 40 ms pour le lot, sous un bail de 500 ms. Une connexion lente, un trop long historique ou une perte de réponse peut exclure un nœud. Le relais date la fin de la vérification de chaque réponse avec l’horloge monotone de la passerelle. Une réponse vérifiée avant l’échéance compte même si la lecture des résultats est retardée par une autre copie. À l’échéance ou après, le vote est exclu et aucun nouvel échange du lot ne commence. La reprise d’une publication exige encore deux voix. Ces limites protègent le vote, sans garantir la disponibilité d’un réseau.

Les scripts `tests/node_transport.py`, `tests/node_gateway.py` et `tests/node_gateway_ui.py` créent des identités éphémères, des dossiers factices et trois écoutes en boucle locale uniquement. Ils contrôlent le rejet d’un groupe différent, la comparaison des copies, le refus d’une configuration changée, la conservation d’une pause, les faders, les pertes de majorité et la reprise après interruption. La validation entre plusieurs machines physiques et le basculement d’une sortie de spectacle restent distincts.

### Essai réseau avec deux coupures

Le banc facultatif isolated_nodes.py est réservé à une machine virtuelle Linux jetable, en mémoire, sans disque, partage, interface externe, routage ni accès au réseau du poste. Il demande le moteur optimisé, les sources, Python 3.13 avec TLS, OpenSSL, le pilote veth, iproute2 sous `/usr/local/bin/ip` et les espaces réseau en mode administrateur dans l’invité. Un lanceur de laboratoire doit lui fournir un marqueur `/.lanterne-isolated` contenant exactement `guest`, la variable `LANTERNE_VETH=nodes-disposable` et trois paires virtuelles désactivées `desk1/copy1` à `desk3/copy3`. Toute autre interface que celles-ci et la boucle locale fait refuser l’essai. Ce script est exclu de la suite de bureau.

Chacun des trois correspondants reçoit sa propre pile TCP dans un espace réseau neuf. Les liaisons `10.72.1.0/30` à `10.72.3.0/30` portent les connexions mutuellement authentifiées. Les paires sont désactivées du côté de la passerelle à l’insu des répliques, sans ordre de retrait. Le contrôle impose deux voix après isolement du titulaire, l’exclusion de sa génération, puis le refus d’une trame et de l’élection avec une seule voix. Au retour, les récepteurs redémarrés reçoivent la copie et l’historique, y compris le maintien du fondu. Les 512 octets doivent correspondre à la reprise. Le dernier examen porte sur le rejet du précédent numéro de lot et du bail expiré.

L’expérience vérifie la partition des chemins réseau et la reprise de copies vides. La passerelle reste unique et vivante. L’essai ne reproduit ni la perte du disque de la passerelle ni la prise de contrôle de sorties physiques.

### Relève sur quatre machines virtuelles

Une demande de ralliement peut arriver avant le dernier paquet de l’ancienne session. Si la session active venait de la même adresse IP, la nouvelle connexion peut attendre jusqu’à 300 ms sur les cinq secondes prévues pour l’établissement de la liaison. La première session doit être totalement sortie, y compris son moteur passif. La nouvelle doit alors présenter l’identité attendue et démarrer une nouvelle copie. Une liaison qui reste occupée est refusée. Une révocation interrompt aussi l’attente. Aucune commande de conduite n’est renvoyée et le bail de sortie ne change pas.

Le banc à quatre machines exige quatre invités Linux jetables sans disque, chacun avec sa propre horloge et sa propre pile TCP. Il refuse de partir sur le poste de travail. Dans le laboratoire Mac, le banc emploie trois paires de sockets Unix de type datagramme. Chaque paire relie directement deux cartes virtio. Le Mac ne reçoit ni carte ni adresse de ces liaisons. Aucun pont, accès Internet, partage de dossier ou chemin vers les sorties de terrain n’est configuré.

Pour reproduire ce banc avec un lanceur de VM isolé, inclure dans les quatre images le moteur sous `/app/target/release/lanterne`, les modules Python sous `/app/tools`, les scripts `node_gateway.py` et `machine_nodes.py` sous `/app/tests`, BusyBox avec `ip` et le pilote `virtio_net`. Les images se distinguent par leur rôle. Le fichier `/.lanterne-disposable` contient exactement `peers41-0` pour la passerelle ou `peers41-N` pour la copie N, sans saut de ligne. Le banc refuse tout autre rôle et vérifie les cartes avant d’activer les chemins.

- Créer trois associations de test d’une journée sur `10.72.N.2`, port 21231, rangs N de 1 à 3. Placer dans la passerelle chaque dossier de liaison client sous `/peers/N`. Placer dans le serveur N son seul dossier de liaison serveur sous `/peers/N`. Restreindre dossiers et fichiers au propriétaire, modes 0700 et 0600. Détruire les identités de test à la fin.
- Prévoir sur la passerelle trois cartes inactives de MAC `02:41:00:00:00:01` à `02:41:00:00:00:03`. Chaque serveur a une seule carte inactive de MAC `02:41:00:00:00:11` sur sa liaison distincte. Garder `lo` active. Dans chaque invité uniquement, lancer `LANTERNE_MACHINES=peers-disposable python3 -B -u /app/tests/machine_nodes.py`. Démarrer la passerelle après les trois reçus de disponibilité.
- Vérifier une seule demande JOIN par nœud rallié, les 512 octets du niveau tenu puis de la piste sous-jacente à 2 700, le refus des anciens jetons et de l’émission sans majorité. Les serveurs 1 et 3 ont deux sessions chacun. Le serveur 2 en a une. Chaque processus doit sortir avec le code zéro. Les épreuves portent sur les trames internes proposées par le vote. Le réseau de scène, une panne du Mac entier et le remplacement du poste passerelle ne font pas partie de cette épreuve.
