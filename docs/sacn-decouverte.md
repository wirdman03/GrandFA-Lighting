# Annoncer les univers sACN en multicast

L’option **DISCOVERY** permet aux outils de supervision d’identifier les univers qu’une source Lanterne émet sur le réseau sACN IPv4. Elle partage l’adresse locale, le port source, l’interface, le nom et le CID de ses [sorties multicast](sacn-multicast.md). Les niveaux DMX restent indépendants du diagnostic de découverte.

**La commande d’armement avec DISCOVERY autorise une émission réelle.** Les abonnés sur le réseau choisi peuvent voir le CID, le nom `Lanterne`, les adresses des univers et l’adresse source. Le TTL de 1 limite la portée. Il ne constitue pas une mesure de confidentialité. Vérifier le réseau, l’identité du poste, la disponibilité des univers et les sorties avant d’armer.

Pour examiner un patch hors ligne, utiliser [DISCOVER SACN](discovery.md). Ce banc privé utilise deux témoins locaux et son propre CID. La consultation `NET DISCOVERY` lit les diagnostics du moteur sans envoyer d’annonce.

## Préparer, armer, retirer

L’option est désactivée au démarrage. Ni la définition du CID, ni la configuration des lignes, ni la consultation, ni un chargement de spectacle ne l’activent. Le choix doit être explicite pour chaque armement.

Exemple de préparation sur un moteur neuf, avec des adresses de documentation et un identifiant fictif. Ces commandes ne créent aucune socket.

~~~text
NET CID 0 AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
NET CONFIG 1 2 OUT SACNMC 192.0.2.1/24:5569 GROUP 511 512 - 90
NET CONFIG 2 3 OUT SACNMC 192.0.2.1/24:5569 GROUP 1 2 - 190
NET STATUS 8
NET GROUPS 9
NET DISCOVERY 10
~~~

Le dernier relevé doit être le suivant.

~~~text
OK NET DISCOVERY #10 revision=3 state=OFF local=- cid=- slots=- age=- sent=0 dropped=0 errors=0 missed=0 universes=-
~~~

| Commande | Effet |
| --- | --- |
| `NET ARM R ligne` | Arme les données seules, comme auparavant. |
| `NET ARM R ligne DISCOVERY` | Arme une sortie `OUT SACNMC` avec annonce des flux actifs. |
| `NET DISCOVERY requête` | Lit le dernier état, sans modifier la révision. |
| `NET OFF R ligne` | Coupe la ligne et la retire des prochaines annonces. |
| `NET OFF` | Coupe toutes les liaisons NET, attend la fermeture des sockets et oublie les configurations et le CID. |

`R` est la révision réseau lue par `NET STATUS`. L’armement réussi répond `OK NET ARM ligne revision=N`. Le numéro de requête de lecture est un entier non signé sur 64 bits. Une commande périmée ou incohérente est refusée sans faire avancer la révision. Pour changer le choix de découverte, couper la ligne puis la réarmer volontairement.

Le moteur utilise **un CID de sortie**. Pour annoncer une liste complète sans divulguer d’autres flux, toutes les sorties sACN armées doivent avoir choisi `DISCOVERY` sur la **même IPv4 locale et le même port source**. Elles peuvent avoir des priorités et des plages différentes. Une seule socket annonce l’ensemble. Le moteur refuse un mélange avec une sortie unicast, un second point local ou une sortie multicast armée sans l’option, quel que soit l’ordre d’armement. Les entrées sACN et les liaisons Art-Net compatibles restent disponibles. Les configurations désarmées n’entrent pas dans cette règle.

## Ce qui est envoyé

Le fil UDP du point local calcule la liste après traitement des niveaux, hors du rendu. Il retient les univers ayant fait l’objet d’une écriture UDP complète, y compris à niveaux nuls. Il exclut les lignes désarmées, les flux terminés, les univers configurés sans données et ceux sans écriture réussie depuis au moins 2,5 secondes. Les trois tentatives de fin de flux ne comptent pas comme activité. Un refus de l’interface avant l’armement empêche l’émission.

Chaque annonce est un seul datagramme à destination de `239.255.250.214:5568`. Aucun destinataire libre, abonnement de sortie, balayage de réseau ou second service ne sont nécessaires. L’univers spécial 64 214 détermine les deux derniers octets du groupe. Les univers de sortie admis par le moteur vont de 1 à 32 768. Leur liste est croissante et sans doublon. La limite de 128 univers cumulés tient dans une seule page `0/0` de 122 à 376 octets. Les octets réservés sont nuls. Les vecteurs de racine, de trame et de liste valent respectivement 8, 2 et 1. Aucun numéro de séquence DMX, niveau ou priorité ne figure dans la liste.

La première annonce suit la première émission effective. La période nominale est de **10 secondes**. Une modification de la liste peut produire une seule annonce supplémentaire par intervalle. Les échéances des deux types d’envoi sont espacées séparément pour éviter une rafale à la frontière de deux intervalles. Les changements intermédiaires sont regroupés dans la prochaine liste complète. Le moteur ne rejoue pas les échéances manquées.

Quand aucun flux ne subsiste, les annonces cessent. Le dernier relevé reçu peut donc rester affiché sur un outil de supervision distant pendant son propre délai d’expiration. Une coupure attend la fin des opérations en cours. Les datagrammes déjà transmis peuvent encore arriver. À la dernière coupure, l’état d’annonce et ses compteurs disparaissent. Seule l’échéance monotone de la limitation de débit subsiste dans le processus. En cas de réarmement très rapide, la première annonce peut attendre jusqu’à 10 secondes sans retarder les niveaux.

## Lire le diagnostic

Exemple après armement des deux lignes précédentes, avec des données présentes sur les univers 2 et 511.

~~~text
OK NET DISCOVERY #11 revision=5 state=LIVE local=192.0.2.1:5569 cid=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA slots=2,3 age=232 sent=2 dropped=0 errors=0 missed=0 universes=2,511
~~~

| État | Interprétation et action |
| --- | --- |
| `OFF` | Aucune sortie armée avec l’option. |
| `WAIT` | En attente de flux ou de la première annonce. Contrôler le patch et `NET GROUPS`. |
| `LIVE` | Un flux est actif et une annonce a été remise à la pile UDP. |
| `LATE` | Échéance atteinte ou tentative abandonnée. Relire les compteurs à la période suivante. |
| `FAULT` | Échec permanent de l’annonce ou toutes ses lignes de données en défaut. Vérifier `NET STATUS` et `NET GROUPS`. |

- `local` et `cid` identifient la source. `slots` énumère les lignes ayant autorisé l’annonce, y compris celles en défaut jusqu’à leur coupure. Chaque liste vide et chaque valeur indisponible s’écrivent `-`.
- `universes` est **la dernière liste remise avec succès à la pile UDP**. Elle peut encore inclure un univers récemment retiré. `age` est son âge en millisecondes sur l’horloge monotone. Comparer cette liste aux états individuels de `NET GROUPS` à la même révision. Un acquittement local ne démontre pas la réception par un autre appareil.
- `sent` compte les annonces écrites intégralement. `dropped` compte les tentatives abandonnées en cas de saturation, d’interruption ou de changement d’autorisation pendant la préparation. Le moteur attend la prochaine période régulière. Une tentative abandonnée ne remplace jamais la dernière liste réussie.
- `missed` compte les périodes actives entières sautées entre deux observations du calendrier. Les périodes sans flux ne produisent pas de dette. Une perte de rendu peut déclencher le défaut de ligne `STALL` bien avant qu’une période s’écoule. Ces compteurs ne mesurent pas les pertes entre l’interface et le destinataire.
- `errors` compte les erreurs permanentes d’annonce, y compris une écriture partielle. À la première erreur de ce type, **les annonces sont bloquées et les données continuent si leur propre transport fonctionne**. Couper toutes les lignes concernées après vérification, puis les réarmer avec l’option pour reprendre. Une nouvelle ligne ne débloque pas une source en défaut. Les compteurs de données, de terminaisons et d’annonces sont séparés.

## Portée et contrôles

Le profil vise le sous-ensemble IPv4 de [l’édition ANSI E1.31-2018](https://webstore.ansi.org/standards/esta/ansie1312018). La [section 4.3](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=20) décrit les séries et leurs modifications. La [table 4-3](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=21), la [section 6.4](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=30) et la [section 8](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=35) décrivent la trame et sa liste. Le groupe et les durées découlent de la [table 9-10](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=37), de la [section 12](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=41) et de [l’annexe A](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=42).

L’édition 2018 prévoit également IPv6. Lanterne ne prend en charge ici que l’émission des annonces IPv4 sur consentement. La réception des annonces d’autres sources, les univers de synchronisation et la certification complète restent hors de ce profil. La révision [ANSI E1.31-2025](https://webstore.ansi.org/standards/esta/ansie1312025) n’a pas fait l’objet de cette qualification.

Depuis le dépôt, les essais suivants emploient des transports en mémoire. Les pilotes multicast natifs sont exclus de la construction des tests Rust.

~~~sh
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked --bin lanterne -- net_dmx::announce net_dmx::worker::multicast_tests net_dmx::worker::tests
~~~

Les essais simulent les changements de plage en cours de période, la page maximale, les pertes, les échéances, les erreurs d’interface et la révocation pendant la préparation. Le témoin Linux isolé est réservé à la [VM jetable à deux interfaces virtuelles](sacn-multicast.md#banc-natif-isolé-linux-arm64). Il vérifie séparément les métadonnées de réception Linux, le TTL, les octets, la période et le retrait d’un univers. La compilation croisée et les doubles ne qualifient pas une carte réseau, un commutateur IGMP ou un appareil de scène.
