# GrandFA sur macOS et Windows

GrandFA 0.1.1 est une préversion publique. Les vérifications de qualification sont internes. Vérifier la provenance de l’archive et la somme fournie avec le même lot, puis extraire **tout** le contenu dans un nouveau dossier. La somme détecte une différence avec le relevé. Elle ne garantit pas à elle seule qui a produit le lot. Garder les spectacles et les certificats à l’extérieur du logiciel.

Le [contrôle du lot](controle-lot.md) rapproche les deux paquets de bureau, les quatre archives Linux et les sources du même commit avant toute distribution.

Ouvre **GrandFA.app** sur Mac ou **GrandFA.exe** sur Windows. Le nom complet du projet est GrandFader. Certains identifiants techniques et la commande de diagnostic historique conservent le nom Lanterne. L’écran **Mes spectacles** et le menu du pupitre indiquent la version et sa révision.

## Ouvrir et contrôler le poste

- **Mac**. Extraire `GrandFA.app` sur un volume macOS qui conserve les permissions et les métadonnées. Lancer l’application. Depuis le dossier qui la contient, la commande `GrandFA.app/Contents/MacOS/Lanterne --diagnostic --json` renvoie aussi le résultat au terminal. La version universelle inclut ARM64 et x86_64. La signature ad hoc ne constitue ni une signature Developer ID de GrandFA ni une notarisation. En cas de blocage par les protections du système, conserver ces protections et employer la compilation locale des sources vérifiées.
- **Windows x64**. Prévoir le [runtime Visual C++ x64](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist?view=msvc-170) sur le poste. Dans le dossier extrait, ouvrir `GrandFA.exe` ou lancer `.\GrandFA-CLI.exe --diagnostic --json` depuis PowerShell. Le dossier `runtime` doit rester au même emplacement relatif. Aucun composant Microsoft redistribuable n’est inclus. L’archive ne crée ni service ni entrée de registre pour le pupitre.
- **Linux ARM64 ou x86-64**. Voir les [paquets Debian et portables](paquet-linux.md).

L’[accueil](accueil.md) propose une fenêtre de diagnostic, le choix du dossier, l’accès invité et les guides. Une commande sans dossier de spectacle n’ouvre pas le moteur de conduite avant ce choix. Le [diagnostic](verification-poste.md) utilise de petits fichiers synthétiques temporaires, le témoin local et une fenêtre Tk masquée. Il ignore les spectacles du poste et n’essaie pas d’actionner du matériel. Les sorties nécessitent un armement distinct.

La [répétition de conduite](repetition-locale.md) est aussi accessible par `--repetition --json`. Elle contrôle les séquences et la reconnexion sur des données temporaires.

Sous macOS et Windows, les deux entrées en ligne de commande acceptent `--guest`, `--version`, `--diagnostic` et un chemin de dossier de spectacle. `--certificats --help` décrit la création hors ligne d’un groupe temporaire, avec un exécutable OpenSSL de confiance déjà disponible dans le chemin de recherche. Consulter les [règles de remise des accès](liaison-equipe.md). Le provisionnement est facultatif pour un poste autonome.

## Préparer une construction interne reproductible

Depuis un répertoire de travail de confiance, identifier les sources par leur empreinte Git complète. Employer une extraction neuve du commit, son horodatage et une version figée des outils. Ne pas conditionner une copie de travail modifiée. Rust 1.85.0, Cargo, Python 3.11 ou ultérieur avec la bibliothèque standard et les outils de la cible sont nécessaires à la fabrication. Aucun script de fabrication ne télécharge ou n’installe de composant. Les entrées originales restent dans le dossier de fabrication.

~~~sh
export REV=$(git rev-parse HEAD)
export EPOCH=$(git log -1 --format=%ct "$REV")
mkdir -p .tmp
export TMPDIR="$PWD/.tmp"
export B=$(mktemp -d "$TMPDIR/paquets.XXXXXXXX")
mkdir "$B/source"
git archive "$REV" | tar -xf - -C "$B/source"
cd "$B/source"
# Profil du moteur livré dans la bêta 0.1.1
export CARGO_INCREMENTAL=0
export CARGO_BUILD_JOBS=1
export CARGO_PROFILE_RELEASE_OPT_LEVEL=1
export CARGO_PROFILE_RELEASE_CODEGEN_UNITS=16
export CARGO_PROFILE_RELEASE_DEBUG=0
export CARGO_PROFILE_RELEASE_LTO=false
export CARGO_TARGET_DIR="$B/cargo"
export RUSTFLAGS="--remap-path-prefix=$B=/src --remap-path-prefix=$HOME=/rust -C strip=symbols"
~~~

Choisir un chemin sans espace pour les arguments contenus dans `RUSTFLAGS`. Les chemins d’utilisation de l’application, y compris les dossiers des spectacles, peuvent comporter des espaces et des accents. Les exemples emploient un shell POSIX. La cible Windows peut être préparée avec une chaîne GNU x64 et un environnement de compilation croisée configuré. La cible Mac nécessite les outils de développement Apple et les bibliothèques Rust pour les deux architectures.

### Exemple GDTF fourni

[Atelier Trio](atelier-blocs.md) est un appareil fictif original. Le générateur
`python3 -B tools/exemple_blocs.py` reconstitue l’archive GDTF à l’identique
et refuse d’écraser un fichier différent. Seule cette archive, avec son chemin
et son empreinte exacts, est admise comme ressource binaire dans les sources.
Les assembleurs Windows, Mac et Linux contrôlent l’empreinte. Le vérificateur du
lot relit aussi les octets de l’exemple dans chaque paquet.

### Entrées hors ligne et notices

Les archives officielles [CPython 3.14.11](https://www.python.org/downloads/release/python-31411/) fournissent les composants de bureau et leurs [licences](https://docs.python.org/3.14/license.html). Les trois fichiers ci-dessous sont attendus sous `$B`. Vérifier leur origine et leurs empreintes avant usage. Le script contrôle à nouveau les empreintes épinglées.

| Fichier | SHA-256 |
|---|---|
| [Sources](https://www.python.org/ftp/python/3.14.11/Python-3.14.11.tar.xz) | `700b6544c39dab58dcde2d9358e77a3408995aa1bf9fa6eb51105432fe4e6335` |
| [Paquet macOS](https://www.python.org/ftp/python/3.14.11/python-3.14.11-macos11.pkg) | `ce89b7aaf6567e80fb08ff2e99626c5779ebf40cba81bcae477060a4b7eefbf9` |
| [Archive Windows x64](https://www.python.org/ftp/python/3.14.11/python-3.14.11-amd64.zip) | `3cc72b5a42e613a1927f9fcf8c595760164fb488ec86db37bda4d6c6f0e75d6e` |

Le [générateur des notices](../tools/build_notices.py) inclut les textes de Rust dans `share/doc/rust`, les conditions et annexes CPython, Tcl, Tk et bibliothèques tierces. Le fichier de licence de la distribution Windows, également lu pour ses annexes dans le lot Mac, contient des mentions propres aux deux systèmes. Le paquet Windows ajoute les textes [COPYING.RUNTIME](https://github.com/gcc-mirror/gcc/blob/releases/gcc-14.2.0/COPYING.RUNTIME) et [COPYING3](https://github.com/gcc-mirror/gcc/blob/releases/gcc-14.2.0/COPYING3) de GCC 14.2.0 rangés sous `$B`, ainsi que le fichier `usr/share/doc/mingw-w64-x86-64-dev/copyright` extrait du [paquet Debian 12.0.0-5](https://deb.debian.org/debian/pool/main/m/mingw-w64/mingw-w64-x86-64-dev_12.0.0-5_all.deb). Nommer ce dernier fichier `$B/mingw-copyright`. Voir la [licence du runtime GCC](https://gcc.gnu.org/onlinedocs/libstdc++/manual/license.html). Une mise à niveau des composants exige une revue des notices et de la sélection des bibliothèques.

~~~sh
python3 -I -B tools/build_notices.py --platform linux --output "$B/linux-notices.txt"
python3 -I -B tools/build_notices.py --platform macos --sources "$B" --output "$B/mac-notices.txt"
python3 -I -B tools/build_notices.py --platform windows --sources "$B" --mingw "$B/mingw-copyright" --output "$B/win-notices.txt"
~~~

### Mac universel

Placer `$B/mac` sur APFS. Un volume exFAT peut introduire des fichiers AppleDouble dans les répertoires de code et empêcher la validation du paquet. L’archive ZIP terminée est déplaçable. Le paquet PSF est lu avec `xar` sans exécuter de script d’installation. Le [lanceur C](../platform/macos/launcher.c) définit les chemins dans la [configuration isolée de CPython](https://docs.python.org/3.14/c-api/init_config.html). Les bibliothèques de la distribution sont relocalisées et signées pour le développement local. Le contrôle de signature du paquet PSF ne vaut pas pour l’application obtenue.

~~~sh
export MACOSX_DEPLOYMENT_TARGET=11.0
pkgutil --check-signature "$B/python-3.14.11-macos11.pkg"
for arch in aarch64 x86_64
do
    cargo build --bin lanterne --locked --offline --release --target "$arch-apple-darwin"
done
python3 -I -B platform/macos/package.py --source "$B/source" \
    --arm64 "$B/cargo/aarch64-apple-darwin/release/lanterne" \
    --intel "$B/cargo/x86_64-apple-darwin/release/lanterne" \
    --runtime "$B/python-3.14.11-macos11.pkg" --notices "$B/mac-notices.txt" \
    --revision "$REV" --epoch "$EPOCH" --output "$B/mac"
(cd "$B/mac" && shasum -a 256 -c SHA256SUMS)
mkdir "$B/controle"
ditto -x -k "$B"/mac/*.zip "$B/controle"
codesign --verify --strict --deep "$B/controle/GrandFA.app"
"$B/controle/GrandFA.app/Contents/MacOS/Lanterne" --diagnostic --json
~~~

### Windows x64

Les deux lanceurs sont compilés à partir du même [source Rust](../platform/windows/launcher.rs). Le mode graphique n’ouvre pas de terminal pour le processus Python. Les chemins de modules sont limités par [python314._pth](https://docs.python.org/3.14/library/sys_path_init.html#pth-files). Le moteur garde son nom et son répertoire de conduite propres. Le paquet contient les bibliothèques CPython et les extensions sélectionnées, sans pip ni chargement automatique des paquets personnels.

~~~sh
T=x86_64-pc-windows-gnu
cargo build --bin lanterne --target "$T" --release --locked --offline
rustc --edition=2021 --target "$T" $RUSTFLAGS -C opt-level=s -C panic=abort \
    platform/windows/launcher.rs -o "$B/GrandFA.exe"
rustc --edition=2021 --target "$T" $RUSTFLAGS -C opt-level=s -C panic=abort \
    --cfg console platform/windows/launcher.rs -o "$B/GrandFA-CLI.exe"
python3 -I -B platform/windows/package.py --source "$B/source" \
    --engine "$B/cargo/$T/release/lanterne.exe" \
    --launcher "$B/GrandFA.exe" --cli "$B/GrandFA-CLI.exe" \
    --runtime "$B/python-3.14.11-amd64.zip" --notices "$B/win-notices.txt" \
    --revision "$REV" --epoch "$EPOCH" --output "$B/windows"
(cd "$B/windows" && shasum -a 256 -c SHA256SUMS)
~~~

Pour les deux générations, utiliser de préférence CPython 3.14.11 standard et ajouter `--bytecode` à la commande de fabrication de l’archive. Cette option conserve les sources et crée un [cache vérifié par empreinte](https://docs.python.org/3.14/library/py_compile.html#py_compile.PycInvalidationMode.CHECKED_HASH) dans le lot, en particulier pour les [modules de la bibliothèque ZIP](https://docs.python.org/3.14/library/zipimport.html). Le programme ne crée pas de caches au démarrage. Le champ `precompiled` de `--version` permet de distinguer les lots.

### Vérification

`python3 -I -B tests/package_desktop.py` et `python3 -I -B tests/package_linux.py` exercent les sélections de fichiers, les formats exécutables, les archives, la présence des guides et le refus d’écrasement. Pour chaque lot réel, contrôler les sommes du dossier et de l’archive, extraire sur le système visé, comparer la révision de `--version` et exécuter le diagnostic. Les signatures, les exécutables et le contenu exact des archives peuvent varier selon le système et les outils de construction. Les résultats mesurés et les restrictions sont conservés au [journal des validations](validation.md).

## Déconnexion pendant une écriture sur Mac

L’interpréteur intégré utilise une configuration isolée. Dans cette configuration, [CPython 3.14 ne pose pas ses gestionnaires usuels de signaux](https://docs.python.org/3.14/c-api/init_config.html#c.PyConfig.install_signal_handlers). Le lanceur Mac ignore explicitement `SIGPIPE` dans son propre processus. Une écriture vers un moteur ou une connexion fermée peut ainsi remonter une [erreur de canal](https://docs.python.org/3.14/library/signal.html#note-on-sigpipe) que le pupitre sait traiter. Aucun autre signal ni réglage du poste ne change. Le diagnostic du paquet vérifie cette disposition dans son processus enfant, avant de tester les fenêtres.

Le lanceur de développement précédent s’arrêtait sur le signal 13 pendant une réponse HTTP volontairement lente du faux serveur. La nouvelle entrée universelle lève une exception récupérable sur un tube fermé, sous les deux architectures. Quatre reprises du catalogue OSCQuery et le suivi des valeurs passent avec Python 3.14.11 intégré.
