# Protocoles de sortie · banc local

Art-Net™ Designed by and Copyright Artistic Licence Engineering Ltd

[Artistic Licence](https://art-net.org.uk/) conditionne l’usage de son protocole au crédit ci-dessus dans le guide utilisateur et à un code OEM pour le produit. Obtenir ce code avant diffusion de la fonctionnalité Art-Net. Aucune démarche externe engagée.

## Contrats des encodeurs

Le rendu fournit 512 octets déjà ordonnés, du canal DMX 1 au canal 512. Le module `src/wire.rs` ne connaît ni les paramètres des projecteurs ni le transport. Il construit un tableau de taille fixe, sans allocation dynamique. L’appelant possède l’horloge et les compteurs par univers. Les deux formats ont des règles de numérotation distinctes.

| Format | Convention de Lanterne | Points vérifiés |
| --- | --- | --- |
| [Art-Net 4, rév. 1.4dp, ArtDmx, p. 63–64](https://art-net.org.uk/downloads/art-net.pdf) | `art_dmx` exige un univers de 1 à 32768 et une séquence non nulle. Le patch doit rejeter toute erreur avant l’appel sous peine de panique. Le compteur repart à 1 après 255. | 530 octets. Port-Address = univers − 1, octet faible en premier comme l’opcode. Révision 14 et longueur 512, octet fort en premier. Port physique 0. |
| [ANSI E1.31-2018, table 4-1](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf) | `sacn_data` garde le numéro d’univers de 1 à 63999. Le compteur repart à 0 après 255. Priorité de 0 à 200. UUID stable fourni par l’appelant, seul le CID nul est filtré. Hors domaine, retour `Err`. | 638 octets. Ordre réseau. Trois longueurs incluant leur champ de longueur. Nom Lanterne, options et adresse de synchronisation à zéro. Départ DMX nul suivi des 512 valeurs. |

La limite de patch commune reste 32768. L’édition sACN de 2018 est [marquée remplacée par ESTA](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=14). Il faudra comparer l’édition en vigueur avant toute annonce de conformité.

## Alternatives étudiées

- [artnet_protocol 0.4.4](https://docs.rs/crate/artnet_protocol/0.4.4/source/Cargo.toml), MIT, dépend de bitflags et byteorder. Candidat pour le décodage et la découverte lorsque plusieurs types de paquets seront nécessaires.
- [sacn, manifeste consulté en version 0.12.0](https://docs.rs/crate/sacn/latest/source/Cargo.toml.orig), MIT ou Apache-2.0. Le manifeste indique Rust 1.88, byteorder, libc, socket2, uuid et log optionnel. Version incompatible avec le minimum Rust 1.85 de ce dépôt. Réévaluer pour la gestion de sources et la réception.

Aucune de ces bibliothèques n’est intégrée. Pour deux seuls formats fixes, le calcul direct permet de conserver une compilation hors ligne et de tester le codage indépendamment des sockets. Avant toute adoption, épingler la version et contrôler aussi les dépendances transitives et leurs notices.

## Reproduction et suites

Depuis la racine du dépôt, sept tests isolés comparent les en-têtes à des vecteurs écrits séparément, contrôlent les 512 valeurs et couvrent les bornes.

```sh
mkdir -p .tmp
TMPDIR="$PWD/.tmp" rustc --edition 2021 --test src/wire.rs -o .tmp/wire
.tmp/wire
```

Ces tests ne valident aucune session réseau. Pour Art-Net, prévoir découverte ArtPoll/ArtPollReply, suivi des abonnements et tests du silence en absence d’abonné. La spécification ArtDmx exclut le broadcast. Pour sACN, consulter le [CID local](net-dmx.md), les [annonces de découverte](sacn-decouverte.md) et le [récepteur de repères unicast](sacn-sync.md). L’émission de repères reste à développer. Tester ensuite avec un récepteur indépendant, notamment les tours de compteurs, les ruptures et les pertes. Tout essai de réseau réel ou de matériel reste soumis à autorisation.

## Sortie sACN sur témoin privé

Le menu **Sorties locales** permet d’activer une deuxième paire de sockets UDP privées. `OUTPUT SACN 100` active cette sortie à priorité 100. `OUTPUT SACN OFF` l’arrête et `OUTPUT` affiche l’état. L’activation est transitoire, indépendante du spectacle et désactivée au démarrage. Le témoin ArtDmx continue de fournir la grille et les mesures lumière-vidéo. Aucun port, hôte ou groupe multicast n’est configurable.

Le banc de src/sacn.rs suit le profil de données de [ANSI E1.31-2018, sections 6.2 et 6.6](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf). Une variation de priorité ou de données conduit à un nouvel envoi. Les trois répétitions suivantes sont conservées puis un rappel est émis après 900 ms de stabilité. La fin d’un univers, la désactivation et l’arrêt normal du moteur produisent trois paquets avec le bit de terminaison. La réception ignore alors les valeurs des canaux. Chaque univers dispose de son propre compteur sur huit bits.

Le CID de laboratoire `4C414E5445524E4581337814A4771209` est réservé. Le moteur le refuse pour les entrées sACN. Le vérificateur indépendant du code d’encodage contrôle les en-têtes et compare les 512 valeurs à celles du rendu. Il reste dans le même processus. Une file bornée à deux lots sépare son travail du rendu. En cas de saturation lors d’une demande d’arrêt, la commande indique un échec et la priorité active reste affichée. Une commande acceptée est asynchrone. Vérifier que active est redescendu à zéro après l’arrêt.

| Champ | Signification |
|---|---|
| active | Univers en cours au dernier lot traité |
| sent | Paquets de données reçus et conformes |
| terminated | Paquets de terminaison conformes |
| lost | Erreurs d’envoi, de réception ou de vérification |
| dropped | Lots de rendu non admis dans la file du témoin |

Le test `python3 -B tests/sacn.py` vérifie les huit univers, le rappel, la suppression des répétitions, le passage par zéro des compteurs, la priorité, l’interdiction de rebouclage et la terminaison après chargement puis désactivation. Le matériel et les installations réelles restent hors du banc.
