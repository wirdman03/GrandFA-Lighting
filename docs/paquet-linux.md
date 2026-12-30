# GrandFA sur Debian 13

Choisir le fichier `amd64` pour un processeur x86-64 ou `arm64` pour un ARM 64 bits. La commande `dpkg --print-architecture` donne le nom employé par Debian. Le dossier portable fonctionne depuis son propre emplacement. Le paquet `.deb` fournit les mêmes commandes sous `/usr` pour une installation facultative par l’administrateur.

Prévois libc6 2.41 ou ultérieur, libgcc-s1, Python 3.11 ou ultérieur et python3-tk.

## Ouvrir le pupitre

1. Télécharge la variante adaptée et le fichier de contrôle `SHA256SUMS`. Depuis le même dossier, utilise `sha256sum --ignore-missing -c SHA256SUMS`. Vérifie que ton fichier est bien cité avec un résultat positif.
2. Extrais la variante portable dans un dossier neuf. Ouvre un terminal à la racine du dossier extrait, là où se trouve le sous-dossier `bin`.
3. Exécuter `./bin/lanterne-diagnostic --window` dans une session graphique. L’essai emploie son propre dossier temporaire et le témoin interne du moteur. Les options `--window` et `--json` s’utilisent séparément.
4. Exécuter `./bin/lanterne-pupitre` puis choisir un dossier de spectacle existant et accessible en écriture. Garder les spectacles sur un volume de travail, en dehors du dossier du logiciel. Le [premier exercice](interface.md) permet de vérifier la programmation locale. [Détacher et reprendre](reconnexion.md) décrit la continuité du moteur.

Après installation du `.deb` par le gestionnaire de paquets du système, utiliser les mêmes commandes sans `./bin/`. Le menu multimédia propose **Lanterne**, **Lanterne invité** et **Diagnostic Lanterne**. Les fichiers `.desktop` de la version portable supposent un bureau configuré pour chercher les exécutables dans son `bin` et les données dans son `share`. Pour lancer la version portable directement, les commandes explicites restent indépendantes de ce réglage.

| Commande | Utilisation |
|---|---|
| `lanterne-pupitre [dossier]` | Pupitre local, par exemple `./bin/lanterne-pupitre "./Salle des fêtes"` |
| `lanterne-invite` | [Poste invité](team-guest.md) avec connexion volontaire |
| `lanterne-diagnostic [--json ou --window]` | Vérification du poste, code 0 si prêt, 1 si blocage, 2 si arguments incorrects |
| `lanterne-diagnostic --repetition [--json ou --window]` | [Test de conduite](repetition-locale.md) sur trois séquences et réouverture du journal temporaire |
| `lanterne-certificats --help` | Options de [préparation d’une équipe](liaison-equipe.md) |
| `lanterne` | Moteur par entrée standard, avec le dossier courant comme dossier de spectacle |

Une fermeture de l’entrée standard seule peut laisser le moteur actif. Terminer par `QUIT`. L’essai suivant, depuis le dossier portable, travaille dans un espace provisoire neuf et lit l’exemple Aurore. Les premiers projecteurs apparaîtront sur le témoin interne pendant deux secondes.

~~~sh
logiciel=$PWD
essai=$(mktemp -d) || exit 1
(
    cd "$essai" || exit 1
    {
        cat "$logiciel/share/doc/lanterne/examples/aurore.txt"
        sleep 2
        echo STATS
        echo QUIT
    } | "$logiciel/bin/lanterne" --exit-on-eof
)
~~~

## Prérequis et contenu

Le système fournit les bibliothèques [libc6](https://packages.debian.org/trixie/libc6) à partir de 2.41 et [libgcc-s1](https://packages.debian.org/trixie/libgcc-s1), Python 3.11 ou supérieur dans `/usr/bin/python3`, [python3-tk](https://packages.debian.org/trixie/python3-tk) avec Tk 8.6 et une session graphique. Le lecteur [LTC audio](ltc-audio.md) utilise [libasound2t64](https://packages.debian.org/trixie/libasound2t64) à la demande. L’outil de création de certificats nécessite la commande OpenSSL. Les paquets ne contiennent aucun interpréteur tiers, service ou script d’installation. Le moteur GNU/Linux doit être fourni pour chaque architecture.

Les lanceurs Python utilisent les [options isolées de CPython](https://docs.python.org/3.13/using/cmdline.html) `-I -B -S -X utf8`. Seuls les modules livrés sont ajoutés à la bibliothèque standard. Les profils de démarrage personnels de [Tkinter sous CPython](https://github.com/python/cpython/blob/3.13/Lib/tkinter/__init__.py) sont ainsi ignorés. Les lanceurs fixent le chemin des outils système et retirent les variables de recherche personnalisées de Python, de Tcl/Tk et d’OpenSSL. Le dossier courant reste disponible pour les chemins de spectacle saisis volontairement.

Chaque commande a sa [page de manuel](https://www.debian.org/doc/debian-policy/ch-docs.html) sous `share/man/man1`. Utiliser par exemple `man lanterne-pupitre` après installation ou `man -l ./share/man/man1/lanterne-pupitre.1.gz` depuis le dossier portable.

Les documents, les exemples, la licence MIT et les notices sont dans `share/doc/lanterne` du dossier portable ou sous `/usr/share/doc/lanterne`. Le fichier `build.json` donne la révision déclarée, la version, la cible, l’empreinte du moteur et les bibliothèques liées observées. Depuis le dossier portable ou depuis `/usr` pour la version système, `sha256sum -c share/doc/lanterne/SHA256SUMS` vérifie les données distribuées, sauf l’inventaire lui-même. Les commandes de compilation et les liens vers le banc dans les autres guides concernent le dépôt source.

## Construire hors ligne

Depuis un dépôt Git de confiance, figer une révision qui comprend les lanceurs et ce guide. Fournir un moteur `release` GNU/Linux par cible, compilé depuis cette révision avec les chemins de travail remappés au moment de la compilation. Préparer les notices UTF-8 des composants effectivement distribués. Le générateur utilise uniquement la bibliothèque standard de Python 3.11 ou supérieur. Il ne compile et n’exécute aucun des fichiers reçus.

Exemple à partir de la racine du dépôt. Définir `BINAIRES` comme chemin du dossier contenant les deux exécutables nommés par cible et `NOTICES` comme chemin du texte commun. Le dossier de production reste distinct des sources et du poste de conduite.

~~~sh
set -eu
: "${BINAIRES:?dossier des moteurs fourni par la construction}"
: "${NOTICES:?fichier des notices fourni par la construction}"
mkdir -p .tmp
travail=$(mktemp -d "$PWD/.tmp/linux.XXXXXXXX")
revision=$(git rev-parse HEAD)
export SOURCE_DATE_EPOCH=$(git show -s --format=%ct "$revision")
mkdir "$travail/source"
git archive -o "$travail/source.tar" "$revision"
tar -xf "$travail/source.tar" -C "$travail/source"
for arch in amd64 arm64
do
    case "$arch" in
        amd64) cible=x86_64-unknown-linux-gnu ;;
        arm64) cible=aarch64-unknown-linux-gnu ;;
    esac
    python3 -I -B -S "$travail/source/platform/linux/package.py" \
        --source "$travail/source" --engine "$BINAIRES/$cible" \
        --arch "$arch" --revision "$revision" --notices "$NOTICES" \
        --output "$travail/Livraison"
done
printf '%s\n' "$travail/Livraison"
~~~

Chaque appel produit `lanterne_VERSION_ARCH.tar.gz`, `lanterne_VERSION_ARCH.deb` et `lanterne_VERSION_ARCH.sha256`. La version de travail réunit la version Cargo, `+snapshot`, la date du commit en secondes Unix, `.git` et les 12 premiers chiffres hexadécimaux de la révision. Selon les [règles Debian](https://www.debian.org/doc/debian-policy/ch-controlfields.html#version), à version Cargo identique une édition datée suit les anciens `+git` et deux dates distinctes sont comparées en ordre numérique. La date vient de la commande ci-dessus. Une valeur par défaut nulle ou deux commits dans la même seconde ne suffisent pas pour garantir une mise à jour. Refuser ces transitions à l’aide du [contrôle de lot](controle-lot.md#contrôler-les-produits) et répéter sur une [installation isolée](mise-a-jour-linux.md). Pour une diffusion, choisir explicitement un numéro croissant avec `--version` et un responsable joignable avec `--maintainer "Nom <adresse>"`. La valeur par défaut `Lanterne <root@localhost>` désigne seulement une construction locale.

Le générateur refuse un produit de même nom dont les octets sont différents. À entrées identiques, avec la même génération de Python et de zlib, la reconstruction est déterministe. Les dates des archives proviennent de `--epoch`, sinon de `SOURCE_DATE_EPOCH`, sinon de zéro. La liste des fichiers est fixe. Les droits dans les archives valent 0755 pour les dossiers et les exécutables, 0644 pour les documents et modules. Le propriétaire déclaré dans les archives est `root`, sans changement des droits de l’hôte.

### Contrôles et limites

- Le [générateur](../platform/linux/package.py) lit les [segments ELF](https://gabi.xinuos.com/elf/07-pheader.html) et la [table des dépendances dynamiques](https://gabi.xinuos.com/elf/08-dynamic.html). Il exige un ELF 64 bits de l’architecture annoncée, le chargeur GNU attendu, un point d’entrée dans un segment exécutable et les bibliothèques prévues. Il refuse notamment un moteur musl, un chemin de bibliothèques intégré et une dépendance non prévue. Ces contrôles ne prouvent ni l’origine ni la concordance du binaire avec la révision indiquée. Cette vérification appartient à la chaîne de compilation.
- Les modules déclarés dans le diagnostic et les dépendances locales des panneaux ouverts à la demande doivent figurer dans la liste d’emballage. Le test de distribution contrôle aussi la présence des guides de l’accueil, dont [le bandeau des pistes](bandeau.md). Les liens vers la matrice de couverture et le suivi de développement concernent le dépôt source.
- L’emballage lit une liste explicite de modules, trois exemples de conduite et les guides sélectionnés. Les journaux de travail, les clés, les essais, le compteur de développement et les fichiers voisins restent en dehors du lot. Les fichiers sélectionnés doivent être ordinaires. Le générateur refuse les marqueurs usuels de clés privées, de certificats ou de chemins de comptes et de volumes de travail. Relire les entrées et les notices avant diffusion, ces contrôles ne détectent pas toutes les données confidentielles.
- Le paquet suit [deb(5)](https://manpages.debian.org/trixie/dpkg-dev/deb.5.en.html) et [deb-control(5)](https://manpages.debian.org/trixie/dpkg-dev/deb-control.5.en.html). Le fichier [md5sums](https://manpages.debian.org/trixie/dpkg-dev/deb-md5sums.5.en.html) sert aux outils de contrôle de dpkg. Les [raccourcis de bureau](https://specifications.freedesktop.org/desktop-entry/latest/recognized-keys.html) utilisent l’icône vectorielle originale du paquet.
- Refaire le banc par `python3 -I -B -S tests/package_linux.py -v` depuis le dépôt. Le banc produit des ELF synthétiques jamais exécutés, vérifie les enveloppes et empreintes, les refus et la gestion des chemins avec espaces. Sur Debian, `dpkg-deb --info fichier.deb` et `dpkg-deb --contents fichier.deb` permettent d’inspecter un paquet sans l’installer. L’exécution dans une session graphique de chaque architecture et l’essai d’installation sur une machine jetable sont des contrôles distincts.
