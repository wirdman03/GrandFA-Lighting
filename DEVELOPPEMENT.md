# Travailler sur GrandFA

Le moteur écrit en Rust porte le nom technique `lanterne`. Il est séparé du pupitre Python/Tk. Les modules de la bibliothèque transforment une sélection de modèle et de mode en proposition de patch, puis le moteur vérifie cette proposition avant de la retenir.

## Poste de développement

Utilise Rust 1.85 ou ultérieur, Python 3.11 ou ultérieur avec Tk et une session graphique pour le pupitre. Travaille depuis la racine du projet. Pour compiler le moteur de la même révision et ouvrir l’accueil du pupitre sur Mac ou Linux, utilise les commandes suivantes.

```sh
cargo build --release --locked
python3 -B ui/console.py
```

Sous Windows, utilise l’interpréteur Python du poste et le moteur Windows correspondant. Les [guides de distribution de bureau](docs/paquets-bureau.md) et [Linux](docs/paquet-linux.md) détaillent les prérequis. L’archive de sources ne contient ni runtime préinstallé ni spectacle personnel.

## Vérifier la bibliothèque

Ces commandes se lancent individuellement, sans boîtier. Les modules d’interface demandent que Tk soit disponible.

```sh
python3 -B tests/fixture_supplement.py
python3 -B tests/fixture_qxf.py
python3 -B tests/fixture_cells.py
python3 -B tests/fixture_details.py
python3 -B tests/fixture_full.py
python3 -B tests/desk_chrome.py
python3 -B tests/desktop_quit.py
python3 -B tests/welcome_recent.py
python3 -B tests/book_reference.py
python3 -B tests/preset_families.py
python3 -B tests/mixed_gestures.py
python3 -B tests/optical_ranges.py
cargo test --locked --test color_groups --test universal_presets --test prog_time --test grid_signed
```

Le cas `tests/desktop_frames.py` utilise des fenêtres Tk retirées. Les tailles réelles, le passage entre écrans et le rendu des polices restent à vérifier sur chaque système. [Parcours proposé](docs/fenetres-pupitre.md).

## Ajouter un profil

Vérifie la référence et la version du manuel, le mode, le dernier canal et l’ordre des octets. Ajoute un exemple de recherche et de placement en fin d’univers. Conserve les identités et les auteurs. Une fonction ambiguë doit être signalée dans l’aperçu du profil. Les générateurs de données sont dans [tools](tools/). Les profils sont traités comme des données, sans exécuter de code de leur auteur.

La série de préversions commence à **0.1.0**. Les correctifs suivants prennent les numéros **0.1.1**, **0.1.2**, etc.
