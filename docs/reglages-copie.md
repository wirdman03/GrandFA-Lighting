# Réglages facultatifs d’une copie de spectacle

Seuls les fichiers cochés et reconnus sont reportés. Un fichier absent ou invalide reste à l’écart et n’empêche pas la sélection des autres. Aucun réglage n’est reconstitué à partir du spectacle.

| Nom | Données | Plafond |
|---|---|---|
| `lanterne-scene-v1.json` | Positions et orientation locale | 2 Mio |
| `lanterne-optique-v1.json` | Courses et ouvertures des projecteurs | 2 Mio |
| `lanterne-photometrie-v1.json` | Mesures et éventuels témoins de canaux | 2 Mio |
| `lanterne-layouts.json` | Pages et touches du pupitre | 512 Kio |
| `lanterne-workspaces.json` | Mode tactile et placement des fenêtres | 128 Kio |

Les trois premiers fichiers dépendent des univers, identifiants, adresses et modes du patch. Une mesure photométrique peut dépendre d’une ouverture et d’un état de canaux précis. Les touches visent les groupes, cues, séquences ou exécuteurs numérotés du spectacle. La disposition des écrans peut différer sur le poste d’arrivée. La vérification de format ne garantit pas la correspondance avec une révision donnée.

**Les libellés libres peuvent contenir des informations privées.** Ils sont conservés tels quels comme texte, même s’ils ressemblent à des chemins. Le lecteur ne suit aucune référence externe. Aucun catalogue, média, compte, clé, dossier, verrou, fichier caché ou historique n’est collecté par cette étape.

## Protéger les modifications du pupitre

Les cinq vues de réglage et le catalogue GDTF gardent l’identité du dossier dans lequel on les a ouverts. Si le spectacle est déplacé et qu’un autre dossier prend son nom, une ancienne fenêtre refuse l’écriture. Cela vaut aussi pour une annulation de profil, une relecture ou un fichier qui n’existait pas encore. Rouvrir le spectacle dans le dossier voulu. La comparaison des octets permet toujours de relire une modification externe dans le dossier initial.

Les pupitres qui écrivent un même réglage partagent un petit fichier de verrouillage portant le suffixe `.lock`, y compris pour la scène et les espaces de travail. Il peut rester après la fermeture. Un autre pupitre qui tient déjà le verrou fait échouer l’opération immédiatement. Ces verrous sont distincts de ceux du moteur et ne font pas partie des fichiers à copier. Une tentative refusée avant publication garde la modification précédente et l’annulation disponible.

Les données préparées sont synchronisées, relues puis publiées par remplacement. Sur macOS et Linux, les opérations se font par rapport au dossier déjà ouvert et le dossier est synchronisé après le remplacement. Sous Windows, un handle reste ouvert sans partage de suppression pendant la transaction. Lanterne contrôle de nouveau le contenu final. Si la confirmation échoue **après** le remplacement, la nouvelle version peut être présente sur disque. Rouvrir le spectacle et vérifier son contenu avant toute nouvelle modification. Une coupure physique du volume et les écritures simultanées d’un logiciel qui ignore les verrous restent à qualifier.

Le banc `python3 -B tests/settings_writes.py` déplace les dossiers avant et pendant l’enregistrement, provoque une concurrence d’écriture et substitue le temporaire. Sur POSIX il simule aussi la perte de confirmation du renommage. `python3 -B tests/gdtf_catalog.py Persistence` vérifie le cas du catalogue.

## Vérification

Le module `ui/show_settings.py` n’énumère pas le dossier. Les cinq noms sont fixes. Il contrôle le type de fichier, l’absence de liens et la taille avant de lire les octets. Les schémas sont contrôlés sans ouvrir de fenêtre. Sur macOS le nom fourni par le descripteur ouvert doit correspondre exactement au nom attendu, même sur un disque insensible à la casse.

La copie compare les identités de dossier et de fichier, les métadonnées et les octets de la source avant et après le transfert. Les créations dans le dossier temporaire privé sont exclusives. Chaque fichier est synchronisé puis relu. Toute erreur doit entraîner l’abandon du dossier temporaire par l’appelant. Celui-ci doit encore vérifier la sélection avant publication. Ces vérifications ne constituent pas un verrou du spectacle. Une modification ultérieure de l’original ne met pas la copie à jour.

Sous Windows, la comparaison des dossiers utilise le [numéro du volume et l’identifiant du fichier](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-file_id_info), tels qu’exposés par [stat](https://docs.python.org/3.14/library/os.html#os.stat_result.st_ino). Une absence d’identifiant pour le dossier interdit la copie. Dans l’invité Wine, créer un fichier fait aussi changer la date de création renvoyée pour son dossier. La comparaison écarte donc cette date sur les dossiers Windows. Pendant la lecture et la copie, [CreateFileW](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew) maintient le dossier ouvert sans partage de suppression. Le pupitre relit l’identité après ouverture puis avant fermeture. Pour que ce partage s’applique, l’ouverture demande `FILE_LIST_DIRECTORY` en plus de la lecture des attributs. Le pupitre n’énumère aucun fichier. Le test de déplacement doit refuser le renommage pendant l’ouverture puis l’accepter après la fermeture.

Pour les fichiers, le volume, l’identifiant non nul, la date de création, la taille et la date d’écriture doivent concorder entre le chemin et le fichier ouvert. Après renommage sous Wine avec Python 3.14, la date `st_ctime_ns` du chemin peut encore coïncider avec la date de création alors que le descripteur indique la date du renommage. Chaque relevé est donc comparé au précédent relevé de même provenance, avant et après la lecture. Tout changement des deux dates prises séparément fait échouer la lecture. La confirmation compare aussi le contenu. Les essais reproduisent les deux dates stables puis la modification de l’une ou de l’autre.

Sur certains volumes macOS crée ses propres fichiers de métadonnées `._` lors de l’écriture. Ils ne sont ni lus ni transférés depuis la source. Les protections contre un remplacement de fichier dépendent des identifiants et horodatages fournis par le système de fichiers. Sur un système qui réutilise ces valeurs, un remplacement à contenu strictement identique peut rester indiscernable.

Le banc `python3 -B tests/show_settings.py` utilise uniquement des réglages synthétiques dans le dossier temporaire du dépôt. Il vérifie les cinq schémas, la sélection fermée, les conflits de noms, les écarts de lecture et les changements de source.
