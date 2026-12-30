# E7 · Conserver une copie sur un récepteur passif

Sans option, le récepteur garde uniquement des répliques en mémoire. La fermeture de la liaison les détruit. Avec conservation, une nouvelle connexion démarre encore à vide. La copie locale reste accessible hors ligne, même après expiration des certificats.

## Autoriser une seule identité

En laboratoire, utiliser des spectacles fictifs et un dossier privé dédié, distinct du spectacle et des identités. Le fichier contient en clair le journal complet, y compris macros et associations du spectacle. Le réserver à un support local privé et chiffré pour tout usage ultérieur avec données sensibles. La copie ne contient ni les clés de liaison, ni les votes, ni le bail, ni la lecture volatile.

Depuis le dépôt après compilation, la commande suivante lit l'empreinte publique du certificat de passerelle attendu par ce récepteur. Comparer ses 64 chiffres hexadécimaux à la valeur obtenue indépendamment auprès de l'opérateur de la passerelle. Ne pas automatiser cette approbation.

```sh
python3 -I -B -S tools/nodes.py pair A/noeud/liaison.json
```

Pour une association de laboratoire déjà préparée sur la boucle locale, définir `PAIR` avec l'empreinte approuvée, en minuscules. L'écoute exige les deux options ensemble. Une empreinte différente entraîne un refus avant ouverture.

```sh
mkdir -m 700 copies-A
python3 -I -B -S tools/nodes.py ecouter A/noeud/liaison.json --conserver copies-A --pair "$PAIR"
```

La vérification mutuelle TLS reste obligatoire. Le fichier `noeud-1-<empreinte>.journal` est propre au numéro de récepteur et au certificat de passerelle. Sa version précédente distincte prend le suffixe `.bak`. Prévoir un dossier neuf par spectacle et par répétition pour éviter qu'une autre publication du même pair ne fasse tourner ces deux versions. Un renouvellement du certificat exige une nouvelle approbation. Le nom du fichier est une indication locale et ne certifie pas son origine après déplacement.

## Ce que confirme la copie

La réplique valide les octets en rejouant le journal et en le réencodant exactement. Elle applique un COMMIT correspondant à une préparation en attente, écrit par le [stockage v2](stockage.md), puis répond OK. PREPARE, SYNC de rattrapage, ABORT, répétition d'un COMMIT et commandes de lecture ne déclenchent aucune écriture. La copie peut donc être antérieure à un rattrapage. Un refus d'écriture après application en mémoire termine la session sans acquittement de succès. Après un incident de disque ou une réponse perdue, vérifier les deux fichiers sur chaque poste. Le temps de synchronisation du disque entre dans le délai existant de la requête. Un disque lent peut faire perdre le lien.

L'engagement de la passerelle repose sur des votes en mémoire. Même trois copies identiques ne prouvent ni une majorité durable ni la réception de la confirmation par l'opérateur. Les numéros de tentative et les générations de processus distincts ne servent pas à dater les fichiers.

## Examiner et repartir à l'arrêt

1. Suspendre les éditions et les récepteurs. Conserver les originaux, les sauvegardes du poste principal et les traces de l'incident. Rassembler uniquement les copies autorisées sur un support privé. Ne joindre aucun fichier de liaison.
2. Utiliser `examiner` avec les chemins réels de fichiers v2, y compris les versions précédentes si nécessaire. Le moteur contrôle la taille, l'enveloppe, le CRC, les commandes et l'identité octet par octet après réencodage. Le résumé SHA256 porte sur le journal canonique v1. La comparaison utilise les octets complets de chaque fichier décodé face au premier. Codes de sortie 0 si tous identiques, 3 si divergence et 1 si échec de vérification.
3. En cas de divergence, rapprocher chaque contenu des dernières éditions attestées et du dernier SAVE. Un plus grand nombre d'ordres peut être antérieur à une annulation. Si la bonne version reste incertaine, garder la conduite arrêtée.
4. Définir `CONTENU` avec l'empreinte de contenu choisie, distincte de celle de la passerelle. Le moteur relit la source et compare tous les octets avant création exclusive du nouveau dossier et publication d'un nouveau `show.journal`. Il vérifie ensuite le résultat. En cas d'échec, conserver tout dossier partiellement créé pour diagnostic et ne pas s'en servir.

```sh
python3 -I -B -S tools/nodes.py examiner "$COPIE_A" "$COPIE_B" "$COPIE_C"
python3 -I -B -S tools/nodes.py restaurer "$COPIE_A" "$CONTENU" nouvelle-repetition
python3 -I -B -S tools/nodes.py examiner "$COPIE_A" nouvelle-repetition/show.journal
```

Aucun serveur, transport ni ordre de lecture ne démarre lors de cette restauration. Suivre ensuite la [reprise de la passerelle](reprise-passerelle.md) avec chargement volontaire, contrôle du patch et nouvelle élection explicite. Des valeurs par défaut et le programmeur peuvent produire des niveaux non nuls à l'arrêt.

## Vérifications du banc source

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_BUILD_JOBS=2 CARGO_INCREMENTAL=0
cargo fmt --check
cargo build --offline --locked --release
cargo test --offline --locked --lib journal_node::
cargo test --offline --locked --test journal_node --test quorum --test storage
cargo clippy --offline --locked --all-targets -- -D warnings
python3 -I -B -S -W error tests/durable_node.py
python3 -I -B -S -W error tests/node_transport.py
python3 -I -B -S -W error tests/node_gateway.py
python3 -I -B -S -W error tests/gateway_recovery.py
```
