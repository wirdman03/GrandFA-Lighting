# ArtSync sur une entrée Art-Net

Le profil facultatif `ARTSYNC` regroupe les ArtDmx d’une seule plage d’univers. Quand la ligne affiche `SYNC`, le moteur reçoit l’image complète sur un même tour de rendu. Pour une mosaïque, regrouper les univers qui doivent changer ensemble sur **une seule ligne**, avec un émetteur qui numérote chaque univers et fournit une trame par univers entre deux repères. Deux lignes séparées peuvent changer à des instants différents.

**Limite de raccordement.** Le contrôleur décrit par Artistic Licence diffuse ArtSync après les ArtDmx. La spécification exclut l’envoi unicast de ce repère. Lanterne écoute uniquement l’adresse unicast explicitement autorisée. Il n’ouvre aucune écoute dédiée à la diffusion dirigée, ne garantit pas sa réception, n’émet aucun ArtSync et ne recherche aucun contrôleur. Pour exercer ce profil passif, il faut déjà disposer des repères sur le point choisi, par exemple via un relais privé qui fournit les données et les repères avec la même identité. Le banc utilise des données synthétiques en boucle locale. Il ne qualifie aucun contrôleur, relais ou logiciel vidéo. [Art-Net 4, révision 1.4dp du 23 octobre 2025, stratégie ArtSync, pages imprimées 66 et 67](https://art-net.org.uk/downloads/art-net.pdf#page=77).

## Utilisation et contrôle

Préparer une entrée `IN ARTNET` suivant le [guide DMX réseau](net-dmx.md). Déclarer dans le spectacle les [routes](routes.md) qui liront ces niveaux. L’entrée seule ne donne aucun droit sur la lumière. Avant de confirmer l’armement, tenir compte du fait que **les premiers ArtDmx peuvent agir immédiatement**, même si la source ne fournit finalement aucun repère. Une perte de repères ramène aussi la ligne au traitement direct.

```text
NET STATUS 41
NET ARTSYNC 42
NET ARM révision ligne ARTSYNC
NET ARTSYNC 43
NET OFF révision ligne
```

- `NET ARM révision ligne` garde le fonctionnement antérieur. Pour changer de mode, couper la ligne et confirmer un nouvel armement. L’option s’applique à cette génération uniquement. Elle ne s’inscrit ni dans le spectacle, ni dans la configuration de la ligne.
- Une sortie, une entrée sACN ou une ligne déjà armée sont refusées. Aucune autre entrée Art-Net armée ne peut partager la même adresse locale **et** le même port, ni recouvrir un seul univers de cette ligne. Le contrôle s’applique dans les deux ordres d’armement, y compris pour un nouvel armement ordinaire. Les règles de prévention des boucles, de contrôle des adresses et de partage des sorties restent en vigueur.
- Succès, par exemple `OK NET ARM 3 revision=7`. En cas de refus, `ERR NET ARM motif` conserve la révision. Une révision périmée ne peut ni réarmer, ni couper un successeur. `NET OFF` sans argument coupe toutes les liaisons et oublie leurs réglages. Une perte du pupitre ou un chargement à froid applique aussi la coupure habituelle.
- `NET STATUS` reste inchangé. Pour rapprocher ses lignes de `NET ARTSYNC`, exiger la même révision, le même numéro de ligne et la même génération. Si les révisions diffèrent, relire les deux relevés.

### Exemple de relevé

```text
OK NET ARTSYNC #42 revision=7 inputs=1@5@ASYNC@-@0@0@0@0@0,3@7@SYNC@28@2@31@28@1@0
```

`inputs=-` quand aucune ligne n’est armée avec cette option. Les autres lignes sont triées par numéro et séparées par des virgules. L’étiquette est un entier décimal de 0 à 2⁶⁴−1. Une requête incorrecte avec étiquette lisible reçoit `ERR NET ARTSYNC #42 motif`, sinon `ERR NET ARTSYNC motif`. Le filtre général `NET` refuse en amont les lignes hors format ou dépassant 1 024 octets.

| Champ | Lecture |
| --- | --- |
| 1. Ligne | 1 à 16 |
| 2. Génération | Révision réseau de l’armement réussi, de 1 à la révision courante |
| 3. État | `ASYNC` pour le traitement direct, `SYNC` pour la collecte par groupe, `FAULT` pour la liaison en défaut à couper |
| 4. Âge | Millisecondes entières depuis le dernier repère accepté, même après expiration. `-` avant le premier |
| 5. En attente | Univers distincts dans l’intervalle ouvert, de 0 à la largeur de la ligne. Vaut 0 hors `SYNC` |
| 6. Repères | Nombre de repères valides acceptés, y compris les intervalles vides |
| 7. Lots | Groupes complets confiés au rendu, une fois par groupe. Exclut le traitement direct |
| 8. Écartés | Intervalles endommagés ou incomplets et groupes complets expirés, invalidés ou remplacés avant remise |
| 9. Expirations | Retours au mode direct après quatre secondes d’absence |

Les quatre compteurs sont des entiers de 64 bits non signés qui saturent à leur maximum. Une coupure retire la ligne de ce relevé. Un nouvel armement part à zéro. Une ligne en défaut reste visible avec son historique de repères jusqu’à la coupure. Les compteurs habituels de `NET STATUS` portent sur les trames individuelles. `received` compte les ArtDmx acceptés à l’entrée, même si le groupe est ensuite écarté. Un repère ne rajeunit jamais ces données. `applied` compte les trames ayant mis à jour au moins une route, `refused` celles qui n’en ont mis à jour aucune.

## Frontières et pertes

Le format accepté comporte exactement 14 octets, soit `41 72 74 2D 4E 65 74 00 00 52 00 0E 00 00`. Après la signature terminée par zéro viennent l’opcode `0x5200` octet faible en premier, la version 14 puis deux octets auxiliaires nuls. [Table des opcodes](https://art-net.org.uk/downloads/art-net.pdf#page=31) et [définition du paquet](https://art-net.org.uk/downloads/art-net.pdf#page=78).

Au démarrage et après remise à zéro, le fonctionnement est direct. Le premier repère ouvre le mode synchronisé. Le suivant libère les données accumulées. Après une absence d’au moins quatre secondes, le fonctionnement redevient direct. La spécification compare l’IP au dernier ArtDmx et écarte les repères en fusion de sources ArtDmx d’IP différentes. [Modes de réception](https://art-net.org.uk/downloads/art-net.pdf#page=78) et [règles pour plusieurs contrôleurs](https://art-net.org.uk/downloads/art-net.pdf#page=79).

Lanterne applique en plus les restrictions locales suivantes.

1. Le point local, l’IP et le port du pair sont imposés. Pour les données, le champ `Physical` et la plage d’univers sont aussi vérifiés. ArtSync ne porte ni `Physical`, ni univers, ni numéro de trame. Une première transition vers `SYNC` exige donc un ArtDmx accepté de cette génération datant de **moins de 100 ms**. Un repère seul ne suffit pas. La transition retire toute trame directe non encore consommée.
2. Chaque univers garde son compteur indépendant de 1 à 255. Le passage de 255 à 1 est continu. Une avance de 1 à 127 modulo 255 est admise. Une avance de plusieurs pas signale des numéros manquants. Après quatre secondes sans trame acceptée pour cet univers, le prochain numéro sert de nouvelle référence. Le zéro, qui désactive normalement le contrôle d’ordre [dans ArtDmx](https://art-net.org.uk/downloads/art-net.pdf#page=74), est refusé dès l’armement avec cette option. Il reste accepté sur les entrées ordinaires.
3. En `SYNC`, recueillir une trame et une seule par univers. La première trame reçue doit encore avoir moins de 100 ms à la fermeture **et** au tour de rendu. Un trou de séquence, un paquet en retard ou dupliqué, une seconde trame du même univers, un enregistrement malformé du pair, une troncature système sans expéditeur identifié ou une horloge régressive invalident la collecte. Une donnée provenant d’un autre pair identifié n’a aucun effet sur le groupe.
4. Un repère valide délimite l’intervalle suivant. S’il manque un univers, l’ensemble incomplet est perdu. Un intervalle endommagé est décompté une seule fois et ses données ne passent pas la frontière. Une perte détectée élimine aussi l’éventuelle image précédente encore en attente de rendu. Une frontière vide renouvelle l’heure du dernier repère sans répéter de trame. Si deux groupes complets attendraient le même tour, le plus récent remplace l’ancien en entier.
5. Dès **4 000 ms** depuis le dernier repère valide, les données tamponnées et la preuve d’origine sont retirées. À l’instant exact de cette limite, un repère sans nouvelle donnée est ignoré. Un ArtDmx accepté est traité en mode direct et permet une nouvelle acquisition. Une trame datée d’avant cette frontière ne peut plus ressortir ensuite, même si la boucle de rendu a constaté l’expiration avant le travailleur réseau.
6. La fraîcheur utilise l’heure monotone de lecture par le travailleur. Une trame datée dans le futur pour le rendu reste en attente, de même qu’un groupe dont le repère de fermeture est postérieur au début de ce tour. Une file du noyau ou un relais peut déjà avoir retardé la réception. Le paquet ne permet pas de reconstruire l’heure d’émission ni de distinguer toutes les combinaisons de pertes simultanées de données et de repères. Le filtrage d’adresse ne constitue pas une authentification.

## Portée de la remise

Le travailleur préalloue par ligne une case par univers en collecte et quatre cases par univers de capacité de file. La file directe retire sa trame la plus ancienne en cas de débordement. En mode synchronisé, elle garde un seul lot complet. Les limites habituelles sont 16 univers consécutifs par ligne et 128 sur l’ensemble des lignes. Les vérifications à la réception sont en temps constant hors vidage ou fermeture d’un lot, qui parcourent au plus la largeur de la ligne.

Le rendu tente de prendre la liste des lignes puis la boîte de réception sans attendre. S’il ne peut pas, le lot entier reste en attente, sous réserve de fraîcheur. Une fois le lot admis, il quitte la boîte en entier puis les appels au moteur ont lieu par univers croissant avant le calcul de l’image. Une coupure attend la fin de cette remise. Un défaut signalé en cours de remise empêche la suivante. Aucun ancien tampon ne survit à une nouvelle génération.

Cette cohérence concerne la remise au moteur. Chaque route conserve ses droits propres, l’heure originale de son paquet, son `HOLD`, sa priorité et sa politique de reprise. Une route expirée peut refuser une trame tandis qu’une autre l’accepte. Vérifier `ROUTES`, `TRACE` et les compteurs individuels. `REARM` sur une route n’applique aucune donnée déjà consommée. Le profil ne synchronise pas les émissions physiques de plusieurs interfaces et ne force pas le noir après coupure.

## Vérifier en local

Depuis la racine du projet, avec le répertoire des temporaires et les artefacts sur le même disque de travail, lancer les contrôles suivants.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_TARGET_DIR="$PWD/target" CARGO_BUILD_JOBS=2 CARGO_INCREMENTAL=0
cargo test --locked --offline -j2 --bin lanterne -- net_dmx:: --test-threads=1
cargo test --locked --offline -j2 --test routes --test pixel_routes --test continuity -- --test-threads=1
cargo clippy --locked --offline -j2 --all-targets -- -D warnings
cargo build --locked --offline -j2 --release --bin lanterne
env -i PATH="$PATH" TMPDIR="$TMPDIR" python3 -B tests/artsync.py
env -i PATH="$PATH" TMPDIR="$TMPDIR" python3 -B tests/net_live.py
```

Les essais Rust exercent notamment chaque bit du repère, les changements de génération, les limites de 100 et 4 000 ms, les tailles de 1 à 16 univers, l’occupation de la boîte, le passage de 255 à 1 et les droits indépendants des routes. Le banc `tests/artsync.py` observe les deux premiers canaux d’un seul univers de sortie alimenté par deux univers d’entrée, sur des ports éphémères de `127.0.0.1` exclusivement. Il vérifie aussi le filtrage d’un autre port, les groupes incomplets, le désarmement et la reprise. Il n’ouvre aucune interface de diffusion.

Art-Net™ Designed by and Copyright Artistic Licence Engineering Ltd

Les [conditions de diffusion et le code OEM](net-dmx.md#profil-pris-en-charge-et-références) restent à vérifier avant distribution.
