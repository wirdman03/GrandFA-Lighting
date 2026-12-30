# Synchroniser des entrées sACN en unicast

L’option `SACNSYNC` permet de changer ensemble les niveaux de plusieurs univers d’une même source vidéo. Lanterne remet les mises à jour associées au même repère à un seul tour de rendu. Une source peut économiser les répétitions en transmettant uniquement les univers modifiés.

**L’option est volontaire et temporaire.** Elle s’applique à une entrée `IN SACN` en IPv4 unicast. Une ligne sans cette option garde son profil habituel. Les entrées `SACNMC`, [ArtSync](artsync.md) et les sorties restent séparées. Aucun repère n’ouvre d’adresse, ne rejoint de groupe, n’arme de route ou ne déclenche de réponse réseau. L’[émission de repères](pupitre-sacn-emission.md) possède son propre armement sur une sortie unicast.

## Préparer une animation

1. Dans le spectacle, établir les [routes](routes.md) pour les univers à utiliser. Pour une entrée sACN, l’identité de source est le CID distant. Vérifier les renvois et choisir la durée de maintien en tenant compte des trames que l’émetteur peut omettre si la valeur ne change pas.
2. Configurer une ou plusieurs [lignes DMX réseau](net-dmx.md) en entrée `SACN`, avec le CID du poste déjà défini. Le correspondant désigné doit fournir **les données et les repères** à l’IP et au port locaux autorisés. Il doit garder la même IP, le même port source et le même CID. Le port sACN usuel est 5568. En unicast, le profil accepte les ports saisis explicitement. [ESTA E1.31-2018, § 9](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=36).
3. Vérifier sur l’émetteur le numéro de l’adresse de synchronisation. Il va de **1 à 63 999**, indépendamment de la plage de données. Il peut coïncider avec un univers de niveaux. Confirmer l’armement de chaque ligne concernée avec ce numéro. Le champ de synchronisation des données doit correspondre au même numéro. **Une donnée à adresse zéro s’applique directement**, même sans repère.
4. Contrôler l’arrivée des repères et des lots avec `NET SACNSYNC`. Consulter aussi `NET STATUS`, `ROUTES` et `TRACE` pour distinguer la réception d’un paquet de l’attribution réelle d’un niveau.
5. Pour changer d’adresse ou de mode, couper la ligne puis confirmer un nouvel armement. Si une route a perdu son droit de conduite, la réarmer séparément avec `REARM`. Le retour des repères ne suffit pas.

L’IP et le port locaux, le pair distant, le CID de la source et le numéro de synchronisation identifient un groupe. Des lignes disjointes du même groupe peuvent couvrir des plages non consécutives. Un seul repère les dessert toutes. Sur une même socket locale, réserver chaque adresse de synchronisation à un seul pair et CID évite une ambiguïté entre contrôleurs. Deux sockets locales distinctes ont des horloges de réception indépendantes. Une ligne ordinaire sur la même socket ne bénéficie pas de l’option des autres lignes.

## Contrat du pupitre

```text
NET STATUS étiquette
NET ARM révision ligne SACNSYNC adresse
NET SACNSYNC étiquette
NET OFF révision ligne
NET OFF
```

- `NET ARM 4 1 SACNSYNC 7962` sur une ligne compatible répond `OK NET ARM 1 revision=5`. Une option incomplète, une entrée incompatible ou un conflit de source échoue avant ouverture. Un refus `ERR NET ARM motif` conserve la révision.
- L’armement ordinaire reste `NET ARM révision ligne`. L’option ne se cumule ni avec `ARTSYNC`, ni avec `DISCOVERY`. La configuration des adresses, l’état de synchronisation et les droits d’armement ne sont jamais enregistrés dans le spectacle.
- Une coupure ciblée fait disparaître la ligne du relevé de synchronisation et laisse fonctionner les autres membres. Le contrôle de séquence commun reste actif tant qu’un membre demeure. Une nouvelle génération repart sans niveaux ni repère reçu. Une révision ancienne ne peut couper ni réarmer son successeur.
- `NET OFF` sans révision, la perte du pupitre et un chargement à froid retirent les droits et les données en attente. Les niveaux déjà transmis au moteur suivent le maintien et le retour prévus dans le spectacle. Une coupure de transport ne garantit donc pas le noir.

Exemple de deux lignes de même groupe, avec deux repères depuis l’armement de chacune et un seul univers modifié sur la seconde ligne au dernier repère.

```text
OK NET SACNSYNC #74 revision=7 inputs=1@5@7962@SYNC@12@0@2@1@0@0@0@0@0,2@6@7962@SYNC@12@0@2@2@1@0@0@0@0
```

`inputs=-` indique qu’aucune ligne n’est armée avec cette option. Sinon, les lignes sont ordonnées par numéro et séparées par des virgules. Chaque ligne comporte exactement 13 champs. L’étiquette est un entier non signé sur 64 bits. Une requête de lecture incorrecte reçoit `ERR NET SACNSYNC #74 motif` lorsque l’étiquette est lisible, sinon `ERR NET SACNSYNC motif`. Le contrôle ASCII et la limite de 1 024 octets de `NET` s’appliquent en amont.

| Rang | Champ | Interprétation |
| --- | --- | --- |
| 1 | Ligne | 1 à 16 |
| 2 | Génération | Révision réseau de cet armement, entre 1 et la révision courante |
| 3 | Adresse | Numéro de synchronisation autorisé |
| 4 | État | `WAIT`, `SYNC`, `LOST` ou `FAULT` |
| 5 | Âge | Millisecondes entières depuis le dernier repère accepté, ou `-` avant le premier |
| 6 | En attente | Univers distincts attendant un repère, de 0 à la largeur de la ligne. Vaut 0 en défaut |
| 7 | Repères | Repères acceptés, même sans niveau nouveau |
| 8 | Lots | Tours de rendu ayant pris au moins une mise à jour synchronisée de la ligne |
| 9 | Écartées | Trames de données reçues puis remplacées, expirées ou retirées avant remise |
| 10 | Expirations | Passages de `SYNC` à `LOST`, une seule fois par interruption |
| 11 | Numéro | Dernière séquence de repère acceptée, de 0 à 255, ou `-` avant le premier |
| 12 | Refusés | Repères identifiés de cette source rejetés pour ordre ou horloge |
| 13 | Manquants | Estimation des repères sautés à partir des avances du compteur |

Les compteurs sont saturants sur 64 bits et propres à chaque armement. Comparer les relevés avec **la même révision et la même génération de ligne**. Les repères ne modifient ni `received`, ni l’âge des données de `NET STATUS`. Les trames de niveaux et de fin acceptées y comptent comme données, même après remplacement ou expiration. Les refus de structure, les origines non autorisées, les erreurs d’ordre des niveaux et les pertes de données restent respectivement visibles dans `invalid`, `foreign`, `stale` et `lost`. Un lot pris au rendu peut encore rencontrer des refus de route, visibles dans `refused`.

## Décodage et chronologie

Le profil suit les parties indiquées de l’édition **2018** déjà utilisée pour les niveaux sACN du projet. Le [catalogue officiel de l’ESTA](https://tsp.esta.org/tsp/documents/published_docs.php) référence aussi l’édition 2025. Cette implémentation n’affirme ni couvrir cette édition ni qualifier une installation réelle.

- Un repère contient exactement 49 octets en ordre réseau. Le préambule ACN précède les longueurs marquées `0x7021` et `0x700B`, les vecteurs 8 et 1 et le CID de 16 octets. Le numéro est à l’octet 44, l’adresse aux octets 45 et 46, avec origine des indices à zéro. Le récepteur ignore les deux octets réservés. Un repère d’adresse zéro ou supérieure à 63 999 ne peut rien publier. [Table 4-2](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=20), [§ 6.3](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=29) et [§ 6.3.4](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=30).
- Les données conservent les contrôles des longueurs, des vecteurs, du code initial nul, de la priorité, du CID et du contenu DMP. Le bit de prévisualisation est refusé. Les cinq bits réservés de poids faible sont ignorés sur ce profil. L’adresse des octets 109 et 110 doit être celle autorisée ou zéro. Toute autre adresse est étrangère à la ligne. Le profil ordinaire garde son filtre antérieur.
- L’ordre s’évalue indépendamment pour les données de chaque univers et pour les repères de chaque groupe. Le delta signé sur 8 bits de −19 à 0 inclus est écarté. −20 et 255 vers 0 sont admissibles. Seules les avances de 2 à 127 suggèrent des sauts mesurables. Les doublons ne rajeunissent pas la référence. Une interruption d’au moins 2 500 ms permet une nouvelle séquence de départ. [§ 6.7](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=31) et [annexe A](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=42).
- Une donnée d’adresse zéro élimine l’attente de son propre univers et passe au prochain rendu, sans affecter le repère commun des autres univers. Une terminaison ordonnée valide passe aussi sans repère. Elle retire les niveaux en attente et ne transporte aucune valeur vers le moteur. La première fin non consommée reste prioritaire sur les fins redondantes et les données suivantes, même si le rendu a été retardé. Les autres univers continuent. [§ 6.2.4.1](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=27) et [§ 6.2.6](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=28).

| État | Comportement pour les niveaux à l’adresse de synchronisation autorisée |
| --- | --- |
| `WAIT` | Avant le premier repère accepté de cette génération, retenir le dernier niveau valide de chaque univers. Le premier repère libère les données encore fraîches. Le bit de repli concerne la perte après acquisition. |
| `SYNC` | Un repère admis libère les mises à jour reçues jusque-là. Une nouvelle donnée du même univers remplace la précédente avant le repère. Une absence de changement ne bloque aucun autre univers. Un repère vide n’ajoute aucun lot. |
| `LOST` | Dès 2 500 ms sans repère admis, retirer les mises à jour synchronisées antérieures et oublier la référence d’ordre des repères. Pour chaque nouvelle donnée, le bit 5 à zéro impose l’attente du retour des repères. À un, le profil accepte la remise directe de cette donnée. Un repère valide rétablit `SYNC`. |
| `FAULT` | Aucun nouveau lot n’est admis. Vérifier le défaut de `NET STATUS`, couper puis confirmer un nouvel armement. |

Les règles d’attente avant le premier repère reprennent l’exemple de l’[annexe B.2](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=45). Le bit 5 suit le sens donné par le [§ 6.2.6 de l’édition 2018](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=28). La sélection de la donnée la plus récente et les transitions de synchronisation suivent le [§ 11](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=40). La limite de fraîcheur et la sélection explicite du point de réception ci-dessous relèvent de Lanterne.

## Limites locales et vérification

L’heure retenue est celle de la lecture monotone du datagramme. Les niveaux doivent avoir **moins de 100 ms** à la réception du repère puis à la remise au rendu. Les données déjà périmées ne rejoignent pas le lot. Si un membre d’une image déjà libérée expire avant la remise, le groupe retire cette image et ses précédentes encore en attente. Une image ultérieure peut rester admissible. Les mises à jour directes et les fins ont leur propre traitement. La réception d’une fin reste une instruction de retrait sans niveau neuf.

Le tampon réserve par univers une donnée en attente et une donnée prête. Il peut regrouper plusieurs repères entre deux tours de rendu en conservant le dernier changement de chaque univers. La remise attend la frontière la plus récente encore représentée dans le tampon. Le rendu prend un instantané sur toutes les lignes du groupe sans attente. Si la boîte est occupée, le groupe attend le prochain tour sous réserve de fraîcheur. La remise n’alloue pas de mémoire et n’appelle aucun pilote. Une coupure est ordonnée après les appels déjà admis pour cette image. Les bornes restent 16 lignes, 16 univers par ligne et 128 au total.

L’horodatage de chaque donnée demeure celui de sa réception. Les priorités, le maintien, la reprise et les droits du moteur s’appliquent donc par route. La synchronisation ne prolonge pas un maintien expiré. Une autre source peut rester prioritaire. L’horloge locale ne mesure pas le temps passé dans un relais ou dans les files du système. Le filtrage IP, port et CID n’authentifie pas l’émetteur. La remise simultanée au moteur ne garantit pas le même instant de sortie sur des appareils distincts.

Pour vérifier ce comportement sur des données synthétiques, les doubles Rust fournissent une horloge simulée. Le banc du moteur observe deux lignes d’entrée sur un même point local et surveille les deux niveaux réunis sur un univers de sortie privé. Ses prises UDP sont limitées à des ports éphémères de `127.0.0.1`. Il n’interroge aucun matériel ni logiciel vidéo.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_TARGET_DIR="$PWD/target" CARGO_BUILD_JOBS=2 CARGO_INCREMENTAL=0
cargo test --locked --offline -j2 --bin lanterne -- net_dmx:: --test-threads=1
cargo test --locked --offline -j2 --test routes --test pixel_routes --test continuity -- --test-threads=1
cargo clippy --locked --offline -j2 --all-targets -- -D warnings
cargo build --locked --offline -j2 --release --bin lanterne
env -i PATH="$PATH" TMPDIR="$TMPDIR" python3 -B tests/sacn_sync.py
env -i PATH="$PATH" TMPDIR="$TMPDIR" python3 -B tests/artsync.py
env -i PATH="$PATH" TMPDIR="$TMPDIR" python3 -B tests/net_live.py
```
