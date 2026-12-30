# Émettre un repère sACN vers un pair unicast

**SACNSEND** regroupe les changements d’une plage de 1 à 16 univers d’un seul rendu. Lanterne remet d’abord les datagrammes requis à la pile UDP. Il envoie ensuite un repère sur la même socket, au même destinataire, uniquement si tous les envois de ce lot ont réussi. Cela permet au [récepteur Sync sACN](sacn-sync.md) d’appliquer les données disponibles au même tour de rendu.

Le choix de l’interface, du pair, des univers, de la priorité et du CID reprend les [liaisons DMX réseau](net-dmx.md). Utiliser un **CID unique par producteur**, distinct de ceux des entrées, du CID nul et de celui du laboratoire. Confirmer explicitement une sortie unicast. Aucun repère ne crée de groupe, d’entrée ou d’annonce. Cette option ne commande aucun appareil supplémentaire.

## Contrat opérateur

```text
NET STATUS étiquette
NET SACNSEND étiquette
NET ARM révision ligne SACNSEND adresse
NET OFF révision ligne
NET OFF
```

Une seule ligne **OUT SACN** peut bénéficier de l’option à la fois. L’adresse du repère va de 1 à 63 999 et peut coïncider avec un univers de données. Les univers Lanterne en sortie vont de 1 à 32 768. Aucun autre flux sACN actif du même poste ne peut couvrir ces univers pendant cet armement, même vers un autre pair. Couper la ligne avant de changer de profil. Le multicast, la découverte, ArtSync et la réception synchronisée ont leurs propres autorisations. L’option ne se cumule avec aucune autre sur cette ligne.

Exemple sur une ligne déjà configurée. Seule la commande d’armement ouvre une liaison.

```text
NET SACNSEND 73
OK NET SACNSEND #73 revision=4 retry_ms=0 output=-
NET ARM 4 1 SACNSEND 7962
OK NET ARM 1 revision=5
NET SACNSEND 74
OK NET SACNSEND #74 revision=5 retry_ms=0 output=1@5@7962@WAIT@-@0@0@-@0@0
NET SACNSEND 75
OK NET SACNSEND #75 revision=5 retry_ms=0 output=1@5@7962@LIVE@20@3@12@12@0@0
```

La forme des réponses `NET STATUS`, `NET TIMING` et `NET ARM` reste identique. Une lecture incorrecte avec étiquette récupérable répond `ERR NET SACNSEND #étiquette motif`. `output=-` indique qu’aucune ligne n’est armée pour l’émission de repères. `retry_ms` signale le délai de protection encore actif, arrondi à la milliseconde supérieure, entre 0 et 2 500. L’expiration de ce délai autorise une nouvelle vérification, sans jamais provoquer d’armement automatique.

| Champ de la sortie | Sens |
| --- | --- |
| 1 à 3 | Numéro de ligne, génération de l’armement et adresse du repère |
| 4 | `WAIT` sans univers présent, `LIVE` avec au moins un univers transmis, `FAULT` après incident |
| 5 | Âge du dernier repère remis à UDP, en millisecondes, ou `-` |
| 6 | Masque décimal des univers présents, bit 0 pour le premier. Une plage de trois univers dont seuls le premier et le troisième sont présents donne 5 |
| 7 | Repères transmis par cet armement |
| 8 | Dernier numéro de repère transmis de 0 à 255, ou `-` avant le premier |
| 9 | Lots abandonnés pendant l’envoi |
| 10 | Datagrammes de niveaux ayant abouti avant l’abandon du dernier lot, de 0 à la largeur de la ligne |

Le masque inclut les univers dont l’envoi est momentanément réduit parce que leurs valeurs sont stables. Le retrait de tous les univers peut ramener le mode à `WAIT` après des repères. Les compteurs de repères repartent à chaque armement. Les numéros de séquence sur le fil ont leur propre continuité.

## Politique du profil

- Chaque rendu remplace l’image en attente d’un bloc. Les pertes avant prise en charge sont visibles dans `NET TIMING` et `NET STATUS`. Un rendu périmé à la prise en charge n’émet aucun repère. Au moins 23 ms séparent les départs de deux lots. Après la première prise, 250 ms sans rendu frais mettent la sortie en défaut.
- Le moteur parcourt chaque univers présent en ordre croissant. Il envoie 512 niveaux avec le code initial nul, l’adresse de synchronisation demandée et le bit Force à zéro. Un récepteur compatible doit donc attendre les repères si la synchronisation est perdue après acquisition. Un univers modifié est transmis, puis répété trois fois s’il reste stable. Le maintien suivant part au premier rendu disponible à partir de 900 ms, dans la fenêtre visée de 800 à 1 000 ms. Les délais réels dépendent du système.
- Une donnée absente du rendu retire son univers. Seuls les flux commencés donnent lieu à trois tentatives de fin, avec l’adresse de synchronisation nulle, le bit de terminaison et des niveaux nuls. Le retrait, l’arrêt et le défaut ne produisent aucun repère de clôture. Un lot qui ne contient que des retraits ou des valeurs supprimées par la réduction de cadence ne produit pas de repère.
- Le repère de 49 octets utilise le CID des données, les vecteurs 8 et 1, les longueurs 33 et 11 avec indicateur de longueur et deux octets réservés nuls. Il suit le dernier envoi sans délai supplémentaire. Le dernier contrôle avant son appel vérifie l’autorisation et un âge du rendu strictement inférieur à 100 ms. Un arrêt peut croiser un appel système déjà engagé. La coupure attend la retraite du fil avant confirmation.
- En cas de blocage, d’interruption, d’écriture courte, d’erreur dure ou de dépassement de fraîcheur pendant un lot, aucun nouveau repère n’est tenté. La ligne passe en défaut, les flux commencés sont terminés au mieux et la remise ne reprend pas spontanément. Couper puis contrôler le délai de protection. Le compteur `sent` conserve son sens de niveaux acceptés par UDP, même s’ils précèdent un abandon. Un repère ne compte ni comme niveau, ni comme fin. Vérifier également `blocked`, `dropped`, `stale`, `errors` et `terminated`.
- Les compteurs de fil avancent sur huit bits, y compris de 255 à 0. Ils sont indépendants par CID, univers de données et adresse de repère, même si les deux numéros coïncident. Une coupure propre suivie d’un nouvel armement explicite dans le même processus reprend les numéros après les fins de flux. La mémoire de protection conserve uniquement les compteurs par CID et des dates monotones, sans adresse IP, niveau, destination ni droit d’émission. Le moteur garde au plus deux banques de 32 768 compteurs de niveaux et 63 999 compteurs de repères d’un octet chacune. Une troisième banque temporaire peut être préparée pendant l’ouverture, afin qu’un échec ne détruise pas l’historique. Un troisième CID ne peut remplacer la banque la plus ancienne avant 2 500 ms d’inactivité. Après un défaut ou une fin incertaine, une garde de 2 500 ms commence à la coupure. Les données continuent leur numérotation en passant du profil ordinaire au profil synchronisé. Lors d’un changement de processus ou de contrôleur, vérifier également la fin de la source côté récepteur. Le délai seul peut être insuffisant. Voir la [reprise sACN](reprise-sacn.md).

## Limites et références

Le profil applique les parties citées de l’édition **2018**, depuis remplacée. Les § 6.3.3.1 et 9.1 décrivent l’adressage et l’usage de l’unicast. Le port sACN par défaut est 5568, d’autres ports peuvent être configurés. La découverte d’univers est requise pour une conformité globale. Le présent profil volontaire, limité à une destination unicast, ne revendique pas cette conformité et n’émet aucune découverte en arrière-plan. [ESTA, § 6.3](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=29), [§ 9](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=36) et [§ 12](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=41).

Le format et les règles de répétition viennent de la [table 4-2](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=20), des [options de données](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=28), des [octets réservés et de la cadence](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=30), du [§ 6.6.2](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=31) et de l’[annexe A](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=42). Le [§ 11.2.2](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=40) et l’[annexe B](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=45) recommandent un délai réglable avant le repère sans le rendre obligatoire. Ce premier profil ne propose pas ce délai.

L’ordre et la réussite des écritures locales ne garantissent pas la réception, l’ordre d’arrivée, l’absence de perte de paquets ou la simultanéité physique. Un repère admis en avance par le réseau peut libérer une image incomplète chez le pair. Un récepteur qui ignore la synchronisation peut agir sur les niveaux directement. Toute qualification avec un équipement réel reste distincte de ces contrôles.

## Vérifications reproductibles

Le banc Rust injecte une horloge, une socket mémoire et des échecs d’écriture pour chaque position du lot. Le second essai lance deux moteurs optimisés avec deux univers distincts dirigés vers deux canaux du même univers de contrôle. Il observe les trames du récepteur sur son canal local, la perte de propriété après les fins, la reprise de la transmission puis le réarmement des routes. Une troisième prise passive décode indépendamment les octets envoyés après changement explicite de destination. Toutes les adresses ouvertes par cet essai se limitent à des ports éphémères de `127.0.0.1`.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_TARGET_DIR="$PWD/target" CARGO_INCREMENTAL=0
cargo test --locked --offline -j2 --bin lanterne -- net_dmx:: --test-threads=1
cargo clippy --locked --offline -j2 --all-targets -- -D warnings
cargo build --locked --offline -j2 --release --bin lanterne
for test in sacn_send sacn_sync artsync net_live
do
    env -i HOME="$HOME" PATH="$PATH" TMPDIR="$TMPDIR" python3 -B "tests/$test.py" || exit 1
done
```
