# Couper et réarmer les départs OSC

La [passerelle OSC](madmapper.md) conserve trois décisions distinctes. **Armer une destination** permet un envoi manuel explicite. **Lier les GO** permet de transmettre les numéros vidéo des cues qui en possèdent un. **Activer des paramètres** admet les seuls indices confirmés pour une version précise de la cue. Aucune de ces opérations ne rejoue un départ antérieur.

## Reprendre la conduite

1. Consulter `BRIDGE STATUS n`. Vérifier l’état, l’adresse, le port et la génération. Si la destination doit changer, employer `BRIDGE OFF` avant de la remplacer.
2. Dans le [panneau de liaison](mapper-link-ui.md), vérifier la destination puis confirmer sa définition et son armement. Après une coupure totale, le nouvel état `ARMED` doit indiquer `linked=0 mapped=0`. En cas de défaut, la cible peut rester connue. L’armement reste explicite.
3. Autoriser les numéros vidéo uniquement si la conduite les utilise. Pour les [paramètres de cue](mapper-bindings.md), relire le catalogue confirmé et `MAPVIEW`, vérifier la révision, l’identité et les valeurs, puis confirmer séparément les indices de chaque cue. Contrôler le résultat avec `BRIDGE MAPPED n s:c`. La lecture seule n’active aucun réglage.
4. Au prochain départ voulu, le numéro précède les paramètres classés par indice. Chaque élément est un datagramme distinct. Un compteur `sent` croissant signifie que le système local a accepté les paquets. Il ne prouve ni la réception ni l’exécution vidéo. Ne pas répéter un GO en cas de réponse incertaine.

| Intervention | Sortie et départs |
|---|---|
| `RELEASE` | Relâche les appuis. Les séquences en cours et les autorisations OSC restent en place. Un départ encore valide peut finir. |
| `STOP 2`, y compris avec un fondu | Retire la lecture de la séquence 2. Ses départs en attente deviennent caducs dès le retrait par le rendu. Les autres séquences gardent leur propre validité. |
| `STOP ALL` | Arrête les lectures. Les autorisations vidéo restent disponibles pour un **nouveau** départ, y compris un repère de timecode. Pour couper la destination, employer `BRIDGE OFF`. |
| Nouveau départ dans la même séquence | Remplace le précédent même quand la nouvelle cue n’a ni numéro ni paramètres autorisés. |
| `BRIDGE LINK g OFF` | Désactive les numéros. Les admissions de paramètres restent disponibles. |
| `BRIDGE UNMAP g s:c` | Retire l’admission de cette seule cue. Sans adresse, retire toutes les admissions de paramètres. La liaison des numéros garde son propre état. |
| Modification des paramètres | Révoque l’édition concernée. La présence des lignes dans `MAPVIEW` ne signifie pas qu’elles sont actives. |
| Annulation ou rétablissement par reconstruction | Conserve la destination et l’option de liaison des numéros. Les anciennes éditions des paramètres perdent leur autorisation. |
| Coupure totale, déconnexion du pupitre ou chargement à froid | Invalide les envois en attente, ferme la sortie, oublie la cible et retire les deux catégories d’autorisations. |
| Erreur d’émission UDP | Passe en `FAULT`, coupe les deux catégories et ferme la sortie. La cible demeure visible jusqu’à la coupure totale ou une nouvelle configuration. |

Ces règles concernent le pont OSC. Les [plans MIDI](midi-cues-transport.md) ont leurs propres règles de retrait lors de `RELEASE` et de `STOP ALL`.

## Envois différés et changement de génération

Chaque réglage accepté change la génération du pont. Une activation conservée sur une autre cue permettra son prochain départ. Les appels déjà en file qui portent une ancienne génération restent abandonnés, même quand cette activation a été conservée. Une demande périmée ou mal formée n’enlève aucun droit actuel. Les compteurs et le format de `BRIDGE STATUS` restent inchangés.

Le rendu élimine les départs sans numéro autorisé ni adresse admise **avant** de solliciter la file de 64 appels. Des numéros désactivés et des cues aux réglages enregistrés mais non autorisés ne prennent donc plus les places d’une autre séquence. Un départ exclu avant la mise en file ne compte pas comme un abandon de la file. La saturation par des départs autorisés reste possible. Aucun essai ultérieur automatique.

Le filtre utilise une liste triée de 4 096 adresses maximum. Chaque couple de numéros sur 16 bits occupe un entier atomique de 32 bits. Les 16 Kio de clés sont alloués une fois sur le tas. Le fil de configuration annonce la mise à jour par une génération active à zéro, publie les adresses puis une nouvelle génération non nulle si une catégorie est active. Le rendu compare les générations avant et après recherche. La lecture d’une entrée publiée avec `Release` passe par `Acquire` et observe l’invalidation préalable. En cas de conflit, le départ est abandonné sans boucle de reprise et sans attendre le verrou d’envoi. L’épuisement des générations interdit une nouvelle activation.

Le filtre ne décide jamais seul d’une émission. Le fil d’envoi vérifie la génération, la validité du départ et l’âge maximal de 100 ms. Pour les paramètres, il vérifie en plus l’identité, l’adresse et la version de la cue. Une coupure valide invalide la génération active avant d’attendre le verrou du socket. Cette validité est relue avant chaque datagramme, y compris entre deux paramètres. Une coupure ancienne qui se termine tardivement ne peut pas retirer une nouvelle sélection. Un envoi déjà engagé peut se terminer. Une partie du lot peut donc avoir été acceptée au moment de l’arrêt.

## Chargement et confirmation interrompue

Le chargement d’un spectacle ou d’un point de retour, une restauration, une reprise et un passage en attente interrompent la confirmation en cours. Même lorsque la passerelle reste coupée et que son numéro de génération ne change pas, le second appui ne peut plus confirmer la demande précédente. Le panneau interroge l’état **local** du moteur. Il ignore toute ancienne réponse de découverte OSCQuery. Il ne demande pas de nouvelle consultation HTTP à la destination.

Si le moteur a appliqué une commande puis échoué à enregistrer la sauvegarde automatique, le panneau retire les anciennes autorisations affichées. Vérifier l’état du moteur et le message de sauvegarde avant de confirmer une destination. Cela inclut le cas où un point de retour a été chargé. Son nom et son ticket restent dans l’historique.

`python3 -B tests/mapper_return.py` teste ce parcours sur deux récepteurs UDP temporaires et une doublure locale OSCQuery. Il contrôle les confirmations avant et après deux chargements, la destination effectivement contactée, la réponse HTTP tardive, l’indisponibilité HTTP et l’échec d’écriture après un retour.

## Vérifier sans matériel

Les [tests du pont](../src/bridge/rearm_tests.rs) contrôlent une file retenue par le banc, les deux séquences, la coupure à chacune des 32 frontières d’un groupe, le détachement du poste, l’épuisement des générations et une lecture interrompue pendant la publication. Le test de taille construit l’index sur un fil dont la pile demandée vaut 64 Kio et affiche les tailles propres à la plateforme. Il ne mesure pas le pic réel de pile du système.

Le scénario à deux récepteurs lance un moteur privé dans un répertoire temporaire. Les deux récepteurs UDP écoutent exclusivement sur `127.0.0.1` et des ports attribués par le système. Le scénario contrôle deux repères de frise simultanés, les exécuteurs, l’édition, l’historique, le changement de cible, le rechargement et les silences attendus. Il compare les 23 datagrammes aux octets prévus, la génération finale à 22 et le journal sauvegardé à sa copie initiale. Les identifiants de contrat sont synthétiques. Aucune interrogation d’un catalogue ni ouverture de MadMapper n’est nécessaire.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked -j2 --bin lanterne bridge:: -- --nocapture --test-threads=1
cargo test --offline --locked -j2 --lib osc_scalar::
cargo test --offline --locked -j2 --test osc_map
cargo build --release --offline --locked -j2 --bin lanterne
python3 -B tests/bridge.py
python3 -B tests/mapper_live.py
python3 -B tests/mapper_rearm.py
```

Avec un moteur compilé en profil de développement, utiliser `python3 -B tests/mapper_rearm.py --debug`. Ces contrôles restent locaux et ne qualifient aucune installation vidéo réelle.
