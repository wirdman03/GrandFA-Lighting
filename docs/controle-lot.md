# Contrôler une livraison locale de GrandFA

Le contrôle concerne les [deux archives de bureau](paquets-bureau.md) et les [quatre produits Linux](paquet-linux.md) issus du même commit. Utiliser Python 3.11 ou plus récent, Git et des dossiers locaux préparés par une équipe de confiance. Aucun téléchargement, installation, extraction sur disque ou lancement des produits. Les commandes suivantes supposent un terminal POSIX ouvert à la racine du dépôt et des chemins absolus sans liens.

Pour un essai numéroté, consulter [le numéro du lot](paquets-bureau.md#retrouver-le-numéro-dessai). Le champ facultatif `trial` doit coïncider dans les six produits. La révision et les empreintes restent nécessaires pour identifier les fichiers.

## Préparer les sources

Choisir la révision de travail après validation des fichiers suivis. Par défaut, le script exige le numéro complet de HEAD pour créer les sources. Pour reconstituer celles d’un jalon déjà compilé, ajouter `--frozen` à la commande `source` et renseigner son identifiant complet dans `--revision`. Le commit doit appartenir à l’historique de HEAD. Un changement de HEAD pendant leur lecture interrompt la création. Les modifications locales, les fichiers non suivis et les données de spectacle restent en dehors de la construction.

~~~sh
set -eu
repo=$(pwd -P)
rev=$(git rev-parse HEAD)
mkdir -p .tmp
base=$(mktemp -d "$repo/.tmp/remise.XXXXXXXX")
mkdir "$base/sources"
python3 -I -B -S tools/release_lot.py source --repo "$repo" --revision "$rev" \
  --output "$base/sources"
~~~

Le dossier de sortie doit déjà exister et ne contenir aucun produit ou relevé. Les deux fichiers créés sont une archive `.tar.gz` et son relevé `.tar.gz.sha256`. Aucune sortie existante n’est remplacée. En cas d’interruption, reprendre dans un nouveau dossier.

Le programme lit `git archive` du commit et compare les noms, tailles et identifiants de contenu à `git ls-tree`. Il refuse les liens, sous-modules, fichiers temporaires, binaires et extensions sensibles prévues par le projet. L’exemple suivi `examples/v1.journal` est admis. Il faut toujours relire les sources avant remise. Les filtres ne détectent pas tous les secrets qui auraient été ajoutés par erreur au dépôt. Le conditionnement trie les fichiers, conserve le droit d’exécution déclaré par Git, fixe les propriétaires à zéro, les dates au temps du commit et la date gzip à zéro. Pour comparer les octets compressés, conserver les mêmes versions de Python et de zlib.

## Contrôler les produits

Préparer trois dossiers distincts, par exemple `windows`, `mac` et `linux` sous `$base`. Chacun des deux premiers contient un seul ZIP et son propre `SHA256SUMS`. Le dernier contient les deux paires DEB et TAR.GZ et les deux relevés `.sha256`, un par architecture. Le contrôleur ne recherche pas automatiquement la version la plus récente. Un ancien produit supplémentaire fait échouer le contrôle. Les métadonnées AppleDouble et les dossiers de travail voisins ne sont pas des produits.

~~~sh
controle_lanterne() {
  python3 -I -B -S tools/release_lot.py check --repo "$repo" --revision "$rev" \
    --windows "$base/windows" --mac "$base/mac" --linux "$base/linux" \
    --source "$base/sources" "$@"
}
controle_lanterne
controle_lanterne --json > "$base/rapport.json"
controle_lanterne --reference "$base/rapport.json"
~~~

Pour contrôler un ancien lot, fournir son identifiant complet encore disponible dans le dépôt. Omettre `--source` si le lot ne comprend que les six produits. Le rapport JSON en UTF-8 ne contient ni chemin local ni date d’exécution. Il donne les empreintes, tailles, révision et nombres de fichiers rapprochés du commit. Conserver le rapport initial séparément auprès d’une personne de confiance. Après copie, réutiliser ce relevé avec `--reference` et les mêmes options de contenu. Régénérer le relevé depuis un lot douteux lui ferait perdre sa valeur de comparaison.

Le code de sortie vaut 0 si le contrôle demandé réussit, 1 en cas d’incohérence ou d’entrée illisible et 2 si les arguments sont incorrects. Attendre la réussite avant de remettre les fichiers. En cas de refus, vérifier la révision, puis les dossiers des produits concernés. Refaire une construction manquante ou incohérente dans un dossier neuf.

## Ce que les vérifications établissent

| Produits | Preuves rapprochées |
|---|---|
| Windows x64 | Préfixe de 10 caractères dans le nom, commit complet dans `GrandFA/version.json`, inventaire interne SHA-256 exhaustif, en-têtes PE x64 des lanceurs et du moteur. |
| macOS universel | Même convention de nom, commit complet dans `Contents/Resources/version.json`, version du bundle, ressources SHA-256 de `CodeResources`, présence des entrées de code et tranches Mach-O Intel et ARM64 du lanceur et du moteur. |
| Linux amd64 et arm64 | Préfixe de 12 caractères dans la version locale, commit complet et empreinte moteur dans `share/doc/lanterne/build.json`, architecture ELF, inventaire interne SHA-256. Dans le DEB, contrôle de l’enveloppe ar, des champs du paquet et du relevé de compatibilité dpkg. |

Les six sommes externes doivent être exactes. Le programme rapproche les fichiers Python lisibles, guides, exemples et ressources communes des octets du commit. Il lit les listes littérales d’emballage sans exécuter leur code. Les deux variantes Linux d’une architecture doivent coïncider après normalisation des commandes des raccourcis. Les deux architectures partagent le même contenu hors moteur, métadonnées et présentation propre à l’architecture.

Pour un remplacement, relancer `controle_lanterne --reference "$base/rapport.json" --previous-revision "$ancien"`, où `ancien` désigne les 40 caractères du commit utilisé dans le lot effectivement installé. Le contrôle exige un ancêtre strict. Il admet une version Cargo numérique supérieure, ou la même version suivie d’une édition datée plus récente. La première édition datée de cette série peut succéder à une ancienne édition sans date. Deux dates égales sont refusées à version Cargo identique, même si les suffixes Git se classent dans le bon ordre par chance. Le contrôle porte sur les conventions du projet, sans reproduire le comparateur de Debian. Vérifier aussi la transition réelle avec [dpkg](mise-a-jour-linux.md). Le rapport du nouveau lot reste identique avec ou sans ce contrôle.

Le contrôle cible le format de développement actuel de GrandFA, Python embarqué 3.14.11 pour les bureaux, commits Git de 40 caractères et versions Linux datées `+snapshot…git…` ou historiques `+git`. Une évolution de ces conventions peut nécessiter d’adapter le lecteur. Les archives de produits sont limitées à 128 Mio chacune et à 8 192 entrées par conteneur, les sources à 4 096 fichiers et 64 Mio avant compression. Les dossiers restent stables pendant le contrôle. Cet outil n’est pas conçu pour ouvrir des archives de provenance inconnue.

Le commit déclaré ne démontre pas l’origine des exécutables. Le programme ne vérifie pas les signatures macOS, la notarisation, les bibliothèques embarquées, la correspondance du bytecode avec les sources ni le fonctionnement sur machine. Une substitution coordonnée de binaires et de relevés peut échapper au premier contrôle. La comparaison au rapport initial indépendant détecte un changement ultérieur des octets.

Le banc `python3 -I -B -S tests/release_lot.py -v` nécessite un dossier `.tmp` local. Il fabrique des en-têtes et archives synthétiques, sans lancer les programmes qu’ils représentent.
