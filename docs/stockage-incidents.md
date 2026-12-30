# E6 · Sauvegardes et reprise après incident

Le moteur garde le spectacle et sa version précédente dans deux fichiers autonomes. Une sauvegarde ordinaire refuse de remplacer un journal illisible, y compris lorsque seule la copie précédente est endommagée. Les [formats v1 et v2](stockage.md) restent compatibles. Le programme écrit la v2 avec le même contrôle CRC‑32 et conserve les octets de l’ancien principal dans la copie précédente.

## Que faire en cas d’erreur

| Signal | État du dossier et action utile |
|---|---|
| Verrou indisponible | Un autre rédacteur peut être actif. Attendre qu’il termine puis relire l’état du dossier. Ne pas supprimer le fichier de verrou Windows. |
| Journal principal invalide | La sauvegarde refuse la rotation. Examiner la copie précédente avec `RECOVER`. Si elle convient, `RESTORE` conserve d’abord les octets du principal puis publie une nouvelle v2. |
| Journal précédent invalide | Les deux fichiers restent en place. Sauvegarder la révision en mémoire sous un nouveau point nommé si nécessaire. Conserver le fichier endommagé séparément avant de reprendre une rotation. |
| Espace insuffisant ou écriture refusée | Le principal antérieur reste disponible jusqu’à la publication de la nouvelle version. Vérifier le contenu des deux journaux avant de réessayer. Une erreur d’autosauvegarde peut survenir après application de la commande à la scène. |
| Fichier publié, confirmation incertaine | Le renommage a déjà eu lieu. La synchronisation du dossier ou la vérification finale a échoué. Relire les fichiers avant toute nouvelle écriture. Pour un point nommé, vérifier le nom déjà publié. |
| Journal modifié pendant l’opération | Une vérification d’identité, de longueur ou de contenu a échoué. Conserver les variantes et comparer les états avant de relancer une sauvegarde. |

Pour `show.journal`, la copie précédente s’appelle `show.journal.bak`. La restauration laisse cette copie intacte. Si le principal existe et diffère du résultat attendu, ses octets sont publiés dans `show.journal.<pid>.<numéro>.preserved`, même pour un fichier vide ou binaire. Une nouvelle restauration après une interruption peut conserver plusieurs exemplaires. Les fichiers en clair doivent rester dans un dossier réservé au spectacle.

## Protocole local

Les opérations de disque et de reconstruction appartiennent au fil de commande ou à un rédacteur passif. Une écriture lente peut retarder la commande suivante. Le rendu n’effectue aucun de ces appels.

1. Vérifier le chemin et réserver le dossier avec un verrou système non bloquant. Même deux noms différents dans le même dossier partagent ce verrou.
2. Contrôler la taille et rejouer le journal candidat. Vérifier le principal et la copie précédente s’ils existent. Un enregistrement identique vérifie les fichiers présents et conserve leur contenu sans rotation.
3. Créer un fichier privé neuf dans ce dossier, avec au plus 128 essais de nom. Écrire tous les octets, synchroniser le fichier ouvert et comparer la relecture intégrale. Le même protocole protège la préparation de la version précédente.
4. Publier la copie de l’ancien principal, puis le nouveau principal. Avant chaque publication, vérifier les octets privés, les autres fichiers nécessaires et enfin les octets à remplacer. Contrôler à nouveau le dossier, l’identité de l’image privée, sa taille et ses dates avant le renommage. Voir le [banc de sauvegarde lente](stockage-attente.md). Synchroniser puis comparer les octets publiés.
5. En cas d’erreur ordinaire, retirer seulement un temporaire dont le descripteur ouvert correspond encore au nom réservé. Un nom remplacé, un dossier déplacé ou une identité incertaine entraînent sa conservation. Le moteur ne balaie jamais les anciens `.tmp`.

Une interruption entre les deux renommages peut laisser deux exemplaires identiques de l’ancien principal. Chaque renommage est distinct. Une interruption avant une première publication peut ne laisser aucun principal. La restauration garde toujours la copie source. Une fois publiée, une version n’est jamais supprimée pour tenter d’annuler une erreur de confirmation.

### Limites et chemins

- `storage::MAX_BYTES` vaut **128 Mio** par fichier local, en-tête compris. La lecture vérifie la taille avant allocation et demande au plus un octet supplémentaire pour repérer une croissance pendant la lecture. La migration en v2 tient compte de son en-tête plus long. Les [répliques](replication.md) conservent leur propre limite de 32 Mio.
- `storage::read` fournit le texte UTF‑8 brut d’un fichier ordinaire. `Session::read` contrôle ensuite l’enveloppe, les commandes et leur cohérence. Une copie `.bak` reste lisible. Un principal binaire ou endommagé peut être préservé par `restore` dans la limite de taille, sans convertir ses octets en texte.
- `storage::save_new` réserve un nom nouveau pour un point. Un fichier existant, même identique, ou son compagnon `.bak` bloque la création. Le nom final apparaît uniquement avec le fichier préparé en entier. Les temporaires et les fichiers préservés portent des suffixes distincts.
- Les destinations principales excluent `.bak`, `.tmp`, `.preserved`, le verrou `lanterne.journal.lock` et les fichiers auxiliaires `._` de macOS. La vérification rejette les remontées `..`, les séparateurs doublés, les caractères de contrôle, les noms de périphériques, les flux alternatifs et les noms terminés par un point ou un espace. Les chemins sont en UTF‑8. Les [règles de nommage de Windows](https://learn.microsoft.com/en-us/windows/win32/fileio/naming-a-file) guident ces contrôles.
- Aucun dossier traversé ne doit être un lien. Sur macOS, seuls les alias système attendus de `/tmp` et `/var` vers `/private` sont résolus. Les liens symboliques, les jonctions et les fichiers à plusieurs liens physiques sont refusés. L’identification utilise les descripteurs ouverts. Sur exFAT, le premier bloc alloué peut changer l’identifiant d’un fichier vide.

## Différences entre systèmes

**macOS et Linux** utilisent le [verrou exclusif du dossier](https://man7.org/linux/man-pages/man2/flock.2.html), des renommages relatifs à son descripteur et une [synchronisation du dossier](https://man7.org/linux/man-pages/man2/fsync.2.html) après chaque publication. Les nouveaux fichiers demandent les droits Unix `0600` lorsque le volume les prend en charge. Pour une création, le moteur demande une publication exclusive à [Darwin avec RENAME_EXCL](https://github.com/apple-oss-distributions/xnu/blob/main/bsd/man/man2/rename.2) ou à [Linux avec RENAME_NOREPLACE](https://man7.org/linux/man-pages/man2/rename.2.html).

La prise en charge dépend du volume. Sur le volume exFAT du banc macOS, ni le renommage exclusif ni les liens physiques ne sont disponibles. Le moteur vérifie à nouveau l’absence du nom immédiatement avant le renommage sous verrou. Cette protection couvre les rédacteurs coopératifs. Un autre logiciel qui ignore ce verrou peut encore intervenir entre le dernier contrôle et le renommage. Utiliser un dossier local maîtrisé. Un partage réseau, un changement de montage et une panne électrique demandent des essais distincts.

**Windows** réserve `lanterne.journal.lock` vide par ouverture exclusive, sans troncature. Les contrôles utilisent [CreateFileW et les points de réanalyse](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew) et [GetFileInformationByHandle](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-getfileinformationbyhandle) pour l’identité du volume, celle du fichier et le nombre de liens. La publication demande [MoveFileExW avec écriture synchrone](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-movefileexw), sans remplacement pour un nom nouveau et sans copie entre volumes. Le verrou vide peut subsister après arrêt. C’est la fermeture du descripteur qui libère la réservation.

Sous Wine 10, après un renommage sur le même lecteur, le descripteur du temporaire peut rendre zéro pour le volume tout en conservant son index. Si ce cas se présente, le moteur exige que la destination rouverte corresponde à l’identité complète du temporaire vérifié avant le renommage. Le contrôle du [couple volume et index](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/ns-fileapi-by_handle_file_information), des liens, des octets et de la liaison au chemin après relecture reste obligatoire. La dépendance aux particularités du système de fichiers, en particulier sur FAT et ReFS, doit être évaluée séparément sur un poste Windows.

## Banc reproductible

Dans un dossier de travail de laboratoire, définir le répertoire temporaire sur un volume de test. Le banc crée ses propres sous-dossiers et traite exclusivement des journaux synthétiques.

```sh
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked --lib storage::
cargo test --offline --locked --test storage --test conduite --test history --test macro_history
python3 -B tests/storage_incidents.py
```

Les tests Rust injectent notamment l’erreur `StorageFull` après écriture partielle sans remplir le disque. Ils vérifient les changements de nom ou d’octets à longueur égale, les liens, la fermeture automatique du verrou et huit créations concurrentes d’un même point. Les cas de lien physique ou symbolique sont exécutés lorsque le système de fichiers et les droits du compte permettent de créer le lien d’essai.

Le banc Python interrompt uniquement un processus de tests qu’il vient de lancer. Il contrôle **40 interruptions** couvrant cinq rôles et huit étapes, de la création du temporaire à la confirmation de sa publication. À chaque étape, un deuxième rédacteur est refusé tant que le verrou est détenu. Après l’arrêt forcé, le banc compare les octets des journaux et des temporaires à un modèle indépendant, relance la transaction puis vérifie que les temporaires antérieurs sont intacts.

Avec un exécutable de tests déjà construit par `cargo test --lib --no-run`, la variable `LANTERNE_STORAGE_TEST_EXE` peut désigner ce fichier par chemin absolu. Le banc exécute alors directement le test `storage::tests::incident_worker`. Les points d’injection sont absents du programme de production.
Les essais d’interruption de ce module ont été exécutés sur macOS Apple Silicon avec un dossier temporaire exFAT. Les six vérifications croisées Clippy couvrent Windows x86‑64 GNU et MSVC, Linux x86‑64 GNU et musl, Linux ARM64 musl et macOS Intel. Une compilation croisée ne mesure ni le comportement du système de fichiers cible en fonctionnement, ni la tenue du support après coupure d’alimentation.
