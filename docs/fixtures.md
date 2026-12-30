# Hiérarchie, calibration et inhibition

Chaque cellule est un projecteur déjà patché, avec son propre ID et ses adresses DMX. Les groupes et séquences peuvent cibler séparément les parents et les enfants. Les relations, calibrations, inhibitions et exemptions sont des éditions du spectacle. Elles participent à SAVE, LOAD, UNDO et REDO.

## Commandes

| Commande | Effet |
|---|---|
| `CELL 1 2` | Rattacher le projecteur 2 au projecteur 1. Un nouveau parent valide remplace le précédent et déplace toute la branche. |
| `CELL OFF 2` | Détacher 2 de son parent en gardant les enfants de 2. |
| `CALIBRATE 2 PAN 65535 0` | Inverser la course du panoramique. Les deux bornes sont les valeurs de sortie aux extrêmes de la commande, exprimées sur 16 bits. |
| `CALIBRATE 2 DIM 0 32768` | Limiter l'intensité à environ 50 %. Le minimum DIM doit rester nul. |
| `CALIBRATE 2 PAN 0 65535` | Rétablir la course native. |
| `INHIBIT 10 32768` | Appliquer au groupe 10 un facteur d'intensité voisin de 50 %. Le groupe doit exister. `65535` retire l'inhibition. |
| `EXEMPT 2 ON` | Ignorer le grand master pour l'intensité de 2. **Cet appareil peut rester allumé lorsque MASTER vaut zéro.** Les inhibitions et la commande de ses ancêtres restent actives. |
| `EXEMPT 2 OFF` | Rendre à nouveau 2 sensible au grand master. |

## Calcul d'une sortie

1. Prendre la valeur brute après fusion des lectures, exécuteurs, vidéo et programmeur. Pour DIM, multiplier successivement par les DIM bruts du parent direct puis des ancêtres, sur huit liens au maximum. Le DIM de repos vaut zéro pour un gradateur physique et le plein pour un gradateur virtuel. Chaque échelle est normalisée sur 65 535, avec arrondi au plus proche.
2. Si plusieurs groupes de l'appareil sont inhibés, prendre le plus petit facteur. Le moteur recalcule les appartenances au changement de niveau ou à la redéfinition d'un groupe. Multiplier ce facteur par le grand master, remplacé par 65 535 en cas d'exemption. Appliquer une seule fois le résultat à DIM. Les réglages de sortie propres à un parent ne se propagent pas aux enfants. Pour inhiber tout un appareil composite, inclure explicitement toutes les cellules dans le groupe.
3. Pour chaque attribut, appliquer la [courbe par points](personnalites.md) puis interpoler entre les deux bornes de calibration. La valeur de TRACE est cette valeur finale en 16 bits. La désignation du propriétaire indique la source directe de l'attribut. Enfin convertir vers un ou deux canaux DMX selon le profil.

Les cycles, les dépassements de profondeur, les appareils inconnus et les attributs absents sont rejetés avant modification. Un lien peut franchir une frontière d'univers. Un parent occupe encore ses propres adresses. Les canaux partagés, parents sans aucune empreinte DMX et paramètres optiques du projecteur restent à traiter. Aucun appareil réel n'a été sollicité.

## Inspection

`INSPECT 2 PAN 41` lit les réglages de l’appareil 2 pour le panoramique et renvoie l’identifiant de requête 41 avec la révision. Les champs comprennent le repos, le droit de modifier ce repos, les bornes, les points, le parent, les enfants immédiats, l’exemption, le grand master brut et les niveaux de chacun des groupes de l’appareil. Un tiret indique une relation absente. Les champs de la hiérarchie et des groupes concernent l’intensité même si l’attribut demandé est différent.

`CALIBEDIT révision commande` n’accepte que les éditions des réglages du tableau et des courbes. Le moteur vérifie la révision au moment d’appliquer la commande et enregistre seulement la modification canonique. Une révision périmée impose de relire les réglages.

## Vérification

```sh
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked --test fixtures
cargo clippy --offline --locked --test fixtures -- -D warnings
```

Les essais vérifient les octets de quatre cellules, le déplacement d'une branche, la limite de profondeur, le refus d'un cycle, l'inversion fine, la conservation du noir, le changement d'un groupe inhibé, l'exemption, la relecture et un fondu parent sur une cellule d'un autre univers.
